from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from neo4j import GraphDatabase
from neo4j_schema_extraction import Neo4jSchemaError, extract_neo4j_schema


def _get_node_count(uri: str, username: str, password: str, database: str | None) -> int:
    """Quick node count query to detect graph changes."""
    driver = GraphDatabase.driver(uri, auth=(username, password))
    try:
        kwargs = {"database": database} if database else {}
        with driver.session(**kwargs) as session:
            result = session.run("MATCH (n) RETURN count(n) AS cnt")
            return result.single()["cnt"]
    finally:
        driver.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract schema from Neo4j KG to JSON")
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
        "--out",
        default="kg_schema.json",
        help="Output JSON path (default: kg_schema.json)",
    )
    parser.add_argument(
        "--no-properties",
        action="store_true",
        help="Skip extracting properties (faster)",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Force re-extraction even if cached schema is up-to-date",
    )

    args = parser.parse_args()

    if not args.password:
        raise SystemExit(
            "NEO4J_PASSWORD is empty. Provide --password or set env var NEO4J_PASSWORD."
        )

    out_path = Path(args.out)

    # ── Cache check: compare node count in Neo4j vs cached schema ──────
    if not args.force and out_path.exists():
        try:
            live_count = _get_node_count(args.uri, args.username, args.password, args.database)
            cached = json.loads(out_path.read_text(encoding="utf-8"))
            cached_count = cached.get("_node_count")
            if cached_count is not None and cached_count == live_count:
                print(
                    f"Schema cache is up-to-date ({live_count} nodes). "
                    f"Skipping extraction. Use --force to re-extract."
                )
                return 0
        except Exception:
            pass  # Any error → fall through to full extraction

    try:
        schema = extract_neo4j_schema(
            uri=args.uri,
            username=args.username,
            password=args.password,
            database=args.database,
            include_properties=not args.no_properties,
        )
    except Neo4jSchemaError as exc:
        raise SystemExit(str(exc)) from exc

    # Store node count for future cache checks
    try:
        schema["_node_count"] = _get_node_count(
            args.uri, args.username, args.password, args.database
        )
    except Exception:
        pass  # Non-critical; schema is still valid without cache metadata

    out_path.write_text(json.dumps(schema, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Wrote schema to: {out_path.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

