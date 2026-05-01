# BIM GraphRAG System

A semantic knowledge graph construction and LLM-powered reasoning system for Building Information Modeling. This repository contains the complete pipeline for importing BIM/LBD data into Neo4j, post-processing with OBRNIT ontology mappings, and providing LLM-based semantic reasoning over the graph.

**Key components:**
- BIM/LBD TTL importer with automatic OBRNIT ontology linking
- Neo4j post-processing pipeline (7 mandatory + optional semantic inspection steps)
- Fine-tuned Llama-3.1-8B model for Cypher query generation
- Streamlit UI with multi-agent reasoning (Cypher generation, semantic reasoning, HTN planning, evaluation)
- Docker Compose orchestration (Neo4j, vLLM servers, Streamlit UI)

---

## Quick Start (Docker)

Prerequisites: `docker` and `docker-compose` installed.

```bash
# Start all services (Neo4j + inference servers + Streamlit)
docker-compose up -d

# Wait ~30 seconds for services to initialize
docker-compose ps

# Open browser to http://localhost:8604
```

Services will be available at:
- **Streamlit UI:** http://localhost:8604
- **Neo4j Browser:** http://localhost:7474 (user: neo4j, password: in `.env`)

---

## What's Included

- **Python scripts:** KG construction, post-processing, embedding, LLM inference
- **Cypher queries:** `cypher/` folder with graph transformation and verification queries
- **Data samples:** `data/` folder with example BIM/LBD TTL files
- **Finetuning assets:** `Finetuning/` folder with training code and configs

**NOT version-controlled (too large, in `.gitignore`):**
- `merged_llama31_bim_cypher/` — Fine-tuned Llama-3.1-8B model (15 GB). Must be present for Docker Compose. Download separately or restore from thesis backup.

---

## Manual Setup (Local Python + Docker Neo4j)

### 1. Create Python Environment

On **Linux/macOS:**
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

On **Windows PowerShell:**
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

### 2. Start Neo4j
```bash
docker-compose up -d neo4j
# Wait for health check (~15 seconds)
docker-compose ps


### 3. Import BIM Data & Run Post-Processing

**Always import BOTH the BIM TTL and OBRNIT TTL before post-processing.** The first import clears the database; subsequent imports use `--no-delete` to preserve existing data.

```bash
# First import (clears DB):
python import_lbd_full.py data/AC-20-Smiley-West-10-Bldg_LBD.ttl

# Second import (preserves BIM, adds OBRNIT):
python import_lbd_full.py data/OBRNITTTL.ttl --no-delete

# Run post-processing pipeline:
python run_postprocess.py

# Optional: include semantic inspection layer (slower):
python run_postprocess.py --include-semantic-inspection
```

### 4. Embed Graph Nodes (Optional)

For vector-based semantic search:
```bash
python embed_kg_nodes.py
```

### 5. Extract Schema for LLM

```bash
python extract_kg_schema.py
```

### 6. Start Streamlit UI

```bash
# Option A: Using convenience launcher
./run.sh

# Option B: Using .venv directly
source .venv/bin/activate
streamlit run streamlitapp.py

# Option C: With explicit environment (Linux/macOS)
NEO4J_PASSWORD=password123 .venv/bin/streamlit run streamlitapp.py
```

---

## Understanding Post-Processing

The post-processing pipeline executes these 7 mandatory Cypher steps:

1. **Derive direct OBRNIT edges** from OWL restrictions
2. **Link OBRNIT individuals to classes** + deduplication (`INSTANCE_OF`)
3. **Materialize bot:Space → OBRNITNode** convenience edges
4. **Bridge IFC/LBD instances to BEO/BOT classes** (Wall/Door/Window/Space/Storey)
5. **Archive datatype-property** domain/range links
6. **Archive class→restriction** links
7. **Manual graph check** (read-only verification)

**Expected result counts after full run:**
- Wall `INSTANCE_OF`: 281 | Door: 171 | Window: 80 | Space: 99 | Storey: 5
- `OBRNITClass` nodes: 190
- Semantic links (`IS_POTENTIAL_INSPECTION_TARGET`, `CAN_DETECT`, etc.): 0 by default, or non-zero with `--include-semantic-inspection`

---

## Standalone Python Scripts

### CLI Inference (Fine-tuned Cypher Model)

One-shot question → Cypher generation against the active vLLM server:

```bash
python infer_finetuned.py "Find all walls and their materials"

# With custom server/model:
python infer_finetuned.py --vllm-url http://localhost:8001 --model bim_cypher \
  "List 3 walls"
```

### Embedding Models

Node embeddings use `sentence-transformers`. On first run, the embedding model is downloaded from Hugging Face:

```bash
# Pre-download embedding model (speeds up first UI run):
python -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('all-MiniLM-L6-v2')"
```

---

## Environment Variables

| Variable | Default | Purpose |
|----------|---------|---------|
| `NEO4J_URI` | `bolt://neo4j:7687` | Neo4j connection (Docker) or `bolt://localhost:7687` (local) |
| `NEO4J_PASSWORD` | `password123` | Neo4j auth password |
| `BIMGRAPHRAG_LLAMA_BASE_URL` | `http://lemonade:8000/api` | Inference server for multi-agent reasoning |
| `BIMGRAPHRAG_CYPHER_VLLM_BASE_URL` | `http://vllm-cypher:8001` | vLLM Cypher server (or `http://localhost:8001` locally) |
| `BIMGRAPHRAG_MAX_NEW_TOKENS` | `256` | Max tokens for LLM generation (reduce for faster testing) |

---

## Advanced Topics

### Fine-tuning the Cypher Model

See [Finetuning/README.md](Finetuning/README.md) for training a custom Llama-3.1-8B model on your BIM queries.

### Running Locally with GPU (ROCm)

If you have a compatible AMD GPU and ROCm drivers installed, you can run inference locally without Docker:

```bash
# GPU smoke test (should finish instantly):
python - <<'PY'
import torch
assert torch.cuda.is_available()
x = torch.randn((256,256), device='cuda', dtype=torch.float16)
y = torch.randn((256,256), device='cuda', dtype=torch.float16)
z = x @ y
torch.cuda.synchronize()
print('ok', float(z.sum().cpu()))
PY
```

If the test hangs, the GPU compute path is not working on your setup. Use Docker or CPU-only inference instead.

### Troubleshooting

**Docker services not starting:**
- Check Docker is running: `docker ps`
- View logs: `docker-compose logs -f`
- Verify ports are free: `lsof -i :7474` (Neo4j), `lsof -i :8604` (Streamlit)

**"Neo4j connection refused":**
- Ensure Neo4j container is healthy: `docker-compose ps neo4j`
- If using local Python + Docker Neo4j, use `NEO4J_URI=bolt://localhost:7687`

**Streamlit "command not found":**
- Always activate the venv first: `source .venv/bin/activate` (or use `./run.sh`)

**Slow embedding on first run:**
- Embedding model downloads from Hugging Face. This is normal and only happens once. Subsequent runs are cached.

Windows note: you may see a warning about Hugging Face cache symlinks. This is harmless.
To remove it, enable Windows Developer Mode or run Python as Administrator, or set:
- `HF_HUB_DISABLE_SYMLINKS_WARNING=1`

LLM nodes/edges extraction (optional):
- This uses a local Ollama server by default.
- Install Ollama, start it, and pull a small model (example): `ollama pull llama3.2:3b`
- If `ollama` is not recognized on Windows, add the Ollama install folder to your PATH (often `%LOCALAPPDATA%\Programs\Ollama`) or call the full path to `ollama.exe`.
- Configure via env vars:
	- `BIMGRAPHRAG_OLLAMA_MODEL` (default: `llama3.2:3b`)
	- `BIMGRAPHRAG_OLLAMA_BASE_URL` (default: `http://localhost:11434`)

### Multi-Agent Pipeline (Agent 2 + Agent 3)

The Streamlit UI includes two additional agents that run after the Cypher subgraph is retrieved:

**Agent 2 – Reasoning (Qwen3-32B dense, `agent2_reasoning.py`)**
- Receives the original question + retrieved Neo4j subgraph
- Uses iterative graph exploration plus reasoning to produce a grounded answer
- Returns: `answer`, `reasoning_steps`, `key_entities`, `confidence`, and an enriched subgraph
- Uses the same 32B dense reasoning model as Agent 3 via `BIMGRAPHRAG_LLAMA_MODEL`

**Agent 3 – HTN Inspection Plan (Qwen3-32B dense, `agent3_htn.py`)**
- Generates a Hierarchical Task Network plan for robot inspection tasks
- Consumes Agent 2's enriched graph context and reasoning output
- Returns: `task`, `goal`, `methods` (with subtasks/operators), `total_estimated_steps`
- Enable in UI: check the **"Generate HTN inspection plan"** checkbox before pressing Ask

**Backend choice: Lemonade for Agent 2 and Agent 3**
- Default Docker stack: `lemonade` serves `extra.Qwen3-32B-Q4_K_M.gguf`
- Thesis comparison service: `vllm-baseline` serves unfine-tuned `Meta-Llama-3.1-8B-Instruct` for Agent 1 A/B comparison
- Thesis validation service: `lemonade-judge` serves `extra.Llama-3.3-70B-Instruct-Q4_K_M.gguf`
- Agent 1 still uses the fine-tuned Llama-3.1-8B Cypher model via `vllm-cypher`
- Local runs can override the model alias with `BIMGRAPHRAG_LLAMA_MODEL`

KG schema for the LLM (recommended):
- Extract labels + relationship types from Neo4j into `kg_schema.json`:
  - Set env vars: `NEO4J_URI`, `NEO4J_USERNAME`, `NEO4J_PASSWORD` (optional: `NEO4J_DATABASE`)
  - Run: `python extract_kg_schema.py`
- The Streamlit app will automatically use `kg_schema.json` if present; otherwise it falls back to a small default schema in `kg_schema.py`.

KG full-text search:
- The old keyword-extraction + Neo4j full-text retrieval path is not part of the current thesis runtime.
- The related helper modules were archived during cleanup.
- The active UI path is: LLM Cypher generation → Neo4j subgraph → Agent 2 reasoning → Agent 3 HTN planning.

KG vector enrichment (import-time / optional):
- The current Streamlit UI does not call Neo4j vector search.
- Embedding utilities are still kept because `import_lbd_full.py --embed` and `embed_kg_nodes.py`
  use them to populate embeddings and create a Neo4j vector index.
- This is useful for KG enrichment even though vector retrieval is disabled in the main app.

You can populate embeddings either as a separate step (recommended for large graphs) or directly after import:
- Separate step: `python embed_kg_nodes.py`
- During import: `python import_lbd_full.py <file.ttl> --embed`

To embed everything during import (all nodes):
- `python import_lbd_full.py <file.ttl> --embed --embed-label "*" --embed-add-label Vectorized --vector-index-label Vectorized`

1) Set Neo4j connection env vars:
	- `NEO4J_URI` (default: `bolt://localhost:7687`)
	- `NEO4J_USERNAME` (default: `neo4j`)
	- `NEO4J_PASSWORD`
	- `NEO4J_DATABASE` (optional)

2) Populate embeddings in Neo4j (one-time / as needed):
- By default, this embeds **all remaining** nodes that do not yet have an embedding.
- If your `.venv` is activated: `python embed_kg_nodes.py`
- Or run explicitly (Windows): `& .\.venv\Scripts\python.exe embed_kg_nodes.py`
- To cap a run: `python embed_kg_nodes.py --limit 5000`

Embedding *all nodes* (regardless of label):
- `python embed_kg_nodes.py --label "*" --add-label Vectorized`
- Then point vector search at that label: set `BIMGRAPHRAG_VEC_LABEL=Vectorized`

3) Optional vector-index config env vars:
	- `BIMGRAPHRAG_VEC_INDEX` (default: `bimgraphrag_vector`)
	- `BIMGRAPHRAG_VEC_LABEL` (default: `Resource`)
	- `BIMGRAPHRAG_VEC_PROP` (default: `embedding`)
	- `BIMGRAPHRAG_VEC_K` (default: `5`)

If vector index creation/search fails, the most common causes are:
- Neo4j version/config does not support vector indexes / `db.index.vector.queryNodes`
- No embeddings were written to the configured label/property

## Notes
- Neo4j itself is not bundled here.
- If `IFCtoLBD` has its own Python requirements, install those as needed.