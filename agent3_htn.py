"""Agent 3 – HTN Generation Agent (Qwen3-32B by default via Lemonade or llama.cpp).

Given a robot inspection task description, enriched building KG context
(from Agent 2's iterative graph exploration), and optionally Agent 2's
reasoning output, generates a structured Hierarchical Task Network (HTN)
plan as JSON.

HTN planning requires genuine reasoning about task decomposition,
preconditions, ordering, and spatial navigation — the 32B CoT model is
essential for this. Reasoning-capable models may emit <think>…</think>
blocks, which are stripped from the output.

Uses the llama.cpp llama-server OpenAI-compatible API
(Docker: kyuz0/amd-strix-halo-toolboxes).

Configure via env vars:
  BIMGRAPHRAG_LLAMA_BASE_URL  (default: http://localhost:8000)
    BIMGRAPHRAG_LLAMA_MODEL     (default: Qwen3-32B)
"""
from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from dataclasses import dataclass


@dataclass(frozen=True)
class HTNError(Exception):
    message: str

    def __str__(self) -> str:  # pragma: no cover
        return self.message


_LLAMA_BASE = lambda: os.getenv("BIMGRAPHRAG_LLAMA_BASE_URL",
                               os.getenv("BIMGRAPHRAG_VLLM_BASE_URL", "http://localhost:8000"))
_LLAMA_MODEL = lambda: os.getenv("BIMGRAPHRAG_LLAMA_MODEL",
                                 os.getenv("BIMGRAPHRAG_VLLM_MODEL", "Qwen3-32B"))

# ---------------------------------------------------------------------------
# Shared static prefix — MUST be byte-identical to agent2_reasoning._BIM_ROBOT_CONTEXT
# so lemonade's KV cache, populated during Agent 2's reasoning call, is reused
# here on Agent 3's HTN call (prefix cache hit, saves ~1s TTFT per query).
# ---------------------------------------------------------------------------
_BIM_ROBOT_CONTEXT = (
    "You are an expert AI assistant for BIM-based robot inspection planning. "
    "You work with a Neo4j knowledge graph containing three layers:\n"
    "1. IFC/LBD building instances — Site→Building→Storey→containsElement→"
    "Wall/Door/Window/Stair/Column/Slab/Railing/Space. "
    "Storey labels: ['KG'], ['EG'], ['1.OG'], ['2.OG'], ['Dach']. "
    "Relationship direction: (Storey)-[:containsElement]->(Element) only. "
    "In this KG, storeys and many targetable elements are identified by label "
    "values such as EG, 1.OG, OG-1-Treppe-03, 1OG-A-4-3, 1OG-Fenster-1-2, or 2OG-Balkon-2-1; prefer label/uri "
    "matching because name may be null for many elements. When a question names a specific BIM identifier, first verify that identifier exists in the current KG and never assume a previous dataset's element names exist.\n"
    "2. OBRNIT ontology — Class→Class edges encoding robot capabilities: "
    "OBRNITRobot PERFORMS OBRNITNavigationTask and OBRNITInspectionTask; "
    "OBRNITUGV CAN_USE Stair; Stair IS OBRNITLink (navigation link between floors); "
    "OBRNITLiDAR and OBRNITDepthCamera USED_FOR OBRNITNavigationTask; "
    "OBRNITLiDAR CAN_DETECT OBRNITWallDefect and OBRNITFloorDefect; "
    "OBRNITObstacleForRobot AFFECTS OBRNITMovement.\n"
    "3. OBRNIT robot instance — FLIRPackBot is an OBRNITRobot / OBRNITUGV (ground robot) "
    "equipped with LiDAR, RGBCamera, and ThermalCamera sensors.\n\n"
)

_SYSTEM_PROMPT = (
    _BIM_ROBOT_CONTEXT
    + "You are also an expert HTN (Hierarchical Task Network) planner.\n"
    "You handle ALL types of BIM knowledge graph queries — not only robot inspection tasks.\n\n"
    "STEP 1 — Classify the query into one of these categories:\n"
    "  A. **Building metadata**: project name, building name, site/location.\n"
    "  B. **Building statistics**: floor areas, storey counts, level heights, element totals.\n"
    "  C. **Element inventory / breakdown**: lists of walls, doors, windows, stairs, beams, columns with counts, types, sizes, percentages.\n"
    "  D. **Spatial / room queries**: largest rooms, room details, space areas.\n"
    "  E. **Structural system**: structural system type, beam types, column types.\n"
    "  F. **OBRNIT ontology**: robot capabilities, sensor types, task classes, defect categories, navigation ontology.\n"
    "  G. **Robot inspection / navigation**: the robot must physically navigate and inspect a BIM element.\n\n"
    "STEP 2 — Generate the HTN plan adapted to the category:\n"
    "  • For categories A–F (informational queries): use operators like query_graph, extract_data, "
    "aggregate_results, format_response. Subtasks should reflect the data retrieval and processing "
    "steps needed. Do NOT fabricate physical robot navigation or sensor deployment.\n"
    "  • For category G (inspection/navigation): use operators like navigate_to, deploy_sensor, "
    "inspect_element, use_stair, report_findings. Include spatial reasoning and preconditions.\n"
    "  • If the retrieved context or Agent 2 reasoning says a requested BIM element is missing, "
    "return an infeasible grounded plan with no fabricated actions.\n\n"
    "GROUNDING RULE: When Agent 2's answer or the KG context already contains specific factual "
    "values (project name, building name, site location, counts, IDs, dimensions), you MUST "
    "embed those exact literal values as parameters in your HTN subtasks. Do NOT write subtasks "
    "that describe how to look up data that is already present in the context. "
    "Never use placeholder text like '<project_name>' or 'retrieved_value' — "
    "always substitute the real value from Agent 2's answer or the KG rows.\n\n"
    "Return ONLY valid JSON with this exact top-level structure:\n"
    "{\n"
    '  "query_category": "<A|B|C|D|E|F|G>",\n'
    '  "task": "<top-level task name>",\n'
    '  "goal": "<one-sentence goal description>",\n'
    '  "methods": [\n'
    "    {\n"
    '      "name": "<method name>",\n'
    '      "description": "<what this method achieves>",\n'
    '      "subtasks": [\n'
    "        {\n"
    '          "name": "<subtask name>",\n'
    '          "type": "compound" | "primitive",\n'
    '          "operator": "<operator name, required if type is primitive>",\n'
    '          "parameters": { "<key>": "<value>" },\n'
    '          "preconditions": ["<condition string>"],\n'
    '          "effects": ["<effect string>"]\n'
    "        }\n"
    "      ]\n"
    "    }\n"
    "  ],\n"
    '  "total_estimated_steps": <integer>\n'
    "}"
)


def _llama_chat(
    messages: list[dict[str, str]],
    *,
    temperature: float = 0.15,
    max_tokens: int = 16384,
    timeout_s: int = 600,  # Increased from 300s to handle long 32B model generation
) -> str:
    """Call the llama.cpp llama-server OpenAI-compatible chat API.

    Strip any `<think>...</think>` reasoning blocks before returning content.
    """
    payload = {
        "model": _LLAMA_MODEL(),
        "messages": messages,
        "max_tokens": max_tokens,
        "temperature": temperature,
        "n_keep": -1,  # preserve full prefix in KV cache (matches agent2)
    }

    url = f"{_LLAMA_BASE().rstrip('/')}/v1/chat/completions"
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url, data=data, headers={"Content-Type": "application/json"}, method="POST"
    )

    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
        raw = json.loads(resp.read().decode("utf-8", errors="replace"))

    if "choices" not in raw:
        err = raw.get("error", {})
        msg = err.get("message", json.dumps(raw)[:300]) if isinstance(err, dict) else str(err)
        raise RuntimeError(f"LLM server error: {msg}")

    content = raw["choices"][0]["message"]["content"]
    # Strip <think>…</think> block (DeepSeek-R1 always produces thinking tokens)
    content = re.sub(r"<think>.*?</think>\s*", "", content, flags=re.DOTALL).strip()
    return content


def _extract_json(text: str) -> dict:
    """Best-effort extraction of a JSON object from model output."""
    text = text.strip()
    try:
        return json.loads(text, strict=False)
    except json.JSONDecodeError:
        pass
    m = re.search(r"```(?:json)?\s*\n?(.*?)\n?\s*```", text, re.DOTALL)
    if m:
        try:
            return json.loads(m.group(1).strip(), strict=False)
        except json.JSONDecodeError:
            pass
    m = re.search(r"\{.*\}", text, re.DOTALL)
    if m:
        try:
            return json.loads(m.group(0), strict=False)
        except json.JSONDecodeError:
            pass
    raise ValueError(f"Could not extract JSON from model output: {text[:1000]}")


def generate_htn_plan(
    task_description: str,
    building_context: dict | None = None,
    reasoning_context: dict | None = None,
) -> dict:
    """Use the configured 32B reasoning model to generate an HTN inspection plan.

    Parameters
    ----------
    task_description : str
        The user’s inspection task description.
    building_context : dict | None
        Enriched subgraph from Agent 2’s iterative exploration (nodes, edges, rows).
    reasoning_context : dict | None
        Agent 2’s reasoning output (answer, reasoning_steps, key_entities).
        Provides grounded analysis for the HTN planner.

    Returns dict with keys: task, goal, methods, total_estimated_steps.
    """
    if not task_description or not task_description.strip():
        raise HTNError("Task description is required.")

    ctx = ""
    if building_context:
        # -- Property trimming (IFC nodes carry huge geometry blobs) -----------
        _KEEP_PROPS = {
            "uri", "name", "label", "globalId", "description",
            "objectType", "reference", "typ",
        }
        _MAX_CONTEXT_CHARS = 16000  # keep well within context window

        def _trim_node(n: dict) -> dict:
            trimmed = {"id": n.get("id"), "labels": n.get("labels", [])}
            props = n.get("properties", {})
            kept = {k: v for k, v in props.items() if k in _KEEP_PROPS}
            if kept:
                trimmed["properties"] = kept
            return trimmed

        nodes = building_context.get("nodes", [])
        edges = building_context.get("edges", [])
        rows = building_context.get("rows", [])
        parts: list[str] = []
        used = 0
        if nodes:
            trimmed_nodes = [_trim_node(n) for n in nodes[:30]]
            block = f"Nodes ({len(nodes)}):\n" + json.dumps(trimmed_nodes, separators=(',', ':'))
            if used + len(block) < _MAX_CONTEXT_CHARS:
                parts.append(block)
                used += len(block)
        if edges:
            block = f"Relationships ({len(edges)}):\n" + json.dumps(edges[:30], separators=(',', ':'))
            if used + len(block) < _MAX_CONTEXT_CHARS:
                parts.append(block)
                used += len(block)
        if rows:
            # Trim row values that contain nested node dicts
            trimmed_rows = []
            for row in rows[:20]:
                tr = {}
                for k, v in row.items():
                    if isinstance(v, dict) and "properties" in v:
                        tr[k] = _trim_node(v)
                    else:
                        tr[k] = v
                trimmed_rows.append(tr)
            block = f"Rows ({len(rows)}):\n" + json.dumps(trimmed_rows, separators=(',', ':'))
            if used + len(block) < _MAX_CONTEXT_CHARS:
                parts.append(block)
                used += len(block)
        if parts:
            ctx = f"Retrieved Knowledge Graph Context ({len(nodes)} nodes, {len(edges)} relationships, {len(rows)} rows):\n" + "\n\n".join(parts)

    # Collect Agent 2 reasoning sections — answer goes FIRST so model sees
    # confirmed facts before raw KG context, maximising grounding.
    reasoning_sections: list[str] = []
    if reasoning_context:
        ans = reasoning_context.get("answer", "")
        if ans:
            reasoning_sections.append(
                "Agent 2 Answer (CONFIRMED FACTS — embed these literal values "
                "directly in plan parameters):\n" + ans
            )
        steps = reasoning_context.get("reasoning_steps", [])
        if steps:
            reasoning_sections.append(
                "Reasoning steps:\n"
                + "\n".join(f"  {i+1}. {s}" for i, s in enumerate(steps))
            )
        entities = reasoning_context.get("key_entities", [])
        if entities:
            reasoning_sections.append(
                "Key entities identified: "
                + ", ".join(str(e) for e in entities)
            )

    msg_parts: list[str] = [f"Question: {task_description}"]
    if reasoning_sections:
        msg_parts.append("\n".join(reasoning_sections))
    if ctx:
        msg_parts.append(ctx)
    msg_parts.append(
        "Using the confirmed factual values above (substitute them literally into "
        "plan parameters — do not describe how to retrieve already-retrieved data), "
        "classify this query and generate a complete grounded HTN plan as JSON."
    )

    user_msg = "\n\n".join(msg_parts)

    messages = [
        {"role": "system", "content": _SYSTEM_PROMPT},
        {"role": "user", "content": user_msg},
    ]

    try:
        raw = _llama_chat(messages, temperature=0.15, max_tokens=4096)
    except Exception as exc:
        raise HTNError(
            f"Agent 3 generation failed: {type(exc).__name__}: {exc}"
        ) from exc

    try:
        result = _extract_json(raw)
    except Exception as exc:
        raise HTNError(
            f"Agent 3 returned malformed response: {type(exc).__name__}: {exc}"
        ) from exc

    if not isinstance(result, dict):
        raise HTNError("Agent 3 JSON response is not an object.")

    return result
