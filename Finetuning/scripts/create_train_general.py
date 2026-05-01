from __future__ import annotations

import argparse
import hashlib
from pathlib import Path


def _sha256_file(path: Path, chunk_size: int = 1024 * 1024) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(chunk_size), b""):
            h.update(chunk)
    return h.hexdigest()


def _count_lines(path: Path) -> int:
    with path.open("rb") as f:
        return sum(1 for _ in f)


def _concat_jsonl(phase1: Path, phase2: Path, out_path: Path) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)

    # Stream concat; ensure a newline separator between files.
    with phase1.open("rb") as f1, phase2.open("rb") as f2, out_path.open("wb") as out:
        last_byte = b""
        for chunk in iter(lambda: f1.read(1024 * 1024), b""):
            out.write(chunk)
            if chunk:
                last_byte = chunk[-1:]

        if last_byte not in (b"\n", b""):
            out.write(b"\n")

        for chunk in iter(lambda: f2.read(1024 * 1024), b""):
            out.write(chunk)


def main() -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Create the final general training dataset by concatenating Phase 1 + Phase 2, "
            "and write a SHA-256 checksum for freezing."
        )
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parents[1],
        help="Project root (default: repo root)",
    )
    parser.add_argument(
        "--phase1",
        type=Path,
        default=Path("normalized_data/phase1_synth.jsonl"),
        help="Relative path to Phase 1 JSONL",
    )
    parser.add_argument(
        "--phase2",
        type=Path,
        default=Path("normalized_data/phase2_real.jsonl"),
        help="Relative path to Phase 2 JSONL",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=Path("finalized_data/train_general.jsonl"),
        help="Relative path for concatenated output JSONL",
    )
    parser.add_argument(
        "--checksum-file",
        type=Path,
        default=Path("finalized_data/CHECKSUMS_SHA256.txt"),
        help="Relative path for checksum output",
    )

    args = parser.parse_args()

    root: Path = args.root
    phase1: Path = root / args.phase1
    phase2: Path = root / args.phase2
    out_path: Path = root / args.out
    checksum_path: Path = root / args.checksum_file

    if not phase1.exists():
        raise SystemExit(f"Missing Phase 1 file: {phase1}")
    if not phase2.exists():
        raise SystemExit(f"Missing Phase 2 file: {phase2}")

    _concat_jsonl(phase1, phase2, out_path)
    sha = _sha256_file(out_path)

    checksum_path.parent.mkdir(parents=True, exist_ok=True)
    checksum_path.write_text(f"{sha}  {out_path.name}\n", encoding="utf-8")

    # Sanity info.
    phase1_lines = _count_lines(phase1)
    phase2_lines = _count_lines(phase2)
    out_lines = _count_lines(out_path)

    print(f"[✓] Wrote: {out_path}")
    print(f"[✓] Lines: phase1={phase1_lines:,} phase2={phase2_lines:,} train_general={out_lines:,}")
    print(f"[✓] sha256({out_path.name}) = {sha}")
    print(f"[✓] Stored hash: {checksum_path}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
