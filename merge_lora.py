#!/usr/bin/env python3
"""Merge the fine-tuned LoRA adapter into the Llama-3.1-8B-Instruct base model.

This produces a single standalone model with the Cypher fine-tuning baked in,
ready for AWQ quantization (see quantize_awq.py).

Usage:
    python merge_lora.py

    # or with custom paths:
    python merge_lora.py \
        --base meta-llama/Meta-Llama-3.1-8B-Instruct \
        --lora ./lora_llama31_bim_final_v2 \
        --output ./merged_llama31_bim_cypher

Requires: pip install transformers peft accelerate
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser(description="Merge LoRA adapter into base model")
    parser.add_argument(
        "--base",
        default="meta-llama/Meta-Llama-3.1-8B-Instruct",
        help="Base model name or path (default: meta-llama/Meta-Llama-3.1-8B-Instruct)",
    )
    parser.add_argument(
        "--lora",
        default="./lora_llama31_bim_final_v2",
        help="Path to LoRA adapter directory (default: ./lora_llama31_bim_final_v2)",
    )
    parser.add_argument(
        "--output",
        default="./merged_llama31_bim_cypher",
        help="Output directory for merged model (default: ./merged_llama31_bim_cypher)",
    )
    args = parser.parse_args()

    lora_path = Path(args.lora)
    if not lora_path.exists():
        print(f"ERROR: LoRA adapter not found at {lora_path}", file=sys.stderr)
        sys.exit(1)

    output_path = Path(args.output)
    if output_path.exists() and any(output_path.iterdir()):
        print(f"WARNING: Output directory {output_path} already exists and is not empty.")
        resp = input("Overwrite? [y/N] ").strip().lower()
        if resp != "y":
            print("Aborted.")
            sys.exit(0)

    print(f"Loading base model: {args.base}")
    from transformers import AutoModelForCausalLM, AutoTokenizer

    model = AutoModelForCausalLM.from_pretrained(
        args.base,
        torch_dtype="auto",
        device_map="auto",
    )

    print(f"Loading LoRA adapter: {args.lora}")
    from peft import PeftModel

    model = PeftModel.from_pretrained(model, str(lora_path))

    print("Merging LoRA weights into base model…")
    model = model.merge_and_unload()

    print(f"Saving merged model to: {args.output}")
    output_path.mkdir(parents=True, exist_ok=True)
    model.save_pretrained(str(output_path))

    print("Saving tokenizer…")
    tokenizer = AutoTokenizer.from_pretrained(args.base)
    tokenizer.save_pretrained(str(output_path))

    # Copy the chat template if present in the LoRA adapter
    chat_template = lora_path / "chat_template.jinja"
    if chat_template.exists():
        import shutil
        shutil.copy2(chat_template, output_path / "chat_template.jinja")
        print("Copied chat_template.jinja from LoRA adapter.")

    print(f"\nDone! Merged model saved to: {output_path}")
    print(f"Next step: python quantize_awq.py --model {output_path}")


if __name__ == "__main__":
    main()
