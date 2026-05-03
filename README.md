# BIMGRAPHRAG

> **Automated task planning using BIM knowledge graphs and large language models**

---

## Table of Contents

1. [Thesis Report](#thesis-report)
2. [What Is This?](#what-is-this)
3. [Before You Start — Download the Models](#before-you-start--download-the-models)
4. [Quick Start (Docker)](#quick-start-docker)
5. [What You Can Do](#what-you-can-do)
6. [System Architecture](#system-architecture)
7. [Local Python Setup (Advanced)](#local-python-setup-advanced)
8. [Understanding the Pipeline](#understanding-the-pipeline)
9. [Troubleshooting](#troubleshooting)
10. [Project Files](#project-files)

---

## Thesis Report

The full written thesis is available in this repository:

📄 **[MT_Sudarsan_Reddy.pdf](./MT_Sudarsan_Reddy.pdf)**

The report covers:
- **Background** — BIM, knowledge graphs, LLMs, and robotics ontologies
- **Methodology** — The BIMGraphRAG pipeline design and multi-agent architecture
- **Implementation** — System engineering, fine-tuning, and deployment on AMD hardware
- **Validation** — Benchmark results comparing the fine-tuned model vs. baseline
- **Conclusion** — Findings, limitations, and future directions

---

## What Is This?

This system lets you **ask natural language questions about a building** and get intelligent answers powered by Large Language Models (LLMs) and a knowledge graph.

For example, you can ask:
- *"Which rooms on Floor 2 are accessible to a ground robot?"*
- *"Generate an inspection plan for the staircase area."*
- *"What walls are near the main entrance?"*

Behind the scenes, the system:
1. Converts your question into a graph database query (Cypher)
2. Searches a knowledge graph of the building (walls, rooms, stairs, doors, etc.)
3. Reasons over the results using a powerful LLM
4. Generates structured robot inspection plans when needed

---

## Before You Start — Download the Models

> ⚠️ **This is the most important setup step.** The system will not start without the model files.

The system uses **three local AI models** that you must download manually and place in a specific folder.

### Step 1 — Create the models folder

Open a terminal and run:

```bash
mkdir -p ~/models
```

This creates the folder `/home/<your-username>/models` where all model files must be placed.

---

### Step 2 — Download the model files

Download all three `.gguf` files from HuggingFace and save them into `~/models`:

#### 🧠 Model 1 — Qwen3-32B (Main reasoning model — Agents 2 & 3)
- **File to download:** `Qwen3-32B-Q4_K_M.gguf` (~20 GB)
- 🔗 **Download page:** https://huggingface.co/unsloth/Qwen3-32B-GGUF?show_file_info=Qwen3-32B-Q4_K_M.gguf

#### ⚡ Model 2 — Qwen3-0.6B (Speed-up helper — Speculative decoding draft model)
- **File to download:** `Qwen3-0.6B-Q4_K_M.gguf` (~0.4 GB)
- 🔗 **Download page:** https://huggingface.co/unsloth/Qwen3-0.6B-GGUF?show_file_info=Qwen3-0.6B-Q4_K_M.gguf

#### ⚖️ Model 3 — Llama-3.3-70B (Judge model — Evaluation & HTN scoring)
- **File to download:** `Llama-3.3-70B-Instruct-Q4_K_M.gguf` (~40 GB)
- 🔗 **Download page:** https://huggingface.co/unsloth/Llama-3.3-70B-Instruct-GGUF?show_file_info=Llama-3.3-70B-Instruct-Q4_K_M.gguf

> **Tip:** On each HuggingFace page, click the **"download"** icon next to the `.gguf` filename. You can also use `wget` or the HuggingFace CLI if you prefer command-line downloads.

---

### Step 3 — Verify your models folder

After downloading, your `~/models` folder should look like this:

```
~/models/
├── Qwen3-32B-Q4_K_M.gguf          (~20 GB)
├── Qwen3-0.6B-Q4_K_M.gguf         (~0.4 GB)
└── Llama-3.3-70B-Instruct-Q4_K_M.gguf  (~40 GB)
```

You can verify with:
```bash
ls -lh ~/models/
```

---

## Quick Start (Docker)

Once the models are in place, starting the full system is one command.

**Requirements:**
- [Docker](https://docs.docker.com/get-docker/) installed and running
- [Docker Compose](https://docs.docker.com/compose/install/) (included with Docker Desktop)
- AMD GPU with ROCm support (the system is tuned for AMD Strix Halo / iGPU with large VRAM)

### Start the system

```bash
# Start core services in the correct order (recommended)
docker compose up -d neo4j vllm-cypher
# Wait ~3 minutes for vllm-cypher to be healthy, then:
docker compose up -d lemonade
# Wait ~3 minutes for lemonade to load the model, then:
docker compose up -d app-lemonade
```

Or simply start everything at once (Docker will handle dependencies):
```bash
docker compose up -d
```

### Open the UI

Once services are up (allow ~5 minutes total on first run):

| What | URL |
|------|-----|
| 🖥️ **Main UI** | http://localhost:8604 |
| 🗄️ **Neo4j Graph Browser** | http://localhost:7474 |

Neo4j login: **user:** `neo4j` &nbsp;|&nbsp; **password:** `password123`

### Stop the system

```bash
docker compose down
```

---

## What You Can Do

### In the Streamlit UI (http://localhost:8604)

| Feature | Description |
|---------|-------------|
| 💬 **Ask Questions** | Type any natural language question about the building |
| 🔍 **View Cypher Queries** | See the graph query the LLM generated |
| 🗺️ **Explore Graph Results** | Browse walls, stairs, spaces, robot capabilities |
| 🤖 **Generate Inspection Plans** | Get step-by-step HTN robot navigation plans |
| ⚖️ **Compare Models** | A/B test the fine-tuned model vs. the baseline |

### Start the Judge (for evaluation)

The Llama-3.3-70B judge model runs as a separate service used to evaluate the quality of generated inspection plans:

```bash
docker compose up -d lemonade-judge
```

### Start the Baseline (for A/B comparison)

The baseline is the unmodified `Meta-Llama-3.1-8B-Instruct` model served via vLLM. It **auto-downloads from HuggingFace** on first start — no manual file download needed.

```bash
docker compose --profile compare up -d vllm-baseline
```

---

## System Architecture

```
Your Question
      │
      ▼
┌─────────────────────────────────────────────────────┐
│                   Streamlit UI (port 8604)           │
└─────────┬──────────────┬──────────────┬─────────────┘
          │              │              │
          ▼              ▼              ▼
   ┌─────────────┐ ┌──────────────┐ ┌──────────────┐
   │  Agent 1    │ │  Agent 2     │ │  Agent 3     │
   │  Cypher Gen │ │  Graph Explr │ │  HTN Planner │
   │  (vLLM)     │ │  (Lemonade)  │ │  (Lemonade)  │
   │  port 8001  │ │  port 13305  │ │  port 13305  │
   └──────┬──────┘ └──────┬───────┘ └──────────────┘
          │               │
          ▼               ▼
   ┌────────────────────────────┐
   │     Neo4j Knowledge Graph  │
   │   (BIM + Robotics Ontology)│
   │         port 7687          │
   └────────────────────────────┘
```

### Services Overview

| Service | Port | Model | Purpose |
|---------|------|-------|---------|
| `vllm-cypher` | 8001 | Fine-tuned Llama-3.1-8B | Agent 1: converts questions to Cypher queries |
| `lemonade` | 13305 | Qwen3-32B + Qwen3-0.6B draft | Agents 2 & 3: graph reasoning + plan generation |
| `neo4j` | 7474 / 7687 | — | BIM knowledge graph database |
| `app-lemonade` | 8604 | — | Streamlit web interface |
| `lemonade-judge` | 8002 | Llama-3.3-70B | Optional: evaluate plan quality |
| `vllm-baseline` | 8003 | Llama-3.1-8B (untuned) | Optional: A/B comparison |

---

## Local Python Setup (Advanced)

If you want to run the Python scripts directly without Docker (e.g., for development or data import):

```bash
# 1. Create a virtual environment
python3 -m venv .venv
source .venv/bin/activate        # On Windows: .\.venv\Scripts\Activate.ps1

# 2. Install dependencies
pip install -r requirements.txt

# 3. Point to your Neo4j instance (Docker still provides Neo4j)
export NEO4J_URI=bolt://localhost:7687

# 4. Import building data (optional — Docker already includes sample data)
python import_lbd_full.py data/AC-20-Smiley-West-10-Bldg_LBD.ttl
python import_lbd_full.py data/OBRNITTTL.ttl --no-delete
python run_postprocess.py

# 5. Launch the UI
streamlit run streamlitapp.py
```

---

## Understanding the Pipeline

### Knowledge Graph Post-Processing

After importing BIM data, the `run_postprocess.py` script links the building geometry with the robotics ontology (OBRNIT). This runs 7 transformation steps:

```bash
python run_postprocess.py
```

| Step | What it does |
|------|-------------|
| 1 | Derive direct OBRNIT edges from OWL restrictions |
| 2 | Link OBRNIT individuals to classes + deduplication |
| 3 | Materialize bot:Space → OBRNITNode convenience edges |
| 4 | Bridge IFC/LBD instances to BEO/BOT classes (Wall/Door/Window/Space/Storey) |
| 5 | Archive datatype-property domain/range links |
| 6 | Archive class→restriction links |
| 7 | Read-only graph verification |

**Expected counts after a full run:**
- Wall `INSTANCE_OF`: 281 | Door: 171 | Window: 80 | Space: 99 | Storey: 5
- `OBRNITClass` nodes: 190

---

## Troubleshooting

| Problem | Solution |
|---------|----------|
| **Services won't start** | Make sure Docker is running: `docker ps`. Check logs: `docker compose logs -f` |
| **"Connection refused" on UI** | Neo4j takes ~15s to start. Wait and retry: `docker compose ps` |
| **Models not loading** | Verify files are in `~/models/` with exact filenames. Run: `ls -lh ~/models/` |
| **Port already in use** | Change port numbers in `docker-compose.yml` for the conflicting service |
| **Out of memory / VRAM errors** | Start services one at a time in order: neo4j → vllm-cypher → lemonade → app |
| **Slow on first run** | The fine-tuned Cypher model (~8GB) auto-downloads from HuggingFace once |

---

## Project Files

```
thesis_v1/
├── streamlitapp.py          — Main web UI (Streamlit)
├── agent2_reasoning.py      — Graph exploration + LLM reasoning (ReAct loop)
├── agent3_htn.py            — HTN inspection plan generation
├── llm_graph_extraction.py  — Cypher query generation (Agent 1)
├── neo4j_cypher_runner.py   — Graph query execution
├── evaluator.py             — Plan evaluation + scoring
├── import_lbd_full.py       — Import BIM/LBD data into Neo4j
├── run_postprocess.py       — Link BIM data with robotics ontology
├── docker-compose.yml       — Full service stack definition
├── Dockerfile               — App container definition
├── requirements.txt         — Python dependencies
├── Finetuning/              — Model fine-tuning code
├── cypher/                  — Graph transformation queries
└── data/                    — Sample BIM/LBD files (.ttl)
```

---

## Models Reference

| Role | Model | Where it lives |
|------|-------|----------------|
| **Agent 1 — Cypher generation** | Fine-tuned Llama-3.1-8B ([Sudarsan-996/BIMCYPHER](https://huggingface.co/Sudarsan-996/BIMCYPHER)) | Auto-downloaded by Docker |
| **Agents 2 & 3 — Reasoning** | Qwen3-32B-Q4_K_M.gguf | `~/models/` (manual download) |
| **Speculative decoding draft** | Qwen3-0.6B-Q4_K_M.gguf | `~/models/` (manual download) |
| **Judge — Plan evaluation** | Llama-3.3-70B-Instruct-Q4_K_M.gguf | `~/models/` (manual download) |

---

*Master's Thesis — Sudarsan Reddy Katam*
