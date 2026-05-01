#!/usr/bin/env python3
from __future__ import annotations

import argparse
import os
import sys

from kg_schema import DEFAULT_SCHEMA, load_schema
from llm_graph_extraction import generate_cypher_query


def main() -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Run inference via vLLM Cypher server (Llama-3.1-8B + LoRA) "
            "and print the generated Cypher query."
        )
    )
    parser.add_argument(
        "question",
        nargs="*",
        help="Natural-language question (if omitted, read from stdin)",
    )
    parser.add_argument(
        "--vllm-url",
        default=os.getenv("BIMGRAPHRAG_CYPHER_VLLM_BASE_URL", "http://localhost:8001"),
        help="vLLM Cypher server URL (default: http://localhost:8001)",
    )
    parser.add_argument(
        "--model",
        default=os.getenv("BIMGRAPHRAG_CYPHER_VLLM_MODEL", "bim_cypher"),
        help="Model name on the vLLM server (default: bim_cypher)",
    )
    parser.add_argument(
        "--max-new-tokens",
        type=int,
        default=int(os.getenv("BIMGRAPHRAG_MAX_NEW_TOKENS", "120")),
        help="Max tokens to generate (default: 120)",
    )
    args = parser.parse_args()

    if args.question:
        question = " ".join(args.question).strip()
    else:
        question = sys.stdin.read().strip()

    if not question:
        print("ERROR: No question provided.", file=sys.stderr)
        return 2

    # Point at the vLLM Cypher server.
    os.environ["BIMGRAPHRAG_CYPHER_VLLM_BASE_URL"] = args.vllm_url
    os.environ["BIMGRAPHRAG_CYPHER_VLLM_MODEL"] = args.model
    os.environ["BIMGRAPHRAG_MAX_NEW_TOKENS"] = str(args.max_new_tokens)

    schema = load_schema() or DEFAULT_SCHEMA
    cypher = generate_cypher_query(question, schema=schema)
    print(cypher)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
