"""Import a Turtle (.ttl) file into Neo4j via neosemantics (n10s) and analyze.

Usage:
  python import_lbd_full.py <path-to-ttl> [--no-delete] [--keep-orphans]

Defaults:
  - Deletes existing DB content before import.
  - Deletes orphan schema nodes after import (DatatypeProperty/ObjectProperty/Geometry).
"""

from __future__ import annotations

import argparse
import os
import time

from neo4j import GraphDatabase

from embed_kg_nodes import embed_missing_nodes
from neo4j_vector_search import ensure_vector_index
from vectorization import VectorizationError, embed_query


# Neo4j connection (using bimgraphrag-neo4j container on port 7687)
URI = "bolt://localhost:7687"
USERNAME = "neo4j"
PASSWORD = "password123"  # bimgraphrag-neo4j container password


def clear_database(tx) -> None:
    tx.run("MATCH (n) DETACH DELETE n")


def ensure_n10s_constraint(tx) -> None:
    """Create the n10s URI uniqueness constraint (schema operation)."""
    tx.run(
        "CREATE CONSTRAINT n10s_unique_uri IF NOT EXISTS FOR (r:Resource) REQUIRE r.uri IS UNIQUE"
    )


def ensure_n10s_graphconfig(tx) -> None:
    """Initialize Neosemantics graph config if not already initialized."""
    try:
        existing = tx.run("CALL n10s.graphconfig.show()")
        if existing.peek() is not None:
            return
    except Exception:
        # If show() fails (not initialized yet), fall through to init().
        pass

    tx.run(
        """
        CALL n10s.graphconfig.init({
            handleVocabUris: 'MAP',
            handleMultival: 'ARRAY',
            multivalPropList: ['http://www.w3.org/2000/01/rdf-schema#label'],
            keepLangTag: true,
            handleRDFTypes: 'LABELS'
        })
        """
    )


def import_rdf_inline(tx, rdf_content: str):
    result = tx.run(
        """
        CALL n10s.rdf.import.inline(
            $rdf_data,
            'Turtle'
        )
        """,
        rdf_data=rdf_content,
    )
    return result.single()


def delete_orphan_schema_nodes(tx):
    """Delete disconnected schema nodes that are usually noise for analysis."""
    by_label = []
    for record in tx.run(
        """
        MATCH (n)
        WHERE NOT (n)--()
          AND NOT n:_GraphConfig
          AND NOT n:_NsPrefDef
          AND (n:DatatypeProperty OR n:ObjectProperty OR n:Geometry)
        RETURN labels(n) AS labels, count(*) AS c
        ORDER BY c DESC
        """
    ):
        by_label.append((record["labels"], record["c"]))

    deleted = tx.run(
        """
        MATCH (n)
        WHERE NOT (n)--()
          AND NOT n:_GraphConfig
          AND NOT n:_NsPrefDef
          AND (n:DatatypeProperty OR n:ObjectProperty OR n:Geometry)
        WITH n
        DETACH DELETE n
        RETURN count(*) AS deleted
        """
    ).single()["deleted"]

    return {"deleted": deleted, "by_label": by_label}


def analyze_graph(tx) -> dict:
    print("\n" + "=" * 70)
    print("GRAPH ANALYSIS")
    print("=" * 70)

    print("\n1. NODE COUNTS BY LABEL:")
    for record in tx.run(
        """
        MATCH (n)
        RETURN labels(n) AS labels, count(*) AS count
        ORDER BY count DESC
        LIMIT 20
        """
    ):
        print(f"   {':'.join(record['labels'])}: {record['count']:,}")

    print("\n2. GRAPH TOTALS:")
    total_nodes = tx.run("MATCH (n) RETURN count(n) AS total").single()["total"]
    total_rels = tx.run("MATCH ()-[r]->() RETURN count(r) AS total").single()["total"]
    print(f"   Total Nodes: {total_nodes:,}")
    print(f"   Total Relationships: {total_rels:,}")

    print("\n3. RELATIONSHIP TYPES:")
    for record in tx.run(
        """
        MATCH ()-[r]->()
        RETURN type(r) AS rel_type, count(*) AS count
        ORDER BY count DESC
        LIMIT 15
        """
    ):
        print(f"   {record['rel_type']}: {record['count']:,}")

    print("\n4. BUILDING TOPOLOGY:")
    buildings = tx.run("MATCH (b:Building) RETURN count(b) AS c").single()["c"]
    storeys_record = tx.run(
        """
        MATCH (s:Storey)
        RETURN count(s) AS c,
               collect(coalesce(s.name, s.longName, s.label[0], s.uri))[0..10] AS names
        """
    ).single()
    spaces = tx.run("MATCH (sp:Space) RETURN count(sp) AS c").single()["c"]
    print(f"   Buildings: {buildings}")
    print(f"   Storeys: {storeys_record['c']} - {storeys_record['names']}")
    print(f"   Spaces: {spaces}")

    print("\n5. BUILDING ELEMENTS BY TYPE:")
    for record in tx.run(
        """
        MATCH (e:Element)
        WHERE any(label IN labels(e) WHERE label <> 'Element' AND label <> 'Resource')
        UNWIND [label IN labels(e) WHERE label <> 'Element' AND label <> 'Resource'] AS element_type
        RETURN element_type, count(DISTINCT e) AS count
        ORDER BY count DESC
        """
    ):
        print(f"   {record['element_type']}: {record['count']:,}")

    geom_count = tx.run("MATCH (g:Geometry) RETURN count(g) AS c").single()["c"]
    print("\n6. GEOMETRY NODES:")
    print(f"   Geometry nodes: {geom_count:,}")

    sample_window = tx.run(
        """
        MATCH (w:Window)
        RETURN coalesce(w.name, w.longName, w.label[0], w.uri) AS display,
               w.globalId AS globalId,
               w.uri AS uri
        LIMIT 1
        """
    ).single()
    print("\n7. SAMPLE WINDOW:")
    if sample_window:
        print(f"   Window: {sample_window['display']}")
        print(f"   GlobalId: {sample_window['globalId']}")
        print(f"   URI: {sample_window['uri']}")

    print("\n8. ORPHANED NODES CHECK (top 5):")
    orphaned = False
    for record in tx.run(
        """
        MATCH (n)
        WHERE NOT (n)--()
          AND NOT n:_GraphConfig
          AND NOT n:_NsPrefDef
        RETURN labels(n) AS labels, count(*) AS count
        ORDER BY count DESC
        LIMIT 5
        """
    ):
        orphaned = True
        print(f"   {':'.join(record['labels'])}: {record['count']:,} orphaned nodes")
    if not orphaned:
        print("   ✓ No orphaned nodes")

    return {
        "total_nodes": total_nodes,
        "total_rels": total_rels,
        "geometry": geom_count,
    }


def main() -> None:
    parser = argparse.ArgumentParser(add_help=True)
    parser.add_argument("file", help="Turtle file to import (.ttl)")

    parser.add_argument(
        "--database",
        default=os.getenv("NEO4J_DATABASE") or None,
        help="Neo4j database name (optional; env: NEO4J_DATABASE)",
    )

    delete_group = parser.add_mutually_exclusive_group()
    delete_group.add_argument(
        "--delete",
        dest="delete",
        action="store_true",
        help="Delete existing DB content before import (default)",
    )
    delete_group.add_argument(
        "--no-delete",
        dest="delete",
        action="store_false",
        help="Preserve existing DB content; only import additional RDF",
    )
    parser.set_defaults(delete=True)

    parser.add_argument(
        "--keep-orphans",
        action="store_true",
        help="Do not delete disconnected schema nodes after import",
    )

    parser.add_argument(
        "--embed",
        action="store_true",
        help=(
            "After import, compute embeddings for nodes missing the embedding property and store them in Neo4j "
            "(enables native Neo4j vector search)."
        ),
    )
    parser.add_argument(
        "--embed-label",
        default=os.getenv("BIMGRAPHRAG_VEC_LABEL", "Resource"),
        help=(
            "Label of nodes to embed (env: BIMGRAPHRAG_VEC_LABEL; default: Resource). "
            "Use '*' to match all nodes."
        ),
    )
    parser.add_argument(
        "--embedding-prop",
        default=os.getenv("BIMGRAPHRAG_VEC_PROP", "embedding"),
        help="Property name to store embeddings (env: BIMGRAPHRAG_VEC_PROP; default: embedding)",
    )
    parser.add_argument(
        "--embed-text-props",
        default=os.getenv(
            "BIMGRAPHRAG_EMBED_TEXT_PROPS",
            "name,label,rdfs__label,uri,value",
        ),
        help=(
            "Comma-separated properties to build embedding text from "
            "(env: BIMGRAPHRAG_EMBED_TEXT_PROPS; default: name,label,rdfs__label,uri,value)"
        ),
    )
    parser.add_argument(
        "--embed-model",
        default=os.getenv("BIMGRAPHRAG_EMBED_MODEL", "all-MiniLM-L6-v2"),
        help="SentenceTransformers model name (env: BIMGRAPHRAG_EMBED_MODEL)",
    )
    parser.add_argument(
        "--embed-batch",
        type=int,
        default=64,
        help="Embedding batch size (default: 64)",
    )
    parser.add_argument(
        "--embed-limit",
        type=int,
        default=0,
        help="Max nodes to embed in this run (0 = no limit; default: 0)",
    )
    parser.add_argument(
        "--embed-add-label",
        default=os.getenv("BIMGRAPHRAG_EMBED_ADD_LABEL", ""),
        help=(
            "Optional additional label to SET on nodes that get embedded. "
            "Recommended when using --embed-label '*' so you can index a single label."
        ),
    )
    parser.add_argument(
        "--skip-vector-index",
        action="store_true",
        help="When --embed is used, do not auto-create/await the Neo4j vector index.",
    )
    parser.add_argument(
        "--vector-index-name",
        default=os.getenv("BIMGRAPHRAG_VEC_INDEX", "bimgraphrag_vector"),
        help="Vector index name (env: BIMGRAPHRAG_VEC_INDEX; default: bimgraphrag_vector)",
    )
    parser.add_argument(
        "--vector-index-label",
        default=os.getenv("BIMGRAPHRAG_VEC_LABEL", "Resource"),
        help=(
            "Label used for the Neo4j vector index (default: Resource). "
            "If you embed with '*' and also set --embed-add-label, point the index label to that label."
        ),
    )

    args = parser.parse_args()

    print("=" * 70)
    print("IMPORT RDF TO NEO4J (n10s)")
    print("=" * 70)
    print(f"File: {args.file}")
    print("Format: Turtle")
    print(f"Delete existing DB content: {args.delete}")

    driver = GraphDatabase.driver(URI, auth=(USERNAME, PASSWORD))
    session_kwargs = {"database": args.database} if args.database else {}

    try:
        if args.delete:
            print("\n1. Clearing database...")
            with driver.session(**session_kwargs) as session:
                session.execute_write(clear_database)
            print("✓ Database cleared")
        else:
            print("\n1. Skipping database clear (preserving existing graph)...")

        print("\n2. Initializing Neosemantics...")
        with driver.session(**session_kwargs) as session:
            # Neo4j requires schema modifications to be executed separately from other writes.
            session.execute_write(ensure_n10s_constraint)
            session.execute_write(ensure_n10s_graphconfig)
        print("✓ Neosemantics ready")

        print("\n3. Reading RDF file...")
        with open(args.file, "r", encoding="utf-8") as f:
            rdf_content = f.read()
        print(f"   File size: {len(rdf_content):,} chars ({len(rdf_content) / 1024 / 1024:.2f} MB)")

        print("\n4. Importing RDF to Neo4j...")
        start_time = time.time()
        with driver.session(**session_kwargs) as session:
            result = session.execute_write(import_rdf_inline, rdf_content)
        elapsed = time.time() - start_time

        print(f"\n✓ Import completed in {elapsed:.2f} seconds")
        print(f"   Triples loaded: {result['triplesLoaded']:,}")
        print(f"   Triples parsed: {result['triplesParsed']:,}")
        print(f"   Extra info: {result.get('extraInfo', '')}")

        if args.keep_orphans:
            print("\n5. Skipping orphan schema-node deletion (--keep-orphans)")
        else:
            print("\n5. Deleting orphan schema nodes (DatatypeProperty/ObjectProperty/Geometry)...")
            with driver.session(**session_kwargs) as session:
                orphan_stats = session.execute_write(delete_orphan_schema_nodes)
            print(f"   ✓ Deleted: {orphan_stats['deleted']:,}")
            for labels, c in orphan_stats["by_label"]:
                print(f"     - {labels}: {c:,}")

        print("\n6. Analyzing imported graph...")
        with driver.session(**session_kwargs) as session:
            stats = session.execute_read(analyze_graph)

        if args.embed:
            print("\n7. Embedding nodes for vector search...")
            text_props = [p.strip() for p in str(args.embed_text_props).split(",") if p.strip()]
            embedded = embed_missing_nodes(
                uri=URI,
                username=USERNAME,
                password=PASSWORD,
                database=args.database,
                label=str(args.embed_label),
                embedding_property=str(args.embedding_prop),
                text_properties=text_props,
                model=str(args.embed_model),
                batch_size=int(args.embed_batch),
                limit=int(args.embed_limit),
                add_label=(str(args.embed_add_label).strip() or None),
            )
            print(
                f"   ✓ Embedded {embedded} nodes into :{args.embed_label}.{args.embedding_prop}"
            )

            if not args.skip_vector_index:
                try:
                    probe = embed_query("dimension probe", model_name=str(args.embed_model))
                except VectorizationError as exc:
                    raise SystemExit(str(exc)) from exc

                if probe:
                    print("   Creating/awaiting Neo4j vector index...")
                    index_label = str(args.vector_index_label)
                    if str(args.embed_label).strip() in {"*", "all", "ALL"}:
                        # If embedding across all nodes, the index still needs a concrete label.
                        # Prefer the label we just set (if provided), otherwise fall back to configured label.
                        if str(args.embed_add_label).strip():
                            index_label = str(args.embed_add_label).strip()
                        else:
                            index_label = str(args.vector_index_label)
                    ensure_vector_index(
                        uri=URI,
                        username=USERNAME,
                        password=PASSWORD,
                        database=args.database,
                        index_name=str(args.vector_index_name),
                        label=index_label,
                        embedding_property=str(args.embedding_prop),
                        dimensions=len(probe),
                    )
                    print(f"   ✓ Vector index ready: {args.vector_index_name}")
                else:
                    print("   ⚠ Could not determine embedding dimensions; skipping vector index creation")

        print("\n" + "=" * 70)
        print("IMPORT SUMMARY")
        print("=" * 70)
        imported_name = args.file.split("/")[-1].split("\\")[-1]
        print(f"\n✅ Successfully imported {imported_name}")
        print(f"📊 Nodes: {stats['total_nodes']:,}")
        print(f"📊 Relationships: {stats['total_rels']:,}")

        print("\nExample Cypher Queries (AC20 style):")
        print(
            "\n".join(
                [
                    "MATCH (b:Building)-[:hasStorey]->(s:Storey)-[:hasSpace]->(sp:Space)",
                    "RETURN b.uri, s.label[0] AS storey, count(sp) AS spaces;",
                    "",
                    "MATCH (s:Storey)-[:hasSpace]->(sp:Space)-[:containsElement]->(e:Element)",
                    "RETURN s.label[0] AS storey, labels(e) AS elementLabels, count(e) AS count;",
                ]
            )
        )

    finally:
        driver.close()


if __name__ == "__main__":
    main()
