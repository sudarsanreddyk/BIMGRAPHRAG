# Finetuning – Dataset Downloads

This workspace contains small, cross-platform scripts to download datasets into the local `data/` folder.

## Setup

Create/activate a virtual environment (recommended), then install Python dependencies:

```bash
python -m pip install -r requirements.txt
```

> Notes
> - The GitHub folder downloader uses only the Python standard library (no extra pip packages).
> - The Hugging Face downloader uses `huggingface_hub` (declared in `requirements.txt`).

## Scripts

### 1) Download a Hugging Face dataset repo snapshot (into `data/`)

Script: `scripts/download_hf_dataset.py`

Downloads an entire Hugging Face *dataset repository* (files like `README.md`, `data/*.parquet`, etc.) into a deterministic local folder:

- Output path pattern: `data/<org>__<dataset>`

Example:

```bash
python scripts/download_hf_dataset.py neo4j/text2cypher-2024v1
```

This produces:

- `data/neo4j__text2cypher-2024v1/`

Optional:

- Choose output base directory:

```bash
python scripts/download_hf_dataset.py neo4j/text2cypher-2024v1 --out data
```

- Download a specific revision/commit:

```bash
python scripts/download_hf_dataset.py neo4j/text2cypher-2024v1 --revision <branch|tag|commit>
```

#### Authentication / gated datasets

Some datasets are gated/restricted and require a token.

1) Create a token: https://huggingface.co/settings/tokens
2) Make sure your token has the needed permissions (for some gated datasets you must enable **access to public gated repositories** in token settings).

Then authenticate using either method:

- **Method A (env var, recommended):**

Linux/macOS:
```bash
export HF_TOKEN="YOUR_TOKEN"
python scripts/download_hf_dataset.py <ORG/DATASET>
```

PowerShell:
```powershell
$env:HF_TOKEN="YOUR_TOKEN"
python scripts/download_hf_dataset.py <ORG/DATASET>
```

- **Method B (pass token):**

```bash
python scripts/download_hf_dataset.py <ORG/DATASET> --token YOUR_TOKEN
```

> If you are on Windows and `huggingface-cli` is not found, use the venv binary:
> `./.venv/Scripts/hf.exe auth login --token YOUR_TOKEN`

### 2) Download specific folders from a GitHub repo (into `data/`)

Script: `scripts/download_github_folders.py`

This downloads only specific folders from a GitHub repository into `data/`.

- If `git` is available, it uses **sparse-checkout** (fast; does not download the full repo).
- If `git` is not available, it falls back to downloading the repo ZIP (downloads full repo, then copies the requested folders).

Default repo/folders are pre-set to:

- Repo: `https://github.com/endeavorXx/Mind-the-Query`
- Folders:
  - `Automated_Validated_Datasets`
  - `Manually_Validated_Datasets`

Run:

```bash
python scripts/download_github_folders.py --out data \
  --folders Automated_Validated_Datasets Manually_Validated_Datasets
```

Change repo/branch:

```bash
python scripts/download_github_folders.py \
  --repo-url https://github.com/endeavorXx/Mind-the-Query \
  --branch main \
  --out data \
  --folders Automated_Validated_Datasets Manually_Validated_Datasets
```

## Output locations

- Hugging Face dataset downloads: `data/<org>__<dataset>/`
- GitHub folder downloads: `data/<folder-name>/`

## Troubleshooting

- **403 with message about “public gated repositories”:**
  Update your Hugging Face token permissions (fine-grained token setting) and re-authenticate.

- **Windows “Access is denied” while copying:**
  The GitHub folder downloader performs in-place overwrite/merge to be resilient to OneDrive/Windows file locks.

---

# Finetuning (ROCm / AMD)

This repo also includes scripts to LoRA-finetune an instruct model for Text2Cypher.

## 1) Create/activate venv

```bash
cd /home/reddy/Documents/Thesis_Sync/Finetuning
python -m venv .venv
source .venv/bin/activate
pip install -U pip
```

## 2) Install PyTorch ROCm wheels (choose the ROCm index that matches your GPU)

For newer GPUs (e.g. `gfx1151`), ROCm 6.2 wheels are typically required:

```bash
pip install torch torchvision torchaudio --index-url https://download.pytorch.org/whl/rocm6.2
```

If you have a Ryzen AI APU / `gfx1151` (e.g. Radeon 8060S), you may need AMD's gfx1151-specific wheels:

```bash
pip install torch torchvision torchaudio --index-url https://repo.amd.com/rocm/whl/gfx1151/
```

If you see errors like `HIP error: invalid device function` or segfaults when moving a large model to GPU, your system ROCm kernel driver/runtime may be too old for these wheels; follow AMD's ROCm installation instructions for Ryzen AI APUs and reboot.

Verify:

```bash
python - <<'PY'
import torch
print(torch.__version__)
print(torch.version.hip)
print(torch.cuda.is_available())
print(torch.cuda.device_count())
PY
```

### If you hit: "HIP error: invalid device function" (gfx1151)

Some very new AMD GPUs report an ISA (e.g. `gfx1151`) that may not be included in the PyTorch wheel’s compiled arch list.

Fix (only if needed): set the override in `.env`:

```bash
HSA_OVERRIDE_GFX_VERSION=11.0.2
```

Important:
- If you are using a ROCm stack that already supports `gfx1151` (for example, the `rocm/pytorch` Docker image with ROCm 7.1.1), forcing `HSA_OVERRIDE_GFX_VERSION` may cause hard crashes (segfaults) in basic GPU ops.
- Prefer leaving it unset unless you specifically see `HIP error: invalid device function`.

## 3) Install remaining deps

```bash
pip install -r requirements.txt
```

## 4) Hugging Face auth (required for gated LLaMA models)

```bash
## Option A: put token in .env (recommended)
##   HF_TOKEN=hf_...
## Option B: export it in your shell
export HF_TOKEN="hf_..."
```

## 5) Train LoRA

Dataset: `finalized_data/train_general.jsonl`

```bash
python train_lora_llama31_rocm.py \
  --model meta-llama/Meta-Llama-3.1-8B-Instruct \
  --data finalized_data/train_general.jsonl \
  --output lora_llama31_text2cypher_general
```

## 6) Sanity-check inference

```bash
python sanity_check_inference.py \
  --model meta-llama/Meta-Llama-3.1-8B-Instruct \
  --adapter lora_llama31_text2cypher_general \
  --data finalized_data/train_general.jsonl
```
