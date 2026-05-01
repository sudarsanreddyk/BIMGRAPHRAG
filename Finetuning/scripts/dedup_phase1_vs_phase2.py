from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Iterable, Tuple


def _stable_pair(schema: str, user_input: str) -> bytes:
    # Use a null separator to avoid accidental collisions from concatenation.
    # Encode as UTF-8 for stability across platforms.
    return (schema + "\0" + user_input).encode("utf-8", errors="strict")


def hash_schema_input(schema: str, user_input: str) -> str:
    return hashlib.sha256(_stable_pair(schema, user_input)).hexdigest()


def iter_jsonl(path: Path) -> Iterable[dict]:
    with path.open("r", encoding="utf-8") as f:
        for line_no, line in enumerate(f, start=1):
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError as e:
                raise ValueError(f"Invalid JSON on {path} line {line_no}: {e}") from e
            if not isinstance(obj, dict):
                continue
            yield obj


def load_phase2_hashes(phase2_path: Path) -> set[str]:
    hashes: set[str] = set()
    total = 0
    for obj in iter_jsonl(phase2_path):
        total += 1
        schema = obj.get("schema")
        user_input = obj.get("input")
        if not isinstance(schema, str) or not isinstance(user_input, str):
            continue
        hashes.add(hash_schema_input(schema, user_input))

    print(f"[✓] Phase 2 loaded: {total:,} rows")
    print(f"[✓] Unique (schema,input) hashes in Phase 2: {len(hashes):,}")
    return hashes


def dedup_phase1(
    *,
    phase1_path: Path,
    phase2_hashes: set[str],
    output_path: Path,
) -> Tuple[int, int, int]:
    kept = 0
    dropped = 0
    total = 0

    output_path.parent.mkdir(parents=True, exist_ok=True)

    with output_path.open("w", encoding="utf-8") as out:
        for obj in iter_jsonl(phase1_path):
            total += 1
            schema = obj.get("schema")
            user_input = obj.get("input")
            if isinstance(schema, str) and isinstance(user_input, str):
                h = hash_schema_input(schema, user_input)
                if h in phase2_hashes:
                    dropped += 1
                    continue

            out.write(json.dumps(obj, ensure_ascii=False) + "\n")
            kept += 1

    return total, kept, dropped


def file_sha256(path: Path, chunk_size: int = 8 * 1024 * 1024) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            chunk = f.read(chunk_size)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Deduplicate Phase 1 vs Phase 2 by hashing (schema,input). If a duplicate exists in Phase 2, drop the Phase 1 copy."
    )
    parser.add_argument(
        "--phase1",
        type=Path,
        default=Path("normalized_data/phase1_synth.jsonl"),
        help="Path to Phase 1 JSONL (default: normalized_data/phase1_synth.jsonl)",
    )
    parser.add_argument(
        "--phase2",
        type=Path,
        default=Path("normalized_data/phase2_real.jsonl"),
        help="Path to Phase 2 JSONL (default: normalized_data/phase2_real.jsonl)",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("normalized_data/phase1_synth__dedup_vs_phase2.jsonl"),
        help="Output deduped Phase 1 JSONL (default: normalized_data/phase1_synth__dedup_vs_phase2.jsonl)",
    )

    args = parser.parse_args()

    if not args.phase1.exists():
        raise SystemExit(f"Phase 1 file not found: {args.phase1}")
    if not args.phase2.exists():
        raise SystemExit(f"Phase 2 file not found: {args.phase2}")

    phase2_hashes = load_phase2_hashes(args.phase2)

    total, kept, dropped = dedup_phase1(
        phase1_path=args.phase1,
        phase2_hashes=phase2_hashes,
        output_path=args.output,
    )

    print(f"[✓] Phase 1 scanned: {total:,} rows")
    print(f"[✓] Phase 1 kept:   {kept:,} rows")
    print(f"[✓] Phase 1 dropped (duplicate in Phase 2): {dropped:,} rows")

    out_hash = file_sha256(args.output)
    print(f"[✓] Output written: {args.output}")
    print(f"[✓] sha256({args.output.name}) = {out_hash}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
