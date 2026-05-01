"""Agent 2 – KG Reasoning Agent (Qwen3-32B by default via Lemonade or llama.cpp).

Given a natural-language question and a BIM knowledge graph subgraph retrieved
from Neo4j (IFC/LBD building elements + OBRNIT robot/sensor/task ontology),
reasons step-by-step and returns a structured JSON answer.

Provides three modes:
1. ``reason_over_subgraph``  — single-shot reasoning over an already-retrieved subgraph.
2. ``explore_and_reason``    — **iterative graph exploration** inspired by
   Think-on-Graph (ToG, ICLR 2024) and FSKE.  The LLM analyses the question +
   schema + initial subgraph, generates focused exploration Cypher queries,
   executes them against Neo4j, accumulates all results, then reasons over the
   complete context.  This drastically improves multi-hop / cross-storey /
   navigation queries.
3. ``refine_cypher_query``   — repairs a Cypher query that returned empty results.

Uses the llama.cpp llama-server OpenAI-compatible API
(Docker: kyuz0/amd-strix-halo-toolboxes).
Reasoning-capable models may emit <think>…</think> blocks, which are stripped
before JSON parsing.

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
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass


@dataclass(frozen=True)
class ReasoningError(Exception):
    message: str

    def __str__(self) -> str:  # pragma: no cover
        return self.message


_LLAMA_BASE = lambda: os.getenv("BIMGRAPHRAG_LLAMA_BASE_URL",
                               os.getenv("BIMGRAPHRAG_VLLM_BASE_URL", "http://localhost:8000"))
_LLAMA_MODEL = lambda: os.getenv("BIMGRAPHRAG_LLAMA_MODEL",
                                 os.getenv("BIMGRAPHRAG_VLLM_MODEL", "Qwen3-32B"))

# 8B merged AWQ model for Cypher refinement (faster, domain-specific) — still on vLLM
_CYPHER_VLLM_BASE = lambda: os.getenv("BIMGRAPHRAG_CYPHER_VLLM_BASE_URL", "http://localhost:8001")
_CYPHER_VLLM_MODEL = lambda: os.getenv("BIMGRAPHRAG_CYPHER_VLLM_MODEL", "bim_cypher")

_SYSTEM_PROMPT = (
    "You are an expert in Building Information Modelling (BIM) and robot inspection planning. "
    "You reason over knowledge graph data from Neo4j containing IFC/LBD building elements "
    "(walls, doors, windows, spaces, storeys) and OBRNIT robot/sensor/task ontology concepts "
    "(robots, RGB cameras, LiDAR, thermal cameras, inspection tasks, defects). "
    "Given a question and retrieved graph context, reason step by step to produce a concise answer. "
    "Return ONLY valid JSON with exactly these keys:\n"
    '  "answer": a concise string answer to the question,\n'
    '  "reasoning_steps": a list of strings, each one reasoning step,\n'
    '  "key_entities": a list of entity name strings used in your reasoning,\n'
    '  "confidence": one of "high", "medium", or "low"'
)

_REFINE_SYSTEM_PROMPT = (
    "You are a Neo4j Cypher expert for a BIM knowledge graph. "
    "A previous Cypher query returned empty results (0 nodes, 0 edges, 0 rows). "
    "Your task is to reason about WHY the query failed and generate a corrected Cypher query.\n"
    "Common BIM graph issues to consider:\n"
    "- Specific BIM identifiers may live in head(n.label), n.name, or n.uri — verify exact identifiers against the current KG instead of assuming a previous dataset's names exist\n"
    "- Use case-insensitive matching for identifiers, for example toLower(coalesce(head(n.label), n.name, '')) = toLower('...')\n"
    "- OBRNITRobot does not have a direct relationship to Wall; reach it via OBRNIT class edges\n"
    "- Prefer broad MATCH first then filter, rather than overly specific relationship chains\n"
    "- Use OPTIONAL MATCH for uncertain relationships\n"
    'Return ONLY valid JSON with exactly two keys: {"reasoning": "<your step by step thought process>", "cypher": "<corrected Cypher query>"}'
)

# ---------------------------------------------------------------------------
# Shared static prefix — identical in agent2_reasoning and agent3_htn.
# Placed first in system prompts so lemonade's KV cache, populated on the
# Agent2 Phase-3 reasoning call, is reused (prefix cache hit) for Agent3.
# Requires --cache-reuse ≤ 128 in lemonade llamacpp-args (see docker-compose).
# ---------------------------------------------------------------------------
_BIM_ROBOT_CONTEXT = (
    "You are an expert AI assistant for BIM-based robot inspection planning. "
    "You work with a Neo4j knowledge graph containing three layers:\n"
    "1. IFC/LBD building instances — Site→Building→Storey→containsElement→"
    "Wall/Door/Window/Stair/Column/Beam/Slab/Railing/Space. "
    "Storey labels: ['KG'], ['EG'], ['1.OG'], ['2.OG'], ['Dach']. "
    "Relationship direction: (Storey)-[:containsElement]->(Element) only. "
    "In this KG, storeys and many targetable elements are identified by label "
    "values such as EG, 1.OG, OG-1-Treppe-03, 1OG-A-4-3, 1OG-Fenster-1-2, or 2OG-Balkon-2-1; prefer label/uri "
    "matching because name may be null for many elements. When a question names a specific BIM identifier, first verify that identifier exists in the current KG and never assume a previous dataset's element names exist.\n"
    "2. OBRNIT ontology — Class→Class edges encoding robot capabilities: "
    "OBRNITRobot PERFORMS OBRNITNavigationTask and OBRNITInspectionTask; "
    "OBRNITUGV CAN_USE Stair; Stair IS OBRNITLink (navigation link between floors); "
    "OBRNITLiDAR and OBRNITDepthCamera USED_FOR OBRNITNavigationTask; "
    "ontology-only defect category questions should query Class nodes by uri, for example "
    "OBRNITWallDefect, OBRNITFloorDefect, and OBRNITRoofDefect; specific defect classes link to those categories via IS; "
    "ontology-only topic questions such as furniture, temporary structures, and distribution elements should also query OBRNIT Class nodes by uri and nearby Class-to-Class edges; "
    "OBRNITObstacleForRobot AFFECTS OBRNITMovement.\n"
    "3. OBRNIT robot instance — FLIRPackBot is an OBRNITRobot / OBRNITUGV (ground robot) "
    "equipped with LiDAR, RGBCamera, and ThermalCamera sensors.\n\n"
)

# ---------------------------------------------------------------------------
# Exploration prompt — for iterative graph exploration (ToG / FSKE approach)
# ---------------------------------------------------------------------------

_EXPLORE_SYSTEM_PROMPT = """\
You are a Neo4j Cypher expert for a BIM + OBRNIT robot inspection knowledge graph.

The graph has two layers:

**BIM / LBD layer** (instance data):
  Site -> hasBuilding -> Building -> hasStorey -> Storey -> containsElement -> Wall/Door/Window/Stair/Column/Slab/Railing/Furniture/Beam
    Storey labels are LIST properties: ['KG'], ['EG'], ['1.OG'], ['2.OG'], ['Dach']
    Most targetable BIM element identifiers in this KG are stored in label, not name.
        Current identifier patterns often look like 1OG-A-4-3 (wall), 1OG-Fenster-1-2 (window), 2OG-Balkon-2-1 (door), and OG-1-Treppe-03 (stair).
    Prefer head(n.label) or uri for matching because wall/door/window name may be null.
  Examples:
        MATCH (st:Storey {label: ['1.OG']})-[:containsElement]->(s:Stair) RETURN st.label, head(s.label), s.uri
        MATCH (st:Storey)-[:containsElement]->(w:Wall) WHERE head(w.label) = '1OG-A-4-3' RETURN st.label, head(w.label), w.uri

**OBRNIT ontology layer** (Class-level edges — BOTH sides are :Class nodes, filter by uri):
  OBRNITRobot PERFORMS OBRNITNavigationTask, OBRNITInspectionTask
  OBRNITUGV CAN_USE Stair (the BEO Stair class — a :Class node)
  Stair IS OBRNITLink (stairs are navigation links between floors)
  Stair AFFECTS OBRNITNavigationTask
  OBRNITNavigationTask USES OBRNITPathPlanning, OBRNITNavigationSensor
  OBRNITNavigationTask HAS OBRNITNavigationNetwork
  OBRNITLiDAR / OBRNITDepthCamera USED_FOR OBRNITNavigationTask
    OBRNITWallDefect / OBRNITFloorDefect / OBRNITRoofDefect are ontology defect-category :Class nodes
    Specific defect classes connect via (:Class)-[:IS]->(:Class) to those category nodes
  OBRNITObstacleForRobot AFFECTS OBRNITMovement, CAUSES OBRNITPathReplanning
  Examples:
    MATCH (c:Class)-[:PERFORMS]->(t:Class) WHERE c.uri CONTAINS 'OBRNITRobot' RETURN c.uri, t.uri
    MATCH (c:Class)-[:CAN_USE]->(t:Class) WHERE c.uri CONTAINS 'OBRNITUGV' RETURN c.uri, t.uri
    MATCH (c:Class)-[:IS]->(t:Class) WHERE c.uri CONTAINS 'Stair' RETURN c.uri, t.uri
        MATCH (c:Class) WHERE c.uri =~ 'https://www\\.obrnit\\.info/obrnitfiles/OBRNIT(Wall|Floor|Roof)Defect' RETURN c.uri
        MATCH (specific:Class)-[:IS]->(category:Class) WHERE category.uri CONTAINS 'WallDefect' RETURN specific.uri, category.uri

**OBRNIT individual layer** (instance data for robot):
  OBRNITRobot-FLIRPackBot HAS LiDAR, RGBCamera, ThermalCamera, Processor
  Example: MATCH (r:OBRNITRobot)-[:HAS]->(s) RETURN r.uri, labels(s), s.uri

CRITICAL RULES:
- Storey containsElement direction is ALWAYS: (Storey)-[:containsElement]->(Element) — NEVER the reverse
- OBRNIT ontology edges connect :Class to :Class (not typed nodes like :Stair)
  CORRECT:   MATCH (c:Class)-[:CAN_USE]->(t:Class) WHERE c.uri CONTAINS 'UGV'
  INCORRECT: MATCH (c:Class)-[:CAN_USE]->(s:Stair)
- For ontology-only defect taxonomy questions, prefer :Class uri matching and :IS links. Do not start from Storey/containsElement unless the user asks about specific BIM instances.
- For ontology-only topic questions such as furniture, temporary structures, or distribution elements, prefer OBRNIT :Class uri matching and nearby Class-to-Class edges. Do not start from Storey/containsElement unless the user asks about BIM instances.
- If the question names a specific wall/door/window/stair/space identifier, first include an exact existence query using head(label), name, or uri.
- If that exact lookup returns no rows, report that the target is missing from the current KG instead of inferring that it exists.
- PREFER returning full nodes: RETURN st, w instead of RETURN st.label, w.name, w.uri
  This ensures the graph driver captures node labels and all properties automatically.
  Only use property returns (w.name, w.uri) when you need to filter or limit specific fields.
- Return at most 5 queries, each targeting ONE specific aspect
- Only include queries for information NOT already in the initial context

Return ONLY valid JSON:
{"queries": ["MATCH ...", "MATCH ..."], "rationale": ["why query 1", "why query 2"]}"""


_KNOWN_STOREY_LABELS = {"KG", "EG", "1.OG", "2.OG", "Dach"}
_ELEMENT_KEYWORDS = {
    "Wall": ("wall", "wand"),
    "Door": ("door", "tür", "tur"),
    "Window": ("window", "fenster"),
    "Stair": ("stair", "stairs", "staircase", "treppe", "treppen"),
    "Space": ("space", "spaces", "room", "rooms", "raum", "räume"),
}
_IDENTIFIER_TOKEN_RE = re.compile(r"[A-Za-z0-9ÄÖÜäöü]+(?:[._-][A-Za-z0-9ÄÖÜäöü]+)+")
_ELEMENT_QUERY_META = {
    "Wall": {"label": "Wall", "alias": "w", "relation": "containsElement"},
    "Door": {"label": "Door", "alias": "d", "relation": "containsElement"},
    "Window": {"label": "Window", "alias": "win", "relation": "containsElement"},
    "Stair": {"label": "Stair", "alias": "s", "relation": "containsElement"},
    "Space": {"label": "Space", "alias": "sp", "relation": "hasSpace"},
}
_DEFECT_CATEGORY_STEMS = {
    "Wall": ("wall", "walls", "wand", "wande", "wände"),
    "Floor": ("floor", "floors", "boden", "böden"),
    "Roof": ("roof", "roofs", "dach", "dächer"),
}
_ONTOLOGY_TOPIC_KEYWORDS = {
    "Furniture": ("furniture",),
    "TemporaryStructure": ("temporary structure", "temporary structures"),
    "DistributionElement": ("distribution element", "distribution elements"),
}


def _escape_cypher_string(value: str) -> str:
    return value.replace("\\", "\\\\").replace("'", "\\'")


def _build_identifier_match_expr(element_type: str, alias: str, target: str) -> str:
    escaped = _escape_cypher_string(target)
    if element_type == "Space":
        return (
            f"toLower(coalesce({alias}.name, '')) = toLower('{escaped}') OR "
            f"toLower(coalesce({alias}.longName, '')) CONTAINS toLower('{escaped}') OR "
            f"toLower(coalesce(toString({alias}.label), '')) CONTAINS toLower('{escaped}') OR "
            f"toLower(coalesce({alias}.uri, '')) CONTAINS toLower('{escaped}')"
        )
    return (
        f"toLower(coalesce({alias}.name, '')) = toLower('{escaped}') OR "
        f"toLower(coalesce(head({alias}.label), '')) = toLower('{escaped}') OR "
        f"toLower(coalesce({alias}.uri, '')) CONTAINS toLower('{escaped}')"
    )


def _extract_question_targets(question: str) -> dict[str, set[str]]:
    targets = {element_type: set() for element_type in _ELEMENT_KEYWORDS}

    for element_type, keywords in _ELEMENT_KEYWORDS.items():
        keyword_alt = "|".join(re.escape(keyword) for keyword in keywords)
        pattern = re.compile(
            rf"\b(?:{keyword_alt})(?:\s+(?:named|label(?:ed)?|id(?:entifier)?|uri))?\s+['\"]?({_IDENTIFIER_TOKEN_RE.pattern})['\"]?",
            re.IGNORECASE,
        )
        for match in pattern.finditer(question):
            token = match.group(1).strip(" '\".,;:()[]{}!?")
            if token and token not in _KNOWN_STOREY_LABELS:
                targets[element_type].add(token)

    for match in _IDENTIFIER_TOKEN_RE.finditer(question):
        token = match.group(0).strip(" '\".,;:()[]{}!?")
        if not token or token in _KNOWN_STOREY_LABELS:
            continue
        if any(token in values for values in targets.values()):
            continue
        window = question[max(0, match.start() - 24): min(len(question), match.end() + 24)].casefold()
        for element_type, keywords in _ELEMENT_KEYWORDS.items():
            if any(keyword.casefold() in window for keyword in keywords):
                targets[element_type].add(token)
                break

    return {element_type: values for element_type, values in targets.items() if values}


def _build_question_target_queries(question_targets: dict[str, set[str]]) -> list[str]:
    queries: list[str] = []
    for element_type, targets in question_targets.items():
        meta = _ELEMENT_QUERY_META[element_type]
        alias = meta["alias"]
        relation = meta["relation"]
        label = meta["label"]
        if element_type == "Space":
            identifier_expr = f"coalesce({alias}.name, {alias}.longName, toString({alias}.label), {alias}.uri)"
        else:
            identifier_expr = f"coalesce(head({alias}.label), {alias}.name, {alias}.uri)"
        for target in sorted(targets):
            escaped = _escape_cypher_string(target)
            queries.append(
                f"MATCH (st:Storey)-[:{relation}]->({alias}:{label}) "
                f"WHERE {_build_identifier_match_expr(element_type, alias, target)} "
                f"RETURN '{label}' AS elementType, '{escaped}' AS requestedTarget, "
                f"st.label AS storey, {identifier_expr} AS matchedIdentifier, {alias}.uri AS matchedUri "
                f"LIMIT 5"
            )
    return queries


def _build_defect_category_template_queries(question: str) -> list[str]:
    q_lower = question.casefold()
    if not any(token in q_lower for token in ("defect", "defects", "damage", "damages", "category", "categories")):
        return []

    stems = [
        stem
        for stem, keywords in _DEFECT_CATEGORY_STEMS.items()
        if any(keyword in q_lower for keyword in keywords)
    ]
    if not stems:
        return []

    regex_alt = "|".join(sorted(stems))
    category_pattern = rf"https://www\.obrnit\.info/obrnitfiles/OBRNIT({regex_alt})Defect"
    escaped_pattern = _escape_cypher_string(category_pattern)
    return [
        "MATCH (category:Class) "
        f"WHERE category.uri =~ '{escaped_pattern}' "
        "RETURN replace(category.uri, 'https://www.obrnit.info/obrnitfiles/', '') AS defectCategory, "
        "category.uri AS defectCategoryUri "
        "ORDER BY defectCategory",
        "MATCH (specific:Class)-[:IS]->(category:Class) "
        f"WHERE category.uri =~ '{escaped_pattern}' "
        "RETURN replace(category.uri, 'https://www.obrnit.info/obrnitfiles/', '') AS defectCategory, "
        "replace(specific.uri, 'https://www.obrnit.info/obrnitfiles/', '') AS specificDefect, "
        "specific.uri AS specificDefectUri "
        "ORDER BY defectCategory, specificDefect LIMIT 200",
    ]


def _build_ontology_topic_template_queries(question: str) -> list[str]:
    q_lower = question.casefold()
    if not any(marker in q_lower for marker in ("ontology", "class", "classes", "obrnit")):
        return []

    fragments = [
        fragment
        for fragment, keywords in _ONTOLOGY_TOPIC_KEYWORDS.items()
        if any(keyword in q_lower for keyword in keywords)
    ]
    if not fragments:
        return []

    queries: list[str] = []
    for fragment in fragments:
        escaped = _escape_cypher_string(fragment)
        queries.append(
            "MATCH (c:Class) "
            "WHERE c.uri CONTAINS 'https://www.obrnit.info/obrnitfiles/' "
            f"AND c.uri CONTAINS '{escaped}' "
            "RETURN replace(c.uri, 'https://www.obrnit.info/obrnitfiles/', '') AS ontologyClass, "
            "c.uri AS ontologyClassUri "
            "ORDER BY ontologyClassUri"
        )
        queries.append(
            "MATCH (src:Class)-[rel]->(dst:Class) "
            f"WHERE src.uri CONTAINS '{escaped}' "
            "AND type(rel) IN ['IS', 'subClassOf', 'HAS', 'INCLUDES', 'AFFECTS', 'USES', 'PERFORMS'] "
            "RETURN src.uri AS src, type(rel) AS relType, dst.uri AS tgt "
            "ORDER BY src, relType, tgt LIMIT 50"
        )
        queries.append(
            "MATCH (src:Class)-[rel]->(dst:Class) "
            f"WHERE dst.uri CONTAINS '{escaped}' "
            "AND type(rel) IN ['IS', 'subClassOf', 'HAS', 'INCLUDES', 'AFFECTS', 'USES', 'PERFORMS'] "
            "RETURN src.uri AS src, type(rel) AS relType, dst.uri AS tgt "
            "ORDER BY src, relType, tgt LIMIT 50"
        )

    return queries


def _collect_question_target_hits(rows: list[dict]) -> tuple[dict[str, set[str]], list[dict[str, str]]]:
    found_by_type: dict[str, set[str]] = {}
    details: list[dict[str, str]] = []
    for row in rows:
        element_type = row.get("elementType")
        requested = row.get("requestedTarget")
        matched = row.get("matchedIdentifier")
        if not isinstance(element_type, str) or not isinstance(requested, str):
            continue
        if not isinstance(matched, str) or not matched.strip():
            continue
        found_by_type.setdefault(element_type, set()).add(requested.casefold())
        details.append(
            {
                "elementType": element_type,
                "requestedTarget": requested,
                "matchedIdentifier": matched,
                "storey": str(row.get("storey", "")),
            }
        )
    return found_by_type, details


def _build_missing_target_response(
    question: str,
    question_targets: dict[str, set[str]],
    merged_rows: list[dict],
) -> tuple[list[dict[str, str]], list[dict[str, str]], dict | None]:
    found_by_type, found_details = _collect_question_target_hits(merged_rows)
    missing_targets: list[dict[str, str]] = []

    for element_type, targets in question_targets.items():
        for target in sorted(targets):
            if target.casefold() not in found_by_type.get(element_type, set()):
                missing_targets.append({"elementType": element_type, "target": target})

    if not missing_targets:
        return missing_targets, found_details, None

    missing_text = ", ".join(
        f"{item['elementType'].lower()} '{item['target']}'" for item in missing_targets
    )
    answer = (
        f"The requested {missing_text} was not found in the current knowledge graph, "
        "so I cannot produce a grounded inspection or navigation plan for it."
    )

    reasoning_steps = [
        f"The question explicitly names {missing_text}.",
        "Exact lookup queries checked the current KG against label, name, and uri fields for the requested target identifiers.",
        f"No exact match was returned for {missing_text}, so the task cannot be grounded to a real BIM element in this dataset.",
    ]
    if found_details:
        found_summary = ", ".join(
            f"{item['matchedIdentifier']} ({item['elementType']})" for item in found_details[:5]
        )
        reasoning_steps.append(f"Other explicitly requested targets that were found: {found_summary}.")
    if any(keyword in question.lower() for keyword in ("navigate", "inspection", "inspect", "robot")):
        reasoning_steps.append(
            "The graph may still contain robot capabilities and stair connectivity, but without the requested BIM target the specific inspection request remains unsupported."
        )

    response = {
        "answer": answer,
        "reasoning_steps": reasoning_steps,
        "key_entities": [item["target"] for item in missing_targets],
        "confidence": "high",
        "missing_targets": missing_targets,
        "found_targets": found_details,
    }
    return missing_targets, found_details, response


def _llama_chat(
    messages: list[dict[str, str]],
    *,
    temperature: float = 0.6,
    max_tokens: int = 4096,
    timeout_s: int = 300,
) -> str:
    """Call the llama.cpp llama-server OpenAI-compatible chat API.

    Strip any `<think>...</think>` reasoning blocks before JSON parsing.
    """
    payload = {
        "model": _LLAMA_MODEL(),
        "messages": messages,
        "max_tokens": max_tokens,
        "temperature": temperature,
        "n_keep": -1,  # preserve full prefix in KV cache if context window fills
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

    raw_content = raw["choices"][0]["message"]["content"]
    # Strip <think>…</think> block if present (thinking-mode output)
    content = re.sub(r"<think>.*?</think>\s*", "", raw_content, flags=re.DOTALL).strip()
    if not content:
        m = re.search(r"\{.*\}", raw_content, re.DOTALL)
        content = m.group(0).strip() if m else raw_content.strip()
    return content


def _cypher_vllm_chat(
    messages: list[dict[str, str]],
    *,
    temperature: float = 0.3,
    max_tokens: int = 2048,
    timeout_s: int = 120,
) -> str:
    """Call the 8B merged AWQ Cypher server for tasks like Cypher refinement.

    Routes to the fine-tuned Llama-3.1-8B model (merged LoRA + AWQ 4-bit)
    which is faster and domain-specific for Cypher generation/repair.
    Still served via vLLM.
    """
    payload = {
        "model": _CYPHER_VLLM_MODEL(),
        "messages": messages,
        "max_tokens": max_tokens,
        "temperature": temperature,
    }

    url = f"{_CYPHER_VLLM_BASE().rstrip('/')}/v1/chat/completions"
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url, data=data, headers={"Content-Type": "application/json"}, method="POST"
    )

    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
        raw = json.loads(resp.read().decode("utf-8", errors="replace"))

    return raw["choices"][0]["message"]["content"].strip()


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


def reason_over_subgraph(
    question: str,
    subgraph: dict,
) -> dict:
    """Use the configured 32B reasoning model to reason over a KG subgraph.

    Returns dict with keys: answer, reasoning_steps, key_entities, confidence.
    """
    if not question or not question.strip():
        return {
            "answer": "",
            "reasoning_steps": [],
            "key_entities": [],
            "confidence": "low",
        }

    context_parts: list[str] = []
    nodes = subgraph.get("nodes", [])
    edges = subgraph.get("edges", [])
    rows = subgraph.get("rows", [])
    if nodes:
        context_parts.append("Nodes:\n" + json.dumps(nodes, indent=2))
    if edges:
        context_parts.append("Relationships:\n" + json.dumps(edges, indent=2))
    if rows:
        context_parts.append(
            "Query rows (first 20):\n" + json.dumps(rows[:20], indent=2)
        )
    context = (
        "\n\n".join(context_parts) if context_parts else "No graph data was retrieved."
    )

    user_msg = (
        f"Question: {question}\n\n"
        f"Retrieved Knowledge Graph Context:\n{context}\n\n"
        "Reason step by step, then return your answer as JSON."
    )

    messages = [
        {"role": "system", "content": _SYSTEM_PROMPT},
        {"role": "user", "content": user_msg},
    ]

    try:
        # Generate analysis
        raw = _llama_chat(messages, temperature=0.6, max_tokens=4096)
    except Exception as exc:
        raise ReasoningError(
            f"Agent 2 generation failed: {type(exc).__name__}: {exc}"
        ) from exc

    try:
        result = _extract_json(raw)
    except Exception as exc:
        raise ReasoningError(
            f"Agent 2 returned malformed response: {type(exc).__name__}: {exc}"
        ) from exc

    if not isinstance(result, dict):
        raise ReasoningError("Agent 2 JSON response is not an object.")

    return result


# ---------------------------------------------------------------------------
# Iterative Graph Exploration (Think-on-Graph / FSKE approach)
# ---------------------------------------------------------------------------

def _format_subgraph_context(subgraph: dict, label: str = "") -> str:
    """Format a subgraph dict into a compact text summary.

    Trims node properties to only essential ones to keep the context
    within the LLM's context window.
    """
    _MAX_CONTEXT_CHARS = 32000
    _MAX_NODES = 60
    _MAX_EDGES = 80
    _MAX_ROWS = 50

    # Essential properties to keep (lowercase for matching)
    _KEEP_PROPS = {
        "uri", "name", "label", "globalId", "description",
        "objectType", "reference", "typ",
    }

    def _trim_node(n: dict) -> dict:
        """Keep only essential properties to avoid context overflow."""
        trimmed = {"id": n.get("id"), "labels": n.get("labels", [])}
        props = n.get("properties", {})
        kept = {k: v for k, v in props.items() if k in _KEEP_PROPS}
        if kept:
            trimmed["properties"] = kept
        return trimmed

    parts: list[str] = []
    used_chars = 0

    def _append_part(title: str, payload: str) -> None:
        nonlocal used_chars

        sep = "\n\n" if parts else ""
        remaining = _MAX_CONTEXT_CHARS - used_chars - len(sep)
        if remaining <= 0:
            return

        block = title + payload
        if len(block) <= remaining:
            parts.append(block)
            used_chars += len(sep) + len(block)
            return

        min_payload_chars = 64
        title_room = remaining - len(title)
        if title_room < min_payload_chars:
            return

        truncated = payload[: title_room - len("... [truncated]")] + "... [truncated]"
        block = title + truncated
        parts.append(block)
        used_chars += len(sep) + len(block)

    prefix = f"[{label}] " if label else ""
    nodes = subgraph.get("nodes", [])
    edges = subgraph.get("edges", [])
    rows = subgraph.get("rows", [])
    if nodes:
        trimmed_nodes = [_trim_node(n) for n in nodes[:_MAX_NODES]]
        _append_part(
            f"{prefix}Nodes (showing {len(trimmed_nodes)} of {len(nodes)}):\n",
            json.dumps(trimmed_nodes, separators=(',', ':')),
        )
    if edges:
        _append_part(
            f"{prefix}Relationships (showing {min(len(edges), _MAX_EDGES)} of {len(edges)}):\n",
            json.dumps(edges[:_MAX_EDGES], separators=(',', ':')),
        )
    if rows:
        # Trim row values too
        trimmed_rows = []
        for row in rows[:_MAX_ROWS]:
            tr = {}
            for k, v in row.items():
                if isinstance(v, dict) and "properties" in v:
                    tr[k] = _trim_node(v)
                else:
                    tr[k] = v
            trimmed_rows.append(tr)
        _append_part(
            f"{prefix}Rows (showing {len(trimmed_rows)} of {len(rows)}):\n",
            json.dumps(trimmed_rows, separators=(',', ':')),
        )
    return "\n\n".join(parts) if parts else f"{prefix}No data."


def explore_and_reason(
    question: str,
    initial_subgraph: dict,
    schema: dict,
    *,
    max_exploration_queries: int = 5,
    run_cypher_fn=None,
    on_status=None,
) -> dict:
    """Iterative graph exploration followed by grounded reasoning.

    Inspired by Think-on-Graph (ToG, ICLR 2024) and Fine-grained Stateful
    Knowledge Exploration (FSKE).

    Phase 1 — **Exploration Planning** (1 LLM call):
        Given the question, schema, and initial subgraph, the LLM generates
        focused Cypher queries to retrieve additional graph context.

    Phase 2 — **Execution** (fast, Neo4j only):
        All exploration queries are executed and results accumulated.

    Phase 3 — **Grounded Reasoning** (1 LLM call):
        The LLM reasons over the complete accumulated context.

    Parameters
    ----------
    question : str
        The user's natural-language question.
    initial_subgraph : dict
        The subgraph already retrieved by the initial Cypher query.
    schema : dict
        The KG schema (node_labels, relationship_types, relationship_patterns).
    max_exploration_queries : int
        Max exploration queries the LLM may generate (default 5).
    run_cypher_fn : callable(str) -> dict | None
        Function to execute a Cypher query and return a subgraph dict.
        If None, exploration is skipped and only reasoning runs.
    on_status : callable(str) -> None | None
        Optional callback for progress messages.

    Returns
    -------
    dict with keys: answer, reasoning_steps, key_entities, confidence,
         exploration_queries (list of Cypher queries executed).
    """
    if not question or not question.strip():
        return {
            "answer": "",
            "reasoning_steps": [],
            "key_entities": [],
            "confidence": "low",
            "exploration_queries": [],
        }

    def _status(msg: str) -> None:
        if on_status:
            on_status(msg)

    # ── Phase 1: Exploration Planning ──────────────────────────────────────
    exploration_queries: list[str] = []

    if run_cypher_fn is not None:
        initial_context = _format_subgraph_context(initial_subgraph, "Initial query")

        # Keep schema summary compact to fit within context window
        patterns = schema.get("relationship_patterns", [])

        explore_user_msg = (
            f"Question: {question}\n\n"
            f"Graph relationship patterns:\n"
            + "\n".join(patterns)  # all patterns (135) for full coverage
            + "\n\n"
            f"Initial subgraph data already retrieved:\n{initial_context}\n\n"
            f"Generate up to {max_exploration_queries} additional Cypher queries "
            "to retrieve the missing graph context needed to answer this question. "
            "Think about what BIM elements, OBRNIT ontology concepts, navigation links, "
            "sensors, tasks, and spatial relationships are relevant. /no_think"
        )

        _status("Planning graph exploration…")
        try:
            messages = [
                {"role": "system", "content": _EXPLORE_SYSTEM_PROMPT},
                {"role": "user", "content": explore_user_msg},
            ]
            raw_plan = _llama_chat(
                messages,
                temperature=0.3,
                max_tokens=1024,
            )
            plan = _extract_json(raw_plan)
            raw_queries = plan.get("queries", [])
            if isinstance(raw_queries, list):
                exploration_queries = [
                    q.strip() for q in raw_queries
                    if isinstance(q, str) and q.strip()
                ][:max_exploration_queries]
        except Exception:
            # If planning fails, fall through to reasoning with initial data only
            exploration_queries = []

    # ── Phase 1b: Deterministic expansion queries ───────────────────────
    # These always-correct queries supplement the LLM-generated ones.
    # They fire based on entities found in the initial subgraph + question keywords.
    deterministic_queries: list[str] = []
    q_lower = question.lower()
    question_targets = _extract_question_targets(question)

    # --- Dynamic entity extraction from initial subgraph ---
    _storey_labels: set[str] = set()
    _wall_names: set[str] = set()
    _door_names: set[str] = set()
    _window_names: set[str] = set()
    _element_names: set[str] = set()  # catch-all for any BIM element

    for n in initial_subgraph.get("nodes", []):
        labels = n.get("labels", [])
        props = n.get("properties", {})
        name = props.get("name", "")
        if "Storey" in labels:
            sl = props.get("label")
            if isinstance(sl, list) and sl:
                _storey_labels.add(sl[0])
        if "Wall" in labels and name:
            _wall_names.add(name)
        if "Door" in labels and name:
            _door_names.add(name)
        if "Window" in labels and name:
            _window_names.add(name)
        if "Element" in labels and name:
            _element_names.add(name)

    _wall_names.update(question_targets.get("Wall", set()))
    _door_names.update(question_targets.get("Door", set()))
    _window_names.update(question_targets.get("Window", set()))

    # Also scan rows for entity names and storey labels
    for row in initial_subgraph.get("rows", []):
        for k, v in row.items():
            if isinstance(v, list) and len(v) == 1:
                row_label = str(v[0]).strip()
                if row_label in _KNOWN_STOREY_LABELS:
                    _storey_labels.add(row_label)
            if isinstance(v, str):
                if v.strip() in _KNOWN_STOREY_LABELS:
                    _storey_labels.add(v.strip())
                v_low = v.lower()
                if v_low.startswith("wand"):
                    _wall_names.add(v)
                elif v_low.startswith(("tür", "tur", "door")):
                    _door_names.add(v)
                elif v_low.startswith(("fenster", "window")):
                    _window_names.add(v)

    # --- Map question keywords to storey German labels ---
    _FLOOR_MAP = {
        "basement": "KG", "cellar": "KG", "keller": "KG", "kg": "KG",
        "ground floor": "EG", "floor 0": "EG", "ground level": "EG", "erdgeschoss": "EG", "eg": "EG",
        "1st floor": "1.OG", "first floor": "1.OG", "floor 1": "1.OG", "1st": "1.OG",
        "1. obergeschoss": "1.OG", "1.og": "1.OG", "1 og": "1.OG",
        "2nd floor": "2.OG", "second floor": "2.OG", "floor 2": "2.OG", "2nd": "2.OG",
        "2. obergeschoss": "2.OG", "2.og": "2.OG", "2 og": "2.OG",
        "attic": "Dach", "roof": "Dach", "roof level": "Dach", "top floor": "Dach",
        "dachgeschoss": "Dach", "dach": "Dach",
    }
    _mentioned_storeys: set[str] = set(_storey_labels)  # from subgraph
    for kw, german in _FLOOR_MAP.items():
        if kw in q_lower:
            _mentioned_storeys.add(german)

    deterministic_queries.extend(_build_question_target_queries(question_targets))
    deterministic_queries.extend(_build_defect_category_template_queries(question))
    deterministic_queries.extend(_build_ontology_topic_template_queries(question))

    # --- Determine which BIM element types the question is about ---
    _asks_wall = any(kw in q_lower for kw in ["wall", "wand"])
    _asks_door = any(kw in q_lower for kw in ["door", "tür", "tur"])
    _asks_window = any(kw in q_lower for kw in ["window", "fenster"])
    _asks_stair = any(kw in q_lower for kw in [
        "stair", "stairs", "staircase", "treppe", "treppen",
    ])
    _asks_space = any(kw in q_lower for kw in [
        "room", "rooms", "space", "spaces", "raum", "räume",
    ])
    _asks_element = any(kw in q_lower for kw in ["element", "component", "inspect"])

    # --- Generate storey × element queries dynamically ---
    for storey_label in _mentioned_storeys:
        sl_clause = f"{{label: ['{storey_label}']}}"

        # Query walls on this storey (with specific names if known, else all)
        if _asks_wall or _wall_names:
            if _wall_names:
                for wn in _wall_names:
                    deterministic_queries.append(
                        f"MATCH (st:Storey {sl_clause})-[:containsElement]->(w:Wall) "
                        f"WHERE {_build_identifier_match_expr('Wall', 'w', wn)} "
                        f"RETURN st.label AS storey, coalesce(head(w.label), w.name, w.uri) AS wall, w.uri AS wallUri"
                    )
            elif _asks_wall:
                deterministic_queries.append(
                    f"MATCH (st:Storey {sl_clause})-[:containsElement]->(w:Wall) "
                    f"RETURN st.label AS storey, coalesce(head(w.label), w.name, w.uri) AS wall, w.uri AS wallUri LIMIT 10"
                )

        # Query doors on this storey
        if _asks_door or _door_names:
            if _door_names:
                for dn in _door_names:
                    deterministic_queries.append(
                        f"MATCH (st:Storey {sl_clause})-[:containsElement]->(d:Door) "
                        f"WHERE {_build_identifier_match_expr('Door', 'd', dn)} "
                        f"RETURN st.label AS storey, coalesce(head(d.label), d.name, d.uri) AS door, d.uri AS doorUri"
                    )
            elif _asks_door:
                deterministic_queries.append(
                    f"MATCH (st:Storey {sl_clause})-[:containsElement]->(d:Door) "
                    f"RETURN st.label AS storey, coalesce(head(d.label), d.name, d.uri) AS door, d.uri AS doorUri LIMIT 10"
                )

        # Query windows on this storey
        if _asks_window or _window_names:
            if _window_names:
                for wn in _window_names:
                    deterministic_queries.append(
                        f"MATCH (st:Storey {sl_clause})-[:containsElement]->(win:Window) "
                        f"WHERE {_build_identifier_match_expr('Window', 'win', wn)} "
                        f"RETURN st.label AS storey, coalesce(head(win.label), win.name, win.uri) AS window, win.uri AS windowUri"
                    )
            elif _asks_window:
                deterministic_queries.append(
                    f"MATCH (st:Storey {sl_clause})-[:containsElement]->(win:Window) "
                    f"RETURN st.label AS storey, coalesce(head(win.label), win.name, win.uri) AS window, win.uri AS windowUri LIMIT 10"
                )

        # Query spaces on this storey with room labels and area details
        if _asks_space:
            deterministic_queries.append(
                f"MATCH (st:Storey {sl_clause})-[:hasSpace]->(s:Space) "
                f"RETURN st.label AS storey, s.label AS spaceLabel, s.longName AS longName, "
                f"s.netFloorArea AS netFloorArea, s.grossFloorArea AS grossFloorArea, "
                f"s.uri AS spaceUri "
                f"ORDER BY coalesce(s.netFloorArea, 0) DESC, coalesce(s.grossFloorArea, 0) DESC "
                f"LIMIT 15"
            )

        # Query stairs on this storey with key properties
        if _asks_stair:
            deterministic_queries.append(
                f"MATCH (st:Storey {sl_clause})-[:containsElement]->(s:Stair) "
                f"RETURN st.label AS storey, head(s.label) AS stairLabel, "
                f"s.riserHeight AS riserHeight, s.numberOfTreads AS numberOfTreads, "
                f"s.isExternal AS isExternal, s.uri AS stairUri "
                f"ORDER BY stairLabel LIMIT 20"
            )

    if _asks_space:
        deterministic_queries.append(
            "MATCH (st:Storey)-[:hasSpace]->(s:Space) "
            "RETURN st.label AS storey, s.label AS spaceLabel, s.longName AS longName, "
            "s.netFloorArea AS netFloorArea, s.grossFloorArea AS grossFloorArea, "
            "s.uri AS spaceUri "
            "ORDER BY coalesce(s.netFloorArea, 0) DESC, coalesce(s.grossFloorArea, 0) DESC "
            "LIMIT 15"
        )
        deterministic_queries.append(
            "MATCH (st:Storey)-[:hasSpace]->(s:Space) "
            "RETURN st.label AS storey, count(s) AS spaceCount, "
            "round(sum(coalesce(s.netFloorArea, 0)) * 100) / 100 AS totalNetFloorArea "
            "ORDER BY totalNetFloorArea DESC"
        )

    if _asks_stair:
        deterministic_queries.append(
            "MATCH (s:Stair) "
            "WITH coalesce(head(s.label), s.name, s.uri) AS stairInstance "
            "WITH stairInstance, split(stairInstance, '-') AS parts "
            "WITH stairInstance, CASE "
            "  WHEN size(parts) > 1 AND parts[-1] =~ '^[0-9]+$' "
            "  THEN substring(stairInstance, 0, size(stairInstance) - size(parts[-1]) - 1) "
            "  ELSE stairInstance "
            "END AS stairType "
            "RETURN stairType, count(*) AS stairCount, collect(stairInstance) AS stairInstances "
            "ORDER BY stairCount DESC, stairType"
        )
        deterministic_queries.append(
            "MATCH (s:Stair) RETURN count(s) AS totalStairs"
        )
        deterministic_queries.append(
            "MATCH (st:Storey)-[:containsElement]->(s:Stair) "
            "RETURN st.label AS storey, head(s.label) AS stairLabel, s.uri AS stairUri "
            "ORDER BY storey, stairLabel"
        )

    # Stairs on mentioned floors (for navigation between floors).
    # Trigger whenever the question implies cross-floor travel: explicit navigation
    # keywords OR "reach" OR multiple floors mentioned (e.g. "starts on KG … reach EG").
    _is_cross_floor_nav = len(_mentioned_storeys) >= 2 or any(
        kw in q_lower for kw in ["navigate", "navigation", "floor", "storey", "move", "reach"]
    )
    if _is_cross_floor_nav:
        for sl in _mentioned_storeys:
            deterministic_queries.append(
                f"MATCH (st:Storey {{label: ['{sl}']}})-[:containsElement]->(s:Stair) "
                f"RETURN st.label AS storey, head(s.label) AS stairLabel, s.uri AS stairUri"
            )
        # Stair-to-stair connectivity — critical for multi-floor navigation paths.
        # Stairs are linked sequentially (KG↔EG↔1-OG↔2-OG) via containsInBoundingBox;
        # without this the LLM cannot determine the correct route between floors.
        deterministic_queries.append(
            "MATCH (s1:Stair)-[r:containsInBoundingBox]->(s2:Stair) "
            "RETURN head(s1.label) AS from_stair, type(r) AS rel, head(s2.label) AS to_stair"
        )

    # Robot sensors and capabilities
    if any(kw in q_lower for kw in ["robot", "inspect", "navigate", "sensor"]):
        deterministic_queries.append(
            "MATCH (r:OBRNITRobot)-[:HAS]->(s) "
            "RETURN r.uri AS robot, labels(s) AS sensorLabels, s.uri AS sensorUri"
        )

    # OBRNIT ontology: targeted queries (Class-level) — split to avoid row overflow
    if any(kw in q_lower for kw in ["navigate", "navigation", "robot", "move"]):
        deterministic_queries.append(
            "MATCH (c:Class)-[rel]->(t:Class) "
            "WHERE c.uri CONTAINS 'OBRNITRobot' "
            "RETURN c.uri AS src, type(rel) AS relType, t.uri AS tgt"
        )
        deterministic_queries.append(
            "MATCH (c:Class)-[rel]->(t:Class) "
            "WHERE c.uri CONTAINS 'OBRNITUGV' "
            "RETURN c.uri AS src, type(rel) AS relType, t.uri AS tgt"
        )
        deterministic_queries.append(
            "MATCH (c:Class)-[rel]->(t:Class) "
            "WHERE c.uri CONTAINS 'buildingelement#Stair' "
            "AND type(rel) IN ['IS', 'AFFECTS', 'CAN_USE'] "
            "RETURN c.uri AS src, type(rel) AS relType, t.uri AS tgt"
        )
        deterministic_queries.append(
            "MATCH (c:Class)-[rel]->(t:Class) "
            "WHERE c.uri CONTAINS 'OBRNITNavigation' "
            "AND type(rel) IN ['USES', 'HAS', 'PERFORMS'] "
            "RETURN c.uri AS src, type(rel) AS relType, t.uri AS tgt"
        )

    if any(kw in q_lower for kw in ["inspect", "defect", "sensor"]):
        deterministic_queries.append(
            "MATCH (c:Class)-[rel]->(t:Class) "
            "WHERE (c.uri CONTAINS 'OBRNITLiDAR' OR c.uri CONTAINS 'OBRNITRGBCamera' "
            "OR c.uri CONTAINS 'OBRNITInspection') "
            "AND type(rel) IN ['USED_FOR', 'PERFORMS', 'USES', 'HAS'] "
            "RETURN c.uri AS src, type(rel) AS relType, t.uri AS tgt"
        )

    # Deduplicate deterministic queries
    deterministic_queries = list(dict.fromkeys(deterministic_queries))

    # Combine: deterministic first (always correct), then LLM-generated
    all_exploration = deterministic_queries + exploration_queries

    # ── Phase 2: Execute exploration queries (parallel) ────────────────────
    all_subgraphs: list[dict] = [initial_subgraph]

    if all_exploration:
        _status(f"Executing {len(all_exploration)} exploration queries in parallel…")
        completed_subgraphs: dict[int, dict] = {}
        with ThreadPoolExecutor(max_workers=min(len(all_exploration), 8)) as pool:
            future_to_info = {
                pool.submit(run_cypher_fn, cypher): (i, cypher)
                for i, cypher in enumerate(all_exploration, 1)
            }
            for future in as_completed(future_to_info):
                i, cypher = future_to_info[future]
                try:
                    result = future.result()
                    if result and (result.get("nodes") or result.get("edges") or result.get("rows")):
                        completed_subgraphs[i] = result
                    _status(f"Explored ({i}/{len(all_exploration)}): {cypher[:80]}…")
                except Exception:
                    # Skip failed exploration queries — don't abort the whole process
                    continue

        for idx in range(1, len(all_exploration) + 1):
            result = completed_subgraphs.get(idx)
            if result is not None:
                all_subgraphs.append(result)

    # ── Merge all subgraph data ────────────────────────────────────────────
    merged_nodes: dict[str, dict] = {}
    merged_edges: dict[str, dict] = {}
    merged_rows: list[dict] = []

    for sg in all_subgraphs:
        for n in sg.get("nodes", []):
            nid = n.get("id", id(n))
            merged_nodes[nid] = n
        for e in sg.get("edges", []):
            eid = e.get("id", id(e))
            merged_edges[eid] = e
        merged_rows.extend(sg.get("rows", []))

    merged = {
        "nodes": list(merged_nodes.values()),
        "edges": list(merged_edges.values()),
        "rows": merged_rows[:40],  # cap rows to avoid excessive context
    }

    missing_targets, found_targets, missing_response = _build_missing_target_response(
        question,
        question_targets,
        merged_rows,
    )
    if missing_response is not None:
        missing_response["exploration_queries"] = all_exploration
        missing_response["enriched_subgraph"] = merged
        missing_response["found_targets"] = found_targets
        return missing_response

    # ── Phase 3: Grounded Reasoning ───────────────────────────────────────
    context = _format_subgraph_context(merged)

    reasoning_system = (
        _BIM_ROBOT_CONTEXT
        + "HOW TO INTERPRET THE DATA:\n"
        "- BIM instance data: Storey→containsElement→Wall/Stair etc. These are physical elements.\n"
        "- Stair-to-stair connectivity: rows with from_stair/to_stair columns show which stairs "
        "are directly connected via containsInBoundingBox. Stairs connect SEQUENTIALLY between "
        "adjacent floors using the actual stair labels returned in this KG (for example, "
        "EG-Treppe-* on EG and OG-1-Treppe-* on 1.OG). To navigate between "
        "non-adjacent floors, the robot MUST pass through EVERY intermediate floor's stair. "
        "Do NOT skip floors unless a direct stair link exists in the data.\n"
        "- OBRNIT Class-level edges: rows with URIs like 'OBRNITRobot', 'OBRNITUGV', 'Stair' "
        "define ontology capabilities. 'OBRNITUGV CAN_USE Stair' means ground robots CAN navigate "
        "using stairs. 'Stair IS OBRNITLink' means stairs serve as navigation links between floors. "
        "'OBRNITRobot PERFORMS OBRNITNavigationTask' means robots can perform navigation.\n"
        "- If a requested BIM element does not appear anywhere in the retrieved graph context, state clearly that it was not found in the current KG and do not invent a route or inspection plan for it.\n"
        "- If you see CAN_USE, PERFORMS, IS, AFFECTS, USES relationships in the rows, "
        "USE them to compose your answer about what the robot can or cannot do.\n\n"
        "The graph context below was retrieved through iterative exploration. "
        "Base your answer on the retrieved data. "
        "Compose a complete answer by connecting BIM instances with OBRNIT ontology relationships. "
        "If specific path steps can be inferred from the data, list them.\n\n"
        "Return ONLY valid JSON with exactly these keys:\n"
        '  "answer": a concise string answer grounded in the graph data,\n'
        '  "reasoning_steps": a list of strings, each one reasoning step '
        "referencing actual graph entities,\n"
        '  "key_entities": a list of entity names/URIs from the graph data,\n'
        '  "confidence": one of "high", "medium", or "low"'
    )

    user_msg = (
        f"Question: {question}\n\n"
        f"Retrieved Knowledge Graph Context "
        f"({len(merged['nodes'])} nodes, {len(merged['edges'])} relationships, "
        f"{len(merged['rows'])} rows):\n{context}\n\n"
        "Reason step by step using ONLY the graph data above, "
        "then return your answer as JSON."
    )

    _status("Reasoning over accumulated graph context…")
    try:
        raw = _llama_chat(
            [
                {"role": "system", "content": reasoning_system},
                {"role": "user", "content": user_msg},
            ],
            temperature=0.6,
            max_tokens=4096,
        )
    except Exception as exc:
        raise ReasoningError(
            f"Agent 2 reasoning failed: {type(exc).__name__}: {exc}"
        ) from exc

    try:
        result = _extract_json(raw)
    except Exception as exc:
        raise ReasoningError(
            f"Agent 2 returned malformed response: {type(exc).__name__}: {exc}"
        ) from exc

    if not isinstance(result, dict):
        raise ReasoningError("Agent 2 JSON response is not an object.")

    result["exploration_queries"] = all_exploration
    result["enriched_subgraph"] = merged
    return result


def refine_cypher_query(
    question: str,
    failed_cypher: str,
    schema: dict,
) -> str:
    """Use DeepSeek-R1 (GPU via llama.cpp) to repair a Cypher query that returned no results.

    Returns a corrected Cypher query string.
    """
    if not question or not question.strip():
        raise ReasoningError("Question is required for Cypher refinement.")
    if not failed_cypher or not failed_cypher.strip():
        raise ReasoningError("Failed Cypher is required for refinement.")

    schema_summary = {
        "node_labels": schema.get("node_labels", []),
        "relationship_types": schema.get("relationship_types", []),
    }

    user_msg = (
        f"Original question: {question}\n\n"
        f"Failed Cypher query (returned 0 results):\n{failed_cypher}\n\n"
        f"Available schema:\n{json.dumps(schema_summary, indent=2)}\n\n"
        "Reason about what is wrong with the failed query, then return a corrected Cypher query as JSON."
    )

    messages = [
        {"role": "system", "content": _REFINE_SYSTEM_PROMPT},
        {"role": "user", "content": user_msg},
    ]

    try:
        raw = _cypher_vllm_chat(messages, temperature=0.3, max_tokens=2048)
    except Exception as exc:
        raise ReasoningError(
            f"Cypher refinement failed: {type(exc).__name__}: {exc}"
        ) from exc

    try:
        result = _extract_json(raw)
    except Exception as exc:
        raise ReasoningError(
            f"Cypher refinement returned malformed response: {type(exc).__name__}: {exc}"
        ) from exc

    if not isinstance(result, dict) or "cypher" not in result:
        raise ReasoningError(
            "Cypher refinement response missing 'cypher' key. "
            f"Got: {list(result.keys()) if isinstance(result, dict) else type(result)}"
        )

    refined = result["cypher"]
    if not isinstance(refined, str) or not refined.strip():
        raise ReasoningError("Refined Cypher is empty.")

    return refined.strip()
