from __future__ import annotations

import argparse
import os
from dataclasses import dataclass
from typing import Any

from neo4j import GraphDatabase

from vectorization import VectorizationError, embed_texts


def _sanitize_label(label: str) -> str:
    # Used for string interpolation into Cypher patterns.
    # Only allow simple labels.
    if not label:
        return ""
    cleaned = label.strip()
    if cleaned in {"*", "all", "ALL"}:
        return "*"
    if not cleaned.replace("_", "").isalnum():
        return ""
    return cleaned


def _sanitize_prop(prop: str) -> str:
    # Used for string interpolation into `n.<prop>` expressions.
    if not prop:
        return ""
    cleaned = prop.strip()
    if not cleaned.replace("_", "").isalnum():
        return ""
    return cleaned


def _stringify_value(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, (int, float, bool)):
        return str(value)
    if isinstance(value, (list, tuple)):
        parts: list[str] = []
        for item in value:
            s = _stringify_value(item)
            if s:
                parts.append(s)
        return " ".join(parts).strip()
    return str(value).strip()


def _coalesce_text(row: dict[str, Any]) -> str:
    return _stringify_value(row.get("text")).strip()


def embed_missing_nodes(
    *,
    uri: str,
    username: str,
    password: str,
    database: str | None,
    label: str,
    embedding_property: str,
    text_properties: list[str],
    model: str,
    batch_size: int = 64,
    limit: int = 0,
    add_label: str | None = None,
) -> int:
    """Embed nodes missing `embedding_property` and store vectors on the node.

    Returns number of nodes updated.
    """

    if not password:
        raise Neo4jVectorizationCliError(
            "NEO4J_PASSWORD is empty. Provide --password or set env var NEO4J_PASSWORD."
        )

    label_clean = _sanitize_label(str(label))
    if not label_clean:
        raise Neo4jVectorizationCliError(
            "Invalid label. Use an alphanumeric/underscore label name, or '*' to match all nodes."
        )

    add_label_clean = _sanitize_label(str(add_label or "")).strip()
    if add_label_clean == "*":
        raise Neo4jVectorizationCliError("--add-label cannot be '*'.")

    props_clean = [p for p in (_sanitize_prop(x) for x in (text_properties or [])) if p]
    if not props_clean:
        raise Neo4jVectorizationCliError("No text properties provided.")

    if batch_size <= 0:
        raise Neo4jVectorizationCliError("Batch size must be > 0.")

    # Build a COALESCE expression in Cypher.
    # IMPORTANT: Do not use toString() here.
    # Some n10s/RDF imports store values as arrays (e.g., ["Objekt-002"]).
    # Neo4j toString() does not accept LIST values.
    coalesce_expr = ", ".join([f"n.{p}" for p in props_clean])

    match_clause = "MATCH (n)" if label_clean == "*" else f"MATCH (n:{label_clean})"
    add_label_set = f"SET node:{add_label_clean}" if add_label_clean else ""

    driver = GraphDatabase.driver(uri, auth=(username, password))
    session_kwargs = {"database": database} if database else {}

    embedded = 0
    try:
        with driver.session(**session_kwargs) as session:
            max_total = int(limit)
            unlimited = max_total <= 0

            while True:
                if not unlimited and embedded >= max_total:
                    break

                remaining = int(batch_size) if unlimited else (max_total - embedded)
                batch_limit = min(int(batch_size), int(remaining))

                rows = session.run(
                    f"""
                                        {match_clause}
                                        WHERE n.{embedding_property} IS NULL
                                            AND NOT n:_GraphConfig
                                            AND NOT n:_NsPrefDef
                                            AND coalesce({coalesce_expr}) IS NOT NULL
                    RETURN elementId(n) AS eid, coalesce({coalesce_expr}) AS text
                    LIMIT $limit
                    """,
                    limit=batch_limit,
                )

                candidates = [r.data() for r in rows]
                if not candidates:
                    break

                texts: list[str] = []
                eids: list[str] = []
                for row in candidates:
                    node_eid = row.get("eid")
                    text = _coalesce_text(row)
                    if not node_eid or not text:
                        continue
                    eids.append(str(node_eid))
                    texts.append(text)

                if not eids:
                    break

                try:
                    vectors = embed_texts(texts, model_name=model)
                except VectorizationError as exc:
                    raise Neo4jVectorizationCliError(str(exc)) from exc

                updates = []
                for eid, vec in zip(eids, vectors, strict=False):
                    if not vec:
                        continue
                    updates.append({"eid": eid, "vec": vec})

                if not updates:
                    break

                # db.create.setNodeVectorProperty is a void procedure (no YIELD).
                # Reference `n` directly for the optional add-label clause.
                add_label_cypher = f"SET n:{add_label_clean}" if add_label_clean else ""
                session.run(
                    f"""
                    UNWIND $rows AS row
                    MATCH (n) WHERE elementId(n) = row.eid
                    CALL db.create.setNodeVectorProperty(n, $prop, row.vec)
                    {add_label_cypher}
                    """.strip(),
                    rows=updates,
                    prop=embedding_property,
                ).consume()

                embedded += len(updates)
                print(f"Embedded {embedded} nodes so far...")

        return embedded
    finally:
        driver.close()


@dataclass(frozen=True)
class Neo4jVectorizationCliError(Exception):
    message: str

    def __str__(self) -> str:  # pragma: no cover
        return self.message


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Embed Neo4j nodes into an embedding property for vector search"
    )
    parser.add_argument(
        "--uri",
        default=os.getenv("NEO4J_URI", "bolt://localhost:7687"),
        help="Neo4j bolt URI (env: NEO4J_URI)",
    )
    parser.add_argument(
        "--username",
        default=os.getenv("NEO4J_USERNAME", "neo4j"),
        help="Neo4j username (env: NEO4J_USERNAME)",
    )
    parser.add_argument(
        "--password",
        default=os.getenv("NEO4J_PASSWORD", ""),
        help="Neo4j password (env: NEO4J_PASSWORD)",
    )
    parser.add_argument(
        "--database",
        default=os.getenv("NEO4J_DATABASE") or None,
        help="Neo4j database name (optional; env: NEO4J_DATABASE)",
    )
    parser.add_argument(
        "--label",
        default=os.getenv("BIMGRAPHRAG_VEC_LABEL", "Resource"),
        help="Label of nodes to embed (default: Resource). Use '*' to match all nodes.",
    )
    parser.add_argument(
        "--add-label",
        default=os.getenv("BIMGRAPHRAG_EMBED_ADD_LABEL", ""),
        help=(
            "Optional additional label to SET on nodes that get embedded. "
            "Useful when embedding '*' (all nodes) so you can create a vector index on a single label. "
            "(env: BIMGRAPHRAG_EMBED_ADD_LABEL)"
        ),
    )
    parser.add_argument(
        "--embedding-prop",
        default=os.getenv("BIMGRAPHRAG_VEC_PROP", "embedding"),
        help="Property name to store embeddings (default: embedding)",
    )
    parser.add_argument(
        "--text-props",
        default=os.getenv(
            "BIMGRAPHRAG_EMBED_TEXT_PROPS",
            "name,label,rdfs__label,uri,value",
        ),
        help="Comma-separated properties to build embedding text from",
    )
    parser.add_argument(
        "--model",
        default=os.getenv("BIMGRAPHRAG_EMBED_MODEL", "all-MiniLM-L6-v2"),
        help="SentenceTransformers model name",
    )
    parser.add_argument(
        "--batch",
        type=int,
        default=64,
        help="Batch size (default 64)",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=0,
        help="Max nodes to embed in this run (0 = no limit; default 0)",
    )

    args = parser.parse_args()

    if not args.password:
        raise SystemExit(
            "NEO4J_PASSWORD is empty. Provide --password or set env var NEO4J_PASSWORD."
        )

    text_props = [p.strip() for p in str(args.text_props).split(",") if p.strip()]
    if not text_props:
        raise SystemExit("No text properties provided.")

    try:
        embedded = embed_missing_nodes(
            uri=args.uri,
            username=args.username,
            password=args.password,
            database=args.database,
            label=args.label,
            embedding_property=args.embedding_prop,
            text_properties=text_props,
            model=args.model,
            batch_size=int(args.batch),
            limit=int(args.limit),
            add_label=(str(args.add_label).strip() or None),
        )
    except Neo4jVectorizationCliError as exc:
        raise SystemExit(str(exc)) from exc

    print(f"Done. Embedded {embedded} nodes into :{args.label}.{args.embedding_prop}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
