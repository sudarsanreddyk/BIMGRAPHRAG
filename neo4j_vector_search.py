from __future__ import annotations

from dataclasses import dataclass
import os
from typing import Any

from neo4j import GraphDatabase


@dataclass(frozen=True)
class Neo4jVectorError(Exception):
    message: str

    def __str__(self) -> str:  # pragma: no cover
        return self.message


def _connect(uri: str, username: str, password: str):
    try:
        return GraphDatabase.driver(uri, auth=(username, password))
    except Exception as exc:  # noqa: BLE001
        raise Neo4jVectorError(f"Failed to connect to Neo4j at {uri}.") from exc


def ensure_vector_index(
    *,
    uri: str,
    username: str,
    password: str,
    index_name: str,
    label: str,
    embedding_property: str,
    dimensions: int,
    similarity: str = "cosine",
    database: str | None = None,
) -> None:
    if not label:
        raise Neo4jVectorError("Vector index label is empty.")
    if not embedding_property:
        raise Neo4jVectorError("Vector index property is empty.")
    if dimensions <= 0:
        raise Neo4jVectorError("Vector dimensions must be > 0.")

    # Neo4j vector index DDL.
    # Neo4j supports multi-label unions (e.g., :Movie|Actor). Keep it conservative.
    label_clean = "|".join(
        [
            part
            for part in (p.strip() for p in str(label).split("|"))
            if part and part.replace("_", "").isalnum()
        ]
    )
    if not label_clean:
        raise Neo4jVectorError("Vector index label is invalid.")

    ddl = (
        f"CREATE VECTOR INDEX {index_name} IF NOT EXISTS "
        f"FOR (n:{label_clean}) ON (n.{embedding_property}) "
        "OPTIONS {indexConfig: {"
        f"`vector.dimensions`: {int(dimensions)}, "
        f"`vector.similarity_function`: '{similarity}'"
        "}}"
    )

    driver = _connect(uri, username, password)
    try:
        session_kwargs = {"database": database} if database else {}
        with driver.session(**session_kwargs) as session:
            try:
                session.run(ddl).consume()
            except Exception as exc:  # noqa: BLE001
                # Most common cause: Neo4j version without vector index support.
                raise Neo4jVectorError(
                    "Failed to create vector index. Ensure your Neo4j version supports vector indexes "
                    "(Neo4j 5 with vector indexing enabled) and that the Cypher syntax is supported. "
                    f"Underlying error: {type(exc).__name__}: {exc}"
                ) from exc

            # Best-effort await.
            try:
                session.run("CALL db.awaitIndexes(60)").consume()
            except Exception:
                pass
    finally:
        driver.close()


def vector_search(
    query_vector: list[float],
    *,
    uri: str | None = None,
    username: str | None = None,
    password: str | None = None,
    database: str | None = None,
    index_name: str | None = None,
    label: str | None = None,
    embedding_property: str | None = None,
    k: int = 5,
    ensure_index: bool = True,
) -> list[dict[str, Any]]:
    """Query Neo4j vector index for nearest nodes.

    Expects nodes to already have an embedding vector stored in `embedding_property`.

    Connection defaults via env vars:
    - NEO4J_URI (default bolt://localhost:7687)
    - NEO4J_USERNAME (default neo4j)
    - NEO4J_PASSWORD (default password123)
    - NEO4J_DATABASE (optional)

    Vector config via env vars:
    - BIMGRAPHRAG_VEC_INDEX (default bimgraphrag_vector)
    - BIMGRAPHRAG_VEC_LABEL (default Resource)
    - BIMGRAPHRAG_VEC_PROP (default embedding)
    - BIMGRAPHRAG_VEC_K (default 5)
    """

    if not query_vector:
        return []

    uri = uri or os.getenv("NEO4J_URI", "bolt://localhost:7687")
    username = username or os.getenv("NEO4J_USERNAME", "neo4j")
    password = password or os.getenv("NEO4J_PASSWORD", "password123")
    database = database or (os.getenv("NEO4J_DATABASE") or None)

    index_name = index_name or os.getenv("BIMGRAPHRAG_VEC_INDEX", "bimgraphrag_vector")
    label = label or os.getenv("BIMGRAPHRAG_VEC_LABEL", "Resource")
    embedding_property = embedding_property or os.getenv("BIMGRAPHRAG_VEC_PROP", "embedding")

    try:
        k = int(os.getenv("BIMGRAPHRAG_VEC_K", str(k)))
    except Exception:
        k = k

    if ensure_index:
        ensure_vector_index(
            uri=uri,
            username=username,
            password=password,
            database=database,
            index_name=index_name,
            label=label,
            embedding_property=embedding_property,
            dimensions=len(query_vector),
        )

    driver = _connect(uri, username, password)
    try:
        session_kwargs = {"database": database} if database else {}
        with driver.session(**session_kwargs) as session:
            rows = session.run(
                """
                CALL db.index.vector.queryNodes($index, $k, $vector)
                YIELD node, score
                RETURN labels(node) AS labels,
                       score AS score,
                       coalesce(node.name, node.label, node.rdfs__label, node.uri, node.value) AS display,
                       node.uri AS uri
                ORDER BY score DESC
                """,
                index=index_name,
                k=max(1, int(k)),
                vector=query_vector,
            )
            return [r.data() for r in rows]
    except Exception as exc:  # noqa: BLE001
        raise Neo4jVectorError(
            f"Neo4j vector search failed: {type(exc).__name__}: {exc}"
        ) from exc
    finally:
        driver.close()
