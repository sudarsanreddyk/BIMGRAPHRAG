from __future__ import annotations

from dataclasses import dataclass
import json
import os
import re
import urllib.error
import urllib.request

# ---------------------------------------------------------------------------
# vLLM endpoint for Cypher generation (Merged Llama-3.1-8B BIM Cypher AWQ)
# ---------------------------------------------------------------------------
_CYPHER_VLLM_BASE_URL = os.getenv("BIMGRAPHRAG_CYPHER_VLLM_BASE_URL", "http://localhost:8001")
_CYPHER_VLLM_MODEL = os.getenv("BIMGRAPHRAG_CYPHER_VLLM_MODEL", "bim_cypher")


@dataclass(frozen=True)
class LLMExtractionError(Exception):
    message: str

    def __str__(self) -> str:  # pragma: no cover
        return self.message






# ---------------------------------------------------------------------------
# Transformers (finetuned LoRA) backend for Cypher generation
# ---------------------------------------------------------------------------

_SYSTEM_PROMPT = "You are a Cypher generation assistant."
_INSTRUCTION = (
    "Generate a Cypher query based on the given graph schema and natural language question. "
    "If the question names a specific BIM identifier, first prove whether it exists in the current KG by matching case-insensitive exact values against head(label), name, or uri. "
    "Do not assume identifiers from a previous dataset exist."
)


_STOREY_GLOSSARY = """\
Storey label values (label is a LIST property — match with WHERE st.label = ['<value>']):
    ['KG']               = basement / cellar
    ['EG']               = ground floor / floor 0
    ['1.OG']             = 1st floor / floor 1
    ['2.OG']             = 2nd floor / floor 2
    ['Dach']             = attic / top floor / roof level
Important: in this KG, many targetable BIM elements are identified by label or uri, not name.
Walls/doors/windows often have null name values, so prefer head(n.label) or n.uri in filters and returns.
Current identifier patterns often look like wall 1OG-A-4-3, window 1OG-Fenster-1-2, door 2OG-Balkon-2-1, and stair OG-1-Treppe-03.
If a question names a specific BIM element, first verify that identifier exists in this KG instead of assuming an element name from older training data.
Examples:
    MATCH (st:Storey)-[:containsElement]->(w:Wall) WHERE st.label = ['1.OG'] RETURN st.label, head(w.label), w.uri
    MATCH (st:Storey)-[:containsElement]->(s:Stair) WHERE st.label = ['EG'] RETURN st.label, head(s.label), s.uri"""


# Abstract / catch-all types whose huge property lists bloat the prompt
# without helping Cypher generation (users query concrete types like Wall).
_SKIP_NODE_PROPS = {"Element", "Resource", "_GraphConfig"}


def _schema_dict_to_text(schema: dict) -> str:
    """Build a compact schema representation from *schema* dict for inference.

    Uses ``kg_schema.json`` (partial) — keeps the prompt small.
    The full 109K schema in ``kg_schema_full.txt`` is for **training only**.
    """
    sections: list[str] = []

    # -- Node properties -------------------------------------------------
    node_props: dict[str, list[str]] = schema.get("node_properties") or {}
    if node_props:
        lines = ["Node properties:"]
        for label, props in node_props.items():
            if label in _SKIP_NODE_PROPS:
                continue
            lines.append(f"{label} {{{', '.join(props)}}}")
        sections.append("\n".join(lines))

    # -- Relationship properties -----------------------------------------
    rel_props: dict[str, list[str]] = schema.get("relationship_properties") or {}
    if rel_props:
        lines = ["Relationship properties:"]
        for rtype, props in rel_props.items():
            lines.append(f"{rtype} {{{', '.join(props)}}}")
        sections.append("\n".join(lines))

    # -- Relationship patterns -------------------------------------------
    patterns: list[str] = schema.get("relationship_patterns") or []
    if patterns:
        sections.append("The relationships:\n" + "\n".join(patterns))

    # -- Storey glossary (always included) --------------------------------
    sections.append(_STOREY_GLOSSARY)

    return "\n\n".join(sections).strip()


def _vllm_cypher_chat(
    messages: list[dict],
    *,
    max_tokens: int = 256,
    temperature: float = 0.1,
) -> str:
    """Call the vLLM Cypher server (merged Llama-3.1-8B BIM Cypher AWQ) via OpenAI API."""
    url = f"{_CYPHER_VLLM_BASE_URL.rstrip('/')}/v1/chat/completions"
    payload = {
        "model": _CYPHER_VLLM_MODEL,
        "messages": messages,
        "max_tokens": max_tokens,
        "temperature": temperature,
    }
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url, data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            body = json.loads(resp.read().decode("utf-8", errors="replace"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace") if exc.fp else ""
        raise LLMExtractionError(
            f"vLLM Cypher server returned HTTP {exc.code}: {detail[:500]}"
        ) from exc
    except urllib.error.URLError as exc:
        raise LLMExtractionError(
            f"Cannot reach vLLM Cypher server at {_CYPHER_VLLM_BASE_URL}. "
            "Is the vllm-cypher service running?"
        ) from exc
    except Exception as exc:
        raise LLMExtractionError("vLLM Cypher request failed.") from exc

    return body["choices"][0]["message"]["content"].strip()


def generate_cypher_query(
    question: str,
    *,
    schema: dict,
    max_new_tokens: int | None = None,
) -> str:
    """Generate a Cypher query from *question* via vLLM (Llama-3.1-8B + LoRA).

    Configure via env vars:
    - BIMGRAPHRAG_CYPHER_VLLM_BASE_URL (default: http://localhost:8001)
    - BIMGRAPHRAG_CYPHER_VLLM_MODEL    (default: bim_cypher)
    - BIMGRAPHRAG_MAX_NEW_TOKENS       (default: 256)
    """
    if not question or not question.strip():
        return ""

    max_new_tokens = max_new_tokens or int(
        os.getenv("BIMGRAPHRAG_MAX_NEW_TOKENS") or "256"
    )

    schema_text = _schema_dict_to_text(schema)
    user_parts = [_INSTRUCTION]
    if schema_text:
        user_parts.append("Schema:\n" + schema_text)
    user_parts.append("Question:\n" + question)
    user_content = "\n\n".join(user_parts)

    messages = [
        {"role": "system", "content": _SYSTEM_PROMPT},
        {"role": "user", "content": user_content},
    ]

    return _vllm_cypher_chat(messages, max_tokens=max_new_tokens)
