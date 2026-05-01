from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from neo4j import GraphDatabase


@dataclass(frozen=True)
class Neo4jSchemaError(Exception):
    message: str

    def __str__(self) -> str:  # pragma: no cover
        return self.message


def _try_call(tx, cypher: str) -> list[dict[str, Any]]:
    result = tx.run(cypher)
    return [record.data() for record in result]


def extract_neo4j_schema(
    *,
    uri: str,
    username: str,
    password: str,
    database: str | None = None,
    include_properties: bool = True,
    label_limit: int = 500,
    rel_limit: int = 500,
) -> dict:
    """Extract a lightweight schema description from Neo4j.

    Returns a dict suitable for passing to the LLM extraction prompt.
    """

    try:
        driver = GraphDatabase.driver(uri, auth=(username, password))
    except Exception as exc:  # noqa: BLE001
        raise Neo4jSchemaError(f"Failed to create Neo4j driver for {uri}.") from exc

    try:
        session_kwargs = {"database": database} if database else {}
        with driver.session(**session_kwargs) as session:
            labels_rows = session.execute_read(lambda tx: _try_call(tx, "CALL db.labels()"))
            rels_rows = session.execute_read(
                lambda tx: _try_call(tx, "CALL db.relationshipTypes()")
            )

            node_labels = [r.get("label") for r in labels_rows if r.get("label")]
            relationship_types = [
                r.get("relationshipType") for r in rels_rows if r.get("relationshipType")
            ]

            node_labels = sorted(set(node_labels))[: max(1, int(label_limit))]
            relationship_types = sorted(set(relationship_types))[: max(1, int(rel_limit))]

            schema: dict[str, Any] = {
                "node_labels": node_labels,
                "relationship_types": relationship_types,
            }

            if include_properties:
                # Built-in procedures (Neo4j 4+ / 5+). May be slow on huge DBs.
                node_props: dict[str, set[str]] = {}
                rel_props: dict[str, set[str]] = {}

                try:
                    ntp_rows = session.execute_read(
                        lambda tx: _try_call(tx, "CALL db.schema.nodeTypeProperties()")
                    )
                    for row in ntp_rows:
                        node_type = str(row.get("nodeType") or "")
                        prop_name = row.get("propertyName")
                        if not node_type or not prop_name:
                            continue
                        # nodeType often looks like ":`Label`" or ":`A`:`B`"
                        labels = [p.strip("`") for p in node_type.split(":") if p]
                        if not labels:
                            continue
                        for lbl in labels:
                            node_props.setdefault(lbl, set()).add(str(prop_name))

                    rtp_rows = session.execute_read(
                        lambda tx: _try_call(tx, "CALL db.schema.relTypeProperties()")
                    )
                    for row in rtp_rows:
                        rel_type = row.get("relType")
                        prop_name = row.get("propertyName")
                        if not rel_type or not prop_name:
                            continue
                        # relType often looks like ":`REL_NAME`" — strip backticks/colons
                        clean_rel = str(rel_type).strip("`").strip(":").strip("`")
                        rel_props.setdefault(clean_rel, set()).add(str(prop_name))

                    schema["node_properties"] = {
                        k: sorted(v) for k, v in sorted(node_props.items())
                    }
                    schema["relationship_properties"] = {
                        k: sorted(v) for k, v in sorted(rel_props.items())
                    }
                except Exception:
                    # Properties are optional; keep labels + rel types even if this fails.
                    pass

            # Extract relationship patterns (source label → rel type → target label)
            # Use the most *specific* label on each node (skip generic ones like
            # Resource, Class, NamedIndividual that almost every node carries).
            try:
                pattern_rows = session.execute_read(
                    lambda tx: _try_call(
                        tx,
                        "MATCH (a)-[r]->(b) "
                        "WITH labels(a) AS la, type(r) AS t, labels(b) AS lb "
                        "WITH "
                        "  coalesce("
                        "    [x IN la WHERE NOT x IN ['Resource','NamedIndividual','OntologyClass','BEOClass','BOTClass','OBRNITClass','Vectorized']][0],"
                        "    la[0]"
                        "  ) AS s, "
                        "  t, "
                        "  coalesce("
                        "    [x IN lb WHERE NOT x IN ['Resource','NamedIndividual','OntologyClass','BEOClass','BOTClass','OBRNITClass','Vectorized']][0],"
                        "    lb[0]"
                        "  ) AS e "
                        "WHERE s IS NOT NULL AND e IS NOT NULL "
                        "RETURN DISTINCT s, t, e LIMIT 2000",
                    )
                )
                patterns: list[str] = []
                seen: set[str] = set()
                for row in pattern_rows:
                    s = row.get("s") or ""
                    t = row.get("t") or ""
                    e = row.get("e") or ""
                    if s and t and e:
                        pat = f"(:{s})-[:{t}]->(:{e})"
                        if pat not in seen:
                            seen.add(pat)
                            patterns.append(pat)
                if patterns:
                    schema["relationship_patterns"] = patterns
            except Exception:
                # Patterns are optional; keep the rest of the schema.
                pass

            return schema
    except Neo4jSchemaError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise Neo4jSchemaError("Failed to query Neo4j schema procedures.") from exc
    finally:
        try:
            driver.close()
        except Exception:
            pass
