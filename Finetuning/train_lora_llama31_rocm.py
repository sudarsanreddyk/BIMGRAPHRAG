#!/usr/bin/env python3
"""LoRA finetuning for Text2Cypher on ROCm.

- Base model: Meta-Llama-3.1-8B-Instruct (or compatible)
- Dataset: JSONL with keys: instruction, schema, input, output
- Output: PEFT adapter (safetensors) + tokenizer

This script intentionally:
- Uses tokenizer.apply_chat_template() (correct for LLaMA-3.x)
- Trains only on the assistant answer tokens (prompt tokens are label=-100)
- Avoids bitsandbytes/flash-attn for ROCm stability
"""

from __future__ import annotations

import argparse
import json
import os
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from dotenv import load_dotenv
from datasets import load_dataset
from peft import LoraConfig, PeftModel, get_peft_model


def _load_local_env() -> None:
    """Load .env early (before torch/transformers import).

    ROCm environment variables like HSA_OVERRIDE_GFX_VERSION must be set before
    HIP initializes, otherwise you can hit: "HIP error: invalid device function".
    """

    load_dotenv(dotenv_path=os.path.join(os.path.dirname(__file__), ".env"), override=False)
    if os.environ.get("HUGGINGFACE_HUB_TOKEN") is None and os.environ.get("HF_TOKEN"):
        os.environ["HUGGINGFACE_HUB_TOKEN"] = os.environ["HF_TOKEN"]


_load_local_env()

import torch
from transformers import AutoModelForCausalLM, AutoTokenizer, Trainer, TrainingArguments, set_seed


SYSTEM_PROMPT = "You are a Cypher generation assistant."


def build_user_text(example: Dict[str, Any]) -> str:
    instruction = (example.get("instruction") or "").strip()
    schema = (example.get("schema") or "").strip()
    question = (example.get("input") or "").strip()

    # Keep formatting stable & minimal.
    parts = []
    if instruction:
        parts.append(instruction)
    if schema:
        parts.append("Schema:\n" + schema)
    if question:
        parts.append("Question:\n" + question)
    return "\n\n".join(parts).strip()


def build_messages(example: Dict[str, Any]) -> List[Dict[str, str]]:
    user_text = build_user_text(example)
    assistant_text = (example.get("output") or "").strip()

    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_text},
        {"role": "assistant", "content": assistant_text},
    ]


def tokenize_chat_example(
    example: Dict[str, Any],
    tokenizer,
    max_length: int,
) -> Dict[str, Any]:
    messages = build_messages(example)

    # 1) Prompt tokens (user-only) with generation prompt marker
    prompt_ids = tokenizer.apply_chat_template(
        messages[:-1],
        tokenize=True,
        add_generation_prompt=True,
        truncation=True,
        max_length=max_length,
    )

    # 2) Full conversation tokens (user + assistant)
    full_ids = tokenizer.apply_chat_template(
        messages,
        tokenize=True,
        add_generation_prompt=False,
        truncation=True,
        max_length=max_length,
    )

    # Labels: ignore prompt; learn only assistant continuation.
    labels = [-100] * len(full_ids)
    prompt_len = min(len(prompt_ids), len(full_ids))
    for i in range(prompt_len, len(full_ids)):
        labels[i] = full_ids[i]

    attention_mask = [1] * len(full_ids)
    return {
        "input_ids": full_ids,
        "attention_mask": attention_mask,
        "labels": labels,
    }


@dataclass
class DataCollatorForCausalLM:
    tokenizer: Any

    def __call__(self, features: List[Dict[str, Any]]) -> Dict[str, torch.Tensor]:
        # Pad input_ids/attention_mask/labels to max length in batch.
        max_len = max(len(f["input_ids"]) for f in features)
        pad_id = self.tokenizer.pad_token_id

        batch_input_ids = []
        batch_attention_mask = []
        batch_labels = []

        for f in features:
            input_ids = f["input_ids"]
            attention_mask = f["attention_mask"]
            labels = f["labels"]

            pad_amount = max_len - len(input_ids)
            batch_input_ids.append(input_ids + [pad_id] * pad_amount)
            batch_attention_mask.append(attention_mask + [0] * pad_amount)
            batch_labels.append(labels + [-100] * pad_amount)

        return {
            "input_ids": torch.tensor(batch_input_ids, dtype=torch.long),
            "attention_mask": torch.tensor(batch_attention_mask, dtype=torch.long),
            "labels": torch.tensor(batch_labels, dtype=torch.long),
        }


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser()

    p.add_argument(
        "--model",
        default="meta-llama/Meta-Llama-3.1-8B-Instruct",
        help="Base model on Hugging Face (likely gated; requires HF auth).",
    )
    p.add_argument(
        "--data",
        default="finalized_data/train_general.jsonl",
        help="Path to JSONL training data.",
    )
    p.add_argument(
        "--output",
        default="lora_llama31_text2cypher_general",
        help="Output directory for LoRA adapter + tokenizer.",
    )

    p.add_argument("--max-length", type=int, default=2048)
    p.add_argument(
        "--max-train-samples",
        type=int,
        default=-1,
        help="If >0, train on only the first N samples (useful for smoke tests).",
    )
    p.add_argument("--num-train-epochs", type=float, default=2.0)
    p.add_argument("--per-device-train-batch-size", type=int, default=1)
    p.add_argument("--gradient-accumulation-steps", type=int, default=16)
    p.add_argument("--learning-rate", type=float, default=2e-4)
    p.add_argument("--warmup-ratio", type=float, default=0.05)
    p.add_argument("--logging-steps", type=int, default=25)
    p.add_argument("--save-steps", type=int, default=500)
    p.add_argument("--save-total-limit", type=int, default=2)
    p.add_argument(
        "--max-steps",
        type=int,
        default=-1,
        help="If >0, run at most this many optimizer steps (overrides epochs). Useful for smoke tests.",
    )
    p.add_argument("--seed", type=int, default=42)

    # LoRA
    p.add_argument("--lora-r", type=int, default=16)
    p.add_argument("--lora-alpha", type=int, default=32)
    p.add_argument("--lora-dropout", type=float, default=0.05)

    p.add_argument(
        "--num-proc",
        type=int,
        default=4,
        help="Dataset preprocessing workers.",
    )

    p.add_argument(
        "--device-map",
        default="cuda",
        choices=["cuda", "auto"],
        help=(
            "Where to place the base model weights. 'cuda' puts the full model on a single GPU "
            "(fast). 'auto' lets Accelerate shard/offload (can be much slower if it offloads to CPU)."
        ),
    )
    p.add_argument(
        "--dtype",
        default="fp16",
        choices=["fp16", "bf16"],
        help="Model dtype. bf16 can be faster if supported by your GPU/ROCm stack.",
    )
    p.add_argument(
        "--gradient-checkpointing",
        action="store_true",
        help="Enable gradient checkpointing (saves VRAM, slower).",
    )
    p.add_argument(
        "--dataloader-num-workers",
        type=int,
        default=4,
        help="Training dataloader workers.",
    )

    p.add_argument(
        "--resume-from-checkpoint",
        default=None,
        help=(
            "Path to a Hugging Face Trainer checkpoint directory (e.g. output_dir/checkpoint-4850). "
            "If set, training will resume from that checkpoint."
        ),
    )
    p.add_argument(
        "--adapter-path",
        default=None,
        help=(
            "Path to a previously trained PEFT/LoRA adapter directory. "
            "If set, training starts from those adapter weights instead of initialising a fresh LoRA. "
            "The LoRA config (r, alpha, dropout, target modules) is loaded from adapter_config.json "
            "inside that directory, so --lora-r / --lora-alpha / --lora-dropout are ignored."
        ),
    )

    return p.parse_args()


def main() -> None:
    args = parse_args()

    set_seed(args.seed)

    os.makedirs(args.output, exist_ok=True)
    run_config_path = os.path.join(args.output, "run_config.json")
    if args.resume_from_checkpoint and os.path.exists(run_config_path):
        # Preserve original run_config for the initial run.
        run_config_path = os.path.join(args.output, "run_config_resume.json")

    with open(run_config_path, "w", encoding="utf-8") as f:
        json.dump(vars(args), f, indent=2, sort_keys=True)

    if not torch.cuda.is_available():
        raise SystemExit(
            "ROCm GPU not visible to PyTorch. Expected torch.cuda.is_available()==True. "
            "Double-check that you installed from the correct ROCm wheel index (e.g. rocm6.2)."
        )

    tokenizer = AutoTokenizer.from_pretrained(args.model, use_fast=True)
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token

    if args.dtype == "bf16" and not torch.cuda.is_bf16_supported():
        raise SystemExit(
            "--dtype bf16 was requested but torch reports bf16 is not supported on this device. "
            "Use --dtype fp16 instead."
        )

    torch_dtype = torch.bfloat16 if args.dtype == "bf16" else torch.float16

    if args.device_map == "cuda":
        if torch.cuda.device_count() != 1:
            raise SystemExit(
                f"--device-map cuda expects exactly 1 visible GPU, but found {torch.cuda.device_count()}. "
                "Use --device-map auto for multi-GPU." 
            )
        device_map: Any = {"": 0}
    else:
        device_map = "auto"

    model = AutoModelForCausalLM.from_pretrained(
        args.model,
        torch_dtype=torch_dtype,
        device_map=device_map,
        attn_implementation="sdpa",
        low_cpu_mem_usage=True,
    )

    hf_device_map = getattr(model, "hf_device_map", None)
    if isinstance(hf_device_map, dict) and hf_device_map:
        print(f"hf_device_map: {hf_device_map}")
        offloaded = any(
            isinstance(v, str) and ("cpu" in v or "disk" in v) for v in hf_device_map.values()
        )
        if offloaded:
            print(
                "WARNING: Some model weights are offloaded to CPU/disk. This usually causes extremely slow steps. "
                "If you have a single GPU with enough VRAM, use --device-map cuda."
            )

    model.config.use_cache = False
    if args.gradient_checkpointing:
        model.gradient_checkpointing_enable()

    if args.adapter_path:
        print(f"Loading existing LoRA adapter from: {args.adapter_path}")
        model = PeftModel.from_pretrained(model, args.adapter_path, is_trainable=True)
    else:
        lora_config = LoraConfig(
            r=args.lora_r,
            lora_alpha=args.lora_alpha,
            lora_dropout=args.lora_dropout,
            target_modules=["q_proj", "k_proj", "v_proj", "o_proj"],
            bias="none",
            task_type="CAUSAL_LM",
        )
        model = get_peft_model(model, lora_config)
    model.print_trainable_parameters()

    dataset = load_dataset("json", data_files=args.data, split="train")

    if args.max_train_samples and args.max_train_samples > 0:
        n = min(args.max_train_samples, len(dataset))
        dataset = dataset.select(range(n))

    required_keys = {"instruction", "schema", "input", "output"}
    missing = required_keys - set(dataset.column_names)
    if missing:
        raise SystemExit(f"Dataset missing required keys: {sorted(missing)}")

    def _map_fn(ex: Dict[str, Any]) -> Dict[str, Any]:
        return tokenize_chat_example(ex, tokenizer=tokenizer, max_length=args.max_length)

    dataset = dataset.map(
        _map_fn,
        remove_columns=dataset.column_names,
        num_proc=args.num_proc,
        desc="Tokenizing",
    )

    collator = DataCollatorForCausalLM(tokenizer=tokenizer)

    training_args = TrainingArguments(
        output_dir=args.output,
        num_train_epochs=args.num_train_epochs,
        max_steps=args.max_steps,
        per_device_train_batch_size=args.per_device_train_batch_size,
        gradient_accumulation_steps=args.gradient_accumulation_steps,
        learning_rate=args.learning_rate,
        lr_scheduler_type="cosine",
        warmup_ratio=args.warmup_ratio,
        logging_steps=args.logging_steps,
        save_steps=args.save_steps,
        save_total_limit=args.save_total_limit,
        fp16=(args.dtype == "fp16"),
        bf16=(args.dtype == "bf16"),
        optim="adamw_torch",
        report_to="none",
        remove_unused_columns=False,
        dataloader_num_workers=args.dataloader_num_workers,
        dataloader_pin_memory=True,
    )

    trainer = Trainer(
        model=model,
        args=training_args,
        train_dataset=dataset,
        tokenizer=tokenizer,
        data_collator=collator,
    )

    train_kwargs: Dict[str, Any] = {}
    if args.resume_from_checkpoint:
        train_kwargs["resume_from_checkpoint"] = args.resume_from_checkpoint

    trainer.train(**train_kwargs)

    trainer.model.save_pretrained(args.output)
    tokenizer.save_pretrained(args.output)


if __name__ == "__main__":
    main()
