"""Run the Neo4j post-processing Cypher scripts in a fixed, known-good order.

This avoids manual PowerShell piping and ensures the same post-import steps are
applied consistently (derive OBRNIT direct edges, link individuals, archive OWL
internals to declutter Neo4j Browser).

Usage:
    python run_postprocess.py

Optional:
    python run_postprocess.py --include-semantic-inspection

Notes:
  - Requires Docker and a running Neo4j container with cypher-shell available.
  - This script does NOT import TTL files. Import AC20 + OBRNIT first.
"""

from __future__ import annotations

import argparse
import pathlib
import subprocess
import sys
from dataclasses import dataclass


@dataclass(frozen=True)
class Step:
    name: str
    cypher_path: pathlib.Path


def _read_text(path: pathlib.Path) -> str:
    return path.read_text(encoding="utf-8")


def _run_cypher(
    *,
    cypher: str,
    container: str,
    user: str,
    password: str,
    database: str,
) -> subprocess.CompletedProcess[bytes]:
    cmd = [
        "docker",
        "exec",
        "-i",
        container,
        "cypher-shell",
        "-u",
        user,
        "-p",
        password,
        "-d",
        database,
    ]

    # On Windows, subprocess will encode `input` using the active code page
    # when text=True (often cp1252), which can fail on Unicode characters
    # present in .cypher files (e.g., arrows). Send UTF-8 bytes explicitly.
    return subprocess.run(
        cmd,
        input=cypher.encode("utf-8"),
        capture_output=True,
    )


def _decode_output(data: bytes) -> str:
    # cypher-shell output is UTF-8 in practice, but be resilient.
    return data.decode("utf-8", errors="replace")


def main() -> int:
    parser = argparse.ArgumentParser(add_help=True)
    parser.add_argument("--container", default="bimgraphrag-neo4j")
    parser.add_argument("--user", default="neo4j")
    parser.add_argument("--password", default="password123")
    parser.add_argument("--database", default="neo4j")
    parser.add_argument(
        "--include-semantic-inspection",
        action="store_true",
        help=(
            "Run MATERIALIZE_SEMANTIC_INSPECTION_LINKS.cypher as an optional "
            "post-process step."
        ),
    )
    args = parser.parse_args()

    root = pathlib.Path(__file__).resolve().parent
    cypher_dir = root / "cypher"

    steps: list[Step] = [
        Step(
            "Derive direct OBRNIT edges (class-level from OWL restrictions)",
            cypher_dir / "DERIVE_DIRECT_EDGES_FROM_OBRNIT_RESTRICTIONS.cypher",
        ),
        Step(
            "Link OBRNIT individuals to classes + dedup (:INSTANCE_OF)",
            cypher_dir / "LINK_OBRNIT_INDIVIDUALS_TO_CLASSES_AND_DEDUP.cypher",
        ),
        Step(
            "Materialize bot:Space → OBRNITNode (convenience HAS edge)",
            cypher_dir / "MATERIALIZE_BOTSPACE_HAS_OBRNIT_NODE.cypher",
        ),
        Step(
            "Bridge IFC/LBD instances to BEO/BOT classes (:INSTANCE_OF)",
            cypher_dir / "LINK_IFCLBD_INSTANCES_TO_SHARED_ONTOLOGY_CLASSES.cypher",
        ),
    ]

    if args.include_semantic_inspection:
        steps.append(
            Step(
                "Materialize semantic inspection links (class+instance→defect/sensor/nav)",
                cypher_dir / "MATERIALIZE_SEMANTIC_INSPECTION_LINKS.cypher",
            )
        )

    steps.extend(
        [
        Step(
            "Archive datatype-property domain/range links",
            cypher_dir / "ARCHIVE_DATATYPE_PROPERTY_LINKS.cypher",
        ),
        Step(
            "Archive class→restriction links (hide restrictions from expansion)",
            cypher_dir / "ARCHIVE_ALL_RESTRICTIONS.cypher",
        ),
        ]
    )

    steps.append(
        Step(
            "Manual graph check (read-only)",
            cypher_dir / "MANUAL_GRAPH_CHECK_OBRNIT_EXISTING_ONLY.cypher",
        )
    )

    missing = [str(s.cypher_path) for s in steps if not s.cypher_path.exists()]
    if missing:
        print("Missing required cypher files:")
        for p in missing:
            print(f"- {p}")
        return 2

    print("=" * 70)
    print("NEO4J POST-PROCESS RUNNER")
    print("=" * 70)
    print(f"Container: {args.container}")
    print(f"Database:  {args.database}")

    for idx, step in enumerate(steps, start=1):
        print("\n" + "-" * 70)
        print(f"Step {idx}/{len(steps)}: {step.name}")
        print(f"File: {step.cypher_path}")

        cypher = _read_text(step.cypher_path)
        result = _run_cypher(
            cypher=cypher,
            container=args.container,
            user=args.user,
            password=args.password,
            database=args.database,
        )

        stdout = _decode_output(result.stdout)
        stderr = _decode_output(result.stderr)

        if stdout.strip():
            print(stdout.rstrip())
        if result.returncode != 0:
            if stderr.strip():
                print(stderr.rstrip(), file=sys.stderr)
            print(f"\nFAILED at step: {step.name}", file=sys.stderr)
            return result.returncode or 1

    print("\n" + "=" * 70)
    print("POST-PROCESS COMPLETE")
    print("=" * 70)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
