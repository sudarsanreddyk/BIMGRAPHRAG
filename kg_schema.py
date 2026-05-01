from __future__ import annotations

# Minimal, editable schema for the LLM extraction step.
# Update these lists to match your Neo4j labels and relationship types.

import json
from pathlib import Path

DEFAULT_SCHEMA: dict = {
    "node_labels": [
        "Wall",
        "Robot",
        "Inspection",
        "Space",
        "Storey",
        "Building",
        "Element",
    ],
    "relationship_types": [
        "INSPECTS",
        "LOCATED_IN",
        "PART_OF",
        "HAS_ELEMENT",
        "RELATED_TO",
    ],
}


def load_schema(path: str | Path = "kg_schema.json") -> dict:
    """Load extracted schema JSON if present, else return DEFAULT_SCHEMA."""

    p = Path(path)
    if not p.exists():
        return DEFAULT_SCHEMA

    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return DEFAULT_SCHEMA

    if not isinstance(data, dict):
        return DEFAULT_SCHEMA

    if not isinstance(data.get("node_labels"), list) or not isinstance(
        data.get("relationship_types"), list
    ):
        return DEFAULT_SCHEMA

    return data
