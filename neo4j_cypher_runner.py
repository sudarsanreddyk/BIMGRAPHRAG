"""Run an arbitrary Cypher query against Neo4j and collect the resulting subgraph.

Returns a dict with:
  - "cypher":  the query that was executed
  - "nodes":   list of unique node dicts {id, labels, properties}
  - "edges":   list of unique relationship dicts {id, type, start, end, properties}
  - "rows":    raw list of serialisable row dicts (non-graph values)
"""
from __future__ import annotations

from dataclasses import dataclass
import os
from typing import Any

from neo4j import GraphDatabase
from neo4j.graph import Node, Relationship


@dataclass(frozen=True)
class CypherRunnerError(Exception):
    message: str

    def __str__(self) -> str:  # pragma: no cover
        return self.message


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _node_to_dict(node: Node) -> dict[str, Any]:
    return {
        "id": node.element_id,
        "labels": list(node.labels),
        "properties": dict(node.items()),
    }


def _rel_to_dict(rel: Relationship) -> dict[str, Any]:
    return {
        "id": rel.element_id,
        "type": rel.type,
        "start": rel.start_node.element_id if rel.start_node else None,
        "end": rel.end_node.element_id if rel.end_node else None,
        "properties": dict(rel.items()),
    }


def _serialise_value(v: Any) -> Any:
    """Convert neo4j-specific types to plain Python for JSON serialisation."""
    if isinstance(v, Node):
        return _node_to_dict(v)
    if isinstance(v, Relationship):
        return _rel_to_dict(v)
    if hasattr(v, "__iter__") and not isinstance(v, (str, bytes, dict)):
        return [_serialise_value(i) for i in v]
    return v


def _connect(uri: str, username: str, password: str):
    try:
        return GraphDatabase.driver(uri, auth=(username, password))
    except Exception as exc:  # noqa: BLE001
        raise CypherRunnerError(
            f"Failed to connect to Neo4j at {uri}: {type(exc).__name__}: {exc}"
        ) from exc


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def run_cypher_subgraph(
    cypher: str,
    *,
    uri: str | None = None,
    username: str | None = None,
    password: str | None = None,
    database: str | None = None,
    max_rows: int = 500,
) -> dict[str, Any]:
    """Execute *cypher* and return a subgraph dict.

    Connection defaults read from env vars:
        NEO4J_URI        (default: bolt://localhost:7687)
        NEO4J_USERNAME   (default: neo4j)
        NEO4J_PASSWORD
        NEO4J_DATABASE   (optional)
    """
    uri = uri or os.getenv("NEO4J_URI", "bolt://localhost:7687")
    username = username or os.getenv("NEO4J_USERNAME", "neo4j")
    password = password or os.getenv("NEO4J_PASSWORD", "")
    database = database or os.getenv("NEO4J_DATABASE") or None

    if not cypher or not cypher.strip():
        raise CypherRunnerError("Empty Cypher query.")

    driver = _connect(uri, username, password)
    try:
        session_kwargs: dict[str, Any] = {}
        if database:
            session_kwargs["database"] = database

        with driver.session(**session_kwargs) as session:
            try:
                result = session.run(cypher)
                records = result.fetch(max_rows)
            except Exception as exc:  # noqa: BLE001
                raise CypherRunnerError(
                    f"Cypher execution failed: {type(exc).__name__}: {exc}"
                ) from exc

    finally:
        try:
            driver.close()
        except Exception:
            pass

    # Collect unique nodes/edges and raw row data
    nodes: dict[str, dict] = {}
    edges: dict[str, dict] = {}
    rows: list[dict] = []

    for record in records:
        row: dict[str, Any] = {}
        for key in record.keys():
            value = record[key]
            if isinstance(value, Node):
                nd = _node_to_dict(value)
                nodes[nd["id"]] = nd
                row[key] = nd
            elif isinstance(value, Relationship):
                rd = _rel_to_dict(value)
                edges[rd["id"]] = rd
                # Also capture both endpoint nodes if embedded
                if value.start_node:
                    nd = _node_to_dict(value.start_node)
                    nodes[nd["id"]] = nd
                if value.end_node:
                    nd = _node_to_dict(value.end_node)
                    nodes[nd["id"]] = nd
                row[key] = rd
            else:
                row[key] = _serialise_value(value)
        rows.append(row)

    # ── Post-process: synthesise nodes from property-returning queries ──
    # When the LLM generates RETURN w.name, w.uri (scalar properties) instead
    # of RETURN w (full Node), the isinstance(value, Node) check above misses
    # them.  We scan rows for common naming patterns and promote them to nodes.
    _LABEL_HINTS = {
        "wall": "Wall", "wand": "Wall",
        "door": "Door", "tür": "Door", "tur": "Door",
        "window": "Window", "fenster": "Window",
        "stair": "Stair", "treppe": "Stair",
        "storey": "Storey", "floor": "Storey",
        "space": "Space", "room": "Space",
        "column": "Column", "slab": "Slab",
        "robot": "OBRNITRobot", "sensor": "Element",
        "element": "Element",
    }

    for row in rows:
        # Strategy: find pairs like (wallUri + wall) or (doorUri + door) in keys
        uri_keys = [k for k in row if k.lower().endswith("uri") and isinstance(row[k], str)]
        for uri_key in uri_keys:
            uri_val = row[uri_key]
            if not uri_val:
                continue
            # Already captured as a full node?
            if uri_val in nodes:
                continue
            # Derive a label hint from the key name (e.g. "wallUri" → "wall")
            prefix = uri_key[:-3] if uri_key.lower().endswith("uri") else uri_key  # strip "Uri"
            prefix_lower = prefix.lower()
            label = _LABEL_HINTS.get(prefix_lower, "Element")

            # Collect associated properties from the same row
            props: dict[str, Any] = {"uri": uri_val}
            # Look for a name key matching the prefix (e.g. "wall" if uri_key is "wallUri")
            if prefix in row and isinstance(row[prefix], str):
                props["name"] = row[prefix]
            # Also look for common aliases like "{prefix}Name"
            for k, v in row.items():
                if k == uri_key:
                    continue
                k_lower = k.lower()
                if prefix_lower in k_lower and isinstance(v, (str, int, float, bool)):
                    props[k.replace(prefix, "").lstrip("_").lower() or k] = v

            # Check for storey label (list property)
            storey_key = next((k for k in row if k.lower() == "storey"), None)
            if storey_key and label == "Storey":
                sv = row[storey_key]
                props["label"] = sv if isinstance(sv, list) else [sv]

            synth_node = {
                "id": f"synth:{uri_val}",
                "labels": [label],
                "properties": props,
            }
            nodes[synth_node["id"]] = synth_node

    return {
        "cypher": cypher,
        "nodes": list(nodes.values()),
        "edges": list(edges.values()),
        "rows": rows,
    }

