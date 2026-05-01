import json
import argparse
from pathlib import Path
from typing import Any, Dict, Iterable, Iterator, Optional
import re

from dataclasses import dataclass

import pyarrow.parquet as pq

INSTRUCTION = (
    "Generate a Cypher query based on the given graph schema and natural language question."
)

def read_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def iter_json_array(path: Path) -> Iterator[Dict[str, Any]]:
    """Load a JSON file and yield dict rows if it is a list of objects."""
    data = read_json(path)
    if isinstance(data, list):
        for item in data:
            if isinstance(item, dict):
                yield item


def iter_parquet_rows(path: Path) -> Iterator[Dict[str, Any]]:
    parquet_file = pq.ParquetFile(path)
    for batch in parquet_file.iter_batches(batch_size=2048):
        for row in batch.to_pylist():
            if isinstance(row, dict):
                yield row


def write_jsonl(rows: Iterable[Dict[str, Any]], out_path: Path) -> int:
    count = 0
    with out_path.open("w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
            count += 1
    return count


@dataclass(frozen=True)
class SchemaInfo:
    schema_text: str
    labels: frozenset[str]
    rel_types: frozenset[str]


_RE_LINE_COMMENT = re.compile(r"//.*?$", re.MULTILINE)
_RE_BLOCK_COMMENT = re.compile(r"/\*.*?\*/", re.DOTALL)
_RE_SINGLE_QUOTED = re.compile(r"'(?:[^'\\]|\\.)*'", re.DOTALL)
_RE_DOUBLE_QUOTED = re.compile(r'"(?:[^"\\]|\\.)*"', re.DOTALL)


def _strip_cypher_literals_and_comments(cypher: str) -> str:
    # Remove comments first, then string literals.
    text = _RE_BLOCK_COMMENT.sub(" ", cypher)
    text = _RE_LINE_COMMENT.sub(" ", text)
    text = _RE_SINGLE_QUOTED.sub("''", text)
    text = _RE_DOUBLE_QUOTED.sub('""', text)
    return text


def extract_labels_from_cypher(cypher: str) -> set[str]:
    """Extract node labels from Cypher patterns like (n:Label:Other)."""

    cleaned = _strip_cypher_literals_and_comments(cypher)
    labels: set[str] = set()

    # Pull simple parenthesized node patterns (no nested parens).
    for segment in re.findall(r"\([^()]*\)", cleaned):
        # Collect all :Label tokens inside.
        for label in re.findall(r":\s*`?([A-Za-z_][A-Za-z0-9_]*)`?", segment):
            labels.add(label)
    return labels


def extract_relationship_types_from_cypher(cypher: str) -> set[str]:
    """Extract relationship types from Cypher patterns like [:REL|:OTHER]."""

    cleaned = _strip_cypher_literals_and_comments(cypher)
    rels: set[str] = set()

    for segment in re.findall(r"\[[^\[\]]*\]", cleaned):
        for rel in re.findall(r":\s*`?([A-Za-z_][A-Za-z0-9_]*)`?", segment):
            rels.add(rel)
    return rels


def schema_info_from_obj(schema_obj: Any) -> Optional[SchemaInfo]:
    if not isinstance(schema_obj, dict):
        return None

    node_props = schema_obj.get("node_props")
    rel_props = schema_obj.get("rel_props")
    relationships = schema_obj.get("relationships")

    labels: set[str] = set()
    if isinstance(node_props, dict):
        for k in node_props.keys():
            if isinstance(k, str):
                labels.add(k)

    rel_types: set[str] = set()
    if isinstance(rel_props, dict):
        for k in rel_props.keys():
            if isinstance(k, str):
                rel_types.add(k)

    if isinstance(relationships, list):
        for rel in relationships:
            if isinstance(rel, dict):
                t = rel.get("type")
                if isinstance(t, str) and t:
                    rel_types.add(t)

    schema_text = json.dumps(schema_obj, ensure_ascii=False)
    return SchemaInfo(schema_text=schema_text, labels=frozenset(labels), rel_types=frozenset(rel_types))


def validate_cypher_against_schema(cypher: str, schema: SchemaInfo) -> bool:
    used_labels = extract_labels_from_cypher(cypher)
    used_rels = extract_relationship_types_from_cypher(cypher)

    # If there are no extracted labels/rels, don't drop.
    if used_labels and not used_labels.issubset(schema.labels):
        return False
    if used_rels and not used_rels.issubset(schema.rel_types):
        return False
    return True


def load_db_schema_map(schema_jsonl_path: Path) -> Dict[str, SchemaInfo]:
    """Load dataset -> schema-string map.

    Expected format: JSONL where each line is like {"dataset_name": {<schema object>}}.
    The resulting schema is stored as a JSON string.
    """

    schema_map: Dict[str, SchemaInfo] = {}
    with schema_jsonl_path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            obj = json.loads(line)
            if not isinstance(obj, dict):
                continue
            for dataset_name, schema_obj in obj.items():
                if not isinstance(dataset_name, str):
                    continue
                info = schema_info_from_obj(schema_obj)
                if info is None:
                    continue
                schema_map[dataset_name] = info
    return schema_map

# -----------------------------
# Normalizers per dataset
# -----------------------------

def _clean_str(value: Any) -> Optional[str]:
    if value is None:
        return None
    if not isinstance(value, str):
        value = str(value)
    value = value.strip()
    return value if value else None


def _normalize_question_key(text: str) -> str:
    # Normalize whitespace so minor formatting differences don't break matching.
    return re.sub(r"\s+", " ", text.strip())


def _canonical_dataset_name(folder_name: str) -> str:
    # Manual folder aliases (manual "bloom" corresponds to automated "bloom50")
    if folder_name == "bloom":
        return "bloom50"
    return folder_name


def _dedup_key(schema: str, user_input: str) -> tuple[str, str]:
    # Deduplicate by exact schema string + whitespace-normalized question.
    return (schema, _normalize_question_key(user_input))


def _parse_boolish_01(value: Any) -> Optional[int]:
    """Parse fields like 'result [0/1]' which often appear as '0'/'1' strings."""
    if value is None:
        return None
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, (int, float)):
        return int(value)
    if isinstance(value, str):
        s = value.strip()
        if s in {"0", "1"}:
            return int(s)
    return None


def normalize_synthcypher(samples: Iterable[Dict[str, Any]]) -> Iterator[Dict[str, str]]:
    for s in samples:
        question = _clean_str(s.get("Question"))
        cypher = _clean_str(s.get("Cypher"))
        schema = _clean_str(s.get("Schema"))
        if not (question and cypher and schema):
            continue
        yield {
            "instruction": INSTRUCTION,
            "schema": schema,
            "input": question,
            "output": cypher,
        }


def normalize_neo4j(samples: Iterable[Dict[str, Any]]) -> Iterator[Dict[str, str]]:
    for s in samples:
        question = _clean_str(s.get("question"))
        cypher = _clean_str(s.get("cypher"))
        schema = _clean_str(s.get("schema"))
        if not (question and cypher and schema):
            continue
        yield {
            "instruction": INSTRUCTION,
            "schema": schema,
            "input": question,
            "output": cypher,
        }


def normalize_generic_json(samples: Iterable[Dict[str, Any]]) -> Iterator[Dict[str, str]]:
    """Normalize JSON datasets that must contain schema.

    Rows missing schema are skipped.
    """

    for s in samples:
        question = _clean_str(s.get("NL Question") or s.get("question"))
        cypher = _clean_str(s.get("Cypher") or s.get("cypher"))
        schema = _clean_str(s.get("Schema") or s.get("schema"))
        if not (question and cypher and schema):
            continue

        yield {
            "instruction": INSTRUCTION,
            "schema": schema,
            "input": question,
            "output": cypher,
        }


def normalize_json_with_folder_schema(
    samples: Iterable[Dict[str, Any]], *, schema_override: str
) -> Iterator[Dict[str, str]]:
    """Normalize JSON samples using a provided schema (required)."""
    schema_text = _clean_str(schema_override)
    if not schema_text:
        return

    for s in samples:
        question = _clean_str(s.get("NL Question") or s.get("question"))
        cypher = _clean_str(s.get("Cypher") or s.get("cypher"))
        if not (question and cypher):
            continue
        yield {
            "instruction": INSTRUCTION,
            "schema": schema_text,
            "input": question,
            "output": cypher,
        }


def iter_manual_bad_keys(
    manual_json_paths: Iterable[Path],
    *,
    manual_dir: Path,
    schema_for_folder,
) -> set[tuple[str, str]]:
    """Return set of (dataset_folder, normalized_question) flagged as bad in manual validation.

    A manual record is considered bad if either result==0 or logical==0.
    """

    bad: set[tuple[str, str]] = set()

    for json_path in manual_json_paths:
        folder = json_path.relative_to(manual_dir).parts[0]
        canonical = _canonical_dataset_name(folder)
        if not schema_for_folder(folder):
            # If we don't have a schema for this folder, we can't include it anyway.
            continue

        for s in iter_json_array(json_path):
            question = _clean_str(s.get("NL Question") or s.get("question"))
            if not question:
                continue

            result_val = _parse_boolish_01(s.get("result [0/1]"))
            logical_val = _parse_boolish_01(s.get("logical [0/1]"))

            # Treat missing flags as not-bad (keep) unless explicitly 0.
            if result_val == 0 or logical_val == 0:
                bad.add((canonical, _normalize_question_key(question)))

    return bad


# -----------------------------
# Main
# -----------------------------

def main(args):
    out_dir = Path(args.output)
    out_dir.mkdir(parents=True, exist_ok=True)

    data_root = Path(args.data_root)
    if not data_root.exists():
        raise SystemExit(f"data_root does not exist: {data_root}")

    # Phase 1 — ServiceNow SynthCypher (parquet)
    servicenow_dir = data_root / "ServiceNow-AI__SynthCypher" / "data"
    phase1_parquets = sorted(servicenow_dir.glob("*.parquet"))
    if not phase1_parquets:
        raise SystemExit(f"No parquet files found in: {servicenow_dir}")

    def phase1_rows() -> Iterator[Dict[str, str]]:
        for parquet_path in phase1_parquets:
            yield from normalize_synthcypher(iter_parquet_rows(parquet_path))

    phase1_count = write_jsonl(phase1_rows(), out_dir / "phase1_synth.jsonl")
    print(f"[✓] Phase 1 (ServiceNow SynthCypher): {phase1_count} samples")

    # Phase 2 — Remaining datasets merged
    neo4j_dir = data_root / "neo4j__text2cypher-2024v1" / "data"
    neo4j_parquets = sorted(neo4j_dir.glob("*.parquet"))

    automated_dir = data_root / "Automated_Validated_Datasets"
    manual_dir = data_root / "Manually_Validated_Datasets"

    automated_schema_path = Path(args.automated_schema)
    if not automated_schema_path.exists():
        raise SystemExit(f"Automated schema file not found: {automated_schema_path}")

    automated_schema_map = load_db_schema_map(automated_schema_path)

    automated_jsons = [
        p
        for p in automated_dir.rglob("*.json")
        if p.name.endswith("_all_passed.json")
    ]
    manual_jsons = [p for p in manual_dir.rglob("*.json")]

    def _schema_for_folder(folder_name: str) -> Optional[SchemaInfo]:
        # Direct match for automated folders
        if folder_name in automated_schema_map:
            return automated_schema_map[folder_name]
        # Manual folder aliases
        canonical = _canonical_dataset_name(folder_name)
        if canonical in automated_schema_map:
            return automated_schema_map[canonical]
        return None

    manual_bad_keys = iter_manual_bad_keys(
        manual_jsons, manual_dir=manual_dir, schema_for_folder=_schema_for_folder
    )

    def phase2_rows() -> Iterator[Dict[str, str]]:
        # Priority order (highest -> lowest): neo4j > manual > automated
        seen: set[tuple[str, str]] = set()

        # 1) neo4j first (highest priority)
        for parquet_path in neo4j_parquets:
            for row in normalize_neo4j(iter_parquet_rows(parquet_path)):
                key = _dedup_key(row["schema"], row["input"])
                if key in seen:
                    continue
                seen.add(key)
                yield row

        # 2) manual next (beats automated)
        for json_path in sorted(manual_jsons):
            folder = json_path.relative_to(manual_dir).parts[0]
            canonical = _canonical_dataset_name(folder)
            schema_info = _schema_for_folder(folder)
            if not schema_info:
                continue

            for s in iter_json_array(json_path):
                question = _clean_str(s.get("NL Question") or s.get("question"))
                if not question:
                    continue
                qkey = _normalize_question_key(question)
                if (canonical, qkey) in manual_bad_keys:
                    continue

                cypher = _clean_str(s.get("Cypher") or s.get("cypher"))
                if not cypher:
                    continue
                if not validate_cypher_against_schema(cypher, schema_info):
                    continue

                row = {
                    "instruction": INSTRUCTION,
                    "schema": schema_info.schema_text,
                    "input": question,
                    "output": cypher,
                }
                key = _dedup_key(row["schema"], row["input"])
                if key in seen:
                    continue
                seen.add(key)
                yield row

        # 3) automated last (lowest priority)
        for json_path in sorted(automated_jsons):
            folder = json_path.relative_to(automated_dir).parts[0]
            canonical = _canonical_dataset_name(folder)
            schema_info = _schema_for_folder(folder)
            if not schema_info:
                continue
            for row in normalize_json_with_folder_schema(
                iter_json_array(json_path), schema_override=schema_info.schema_text
            ):
                qkey = _normalize_question_key(row["input"])
                # If manual validation flagged this question as bad, drop it from automated too.
                if (canonical, qkey) in manual_bad_keys:
                    continue
                if not validate_cypher_against_schema(row["output"], schema_info):
                    continue

                key = _dedup_key(row["schema"], row["input"])
                if key in seen:
                    continue
                seen.add(key)
                yield row

    phase2_count = write_jsonl(phase2_rows(), out_dir / "phase2_real.jsonl")
    print(f"[✓] Phase 2 (merged remaining): {phase2_count} samples")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--data-root",
        default=str(Path(__file__).resolve().parents[1] / "data"),
        help="Path to the data directory (default: ./data)",
    )
    parser.add_argument(
        "--output",
        default=str(Path(__file__).resolve().parents[1] / "normalized_data"),
        help="Output directory (default: ./normalized_data)",
    )
    parser.add_argument(
        "--automated-schema",
        default=str(Path(__file__).resolve().parents[1] / "data" / "Automated_Validated_Datasets" / "db_schema.jsonl"),
        help="Path to db_schema.jsonl for Automated_Validated_Datasets",
    )

    main(parser.parse_args())
