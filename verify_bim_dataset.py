#!/usr/bin/env python3
"""
Verify every Cypher query in train_bim_500.jsonl against the live Neo4j KG.
Reports: OK / SYNTAX_ERROR / EMPTY (returns 0 rows) / EXCEPTION.
"""
import json, sys
from neo4j import GraphDatabase

URI = "bolt://localhost:7687"
AUTH = ("neo4j", "password123")

INPUT = "/home/reddy/Documents/Thesis_Sync/Finetuning/finalized_data/train_bim_500.jsonl"

driver = GraphDatabase.driver(URI, auth=AUTH)

samples = []
with open(INPUT, "r", encoding="utf-8") as f:
    for line in f:
        samples.append(json.loads(line))

print(f"Loaded {len(samples)} samples.  Verifying …\n")

ok = 0
empty = 0
errors = []

with driver.session() as session:
    for i, s in enumerate(samples):
        cypher = s["output"]
        question = s["input"]
        try:
            result = session.run(cypher)
            records = result.data()
            if len(records) == 0:
                empty += 1
                errors.append({"idx": i, "status": "EMPTY", "question": question, "cypher": cypher})
            else:
                ok += 1
        except Exception as e:
            errors.append({"idx": i, "status": "ERROR", "question": question, "cypher": cypher, "error": str(e)})

driver.close()

print(f"\n=== SUMMARY ===")
print(f"OK       : {ok}")
print(f"EMPTY    : {empty}")
print(f"ERROR    : {len(errors) - empty}")
print(f"TOTAL    : {len(samples)}")
print()

if errors:
    print("=== PROBLEM QUERIES ===")
    for e in errors:
        print(f"[{e['idx']:3d}] {e['status']:6s}  Q: {e['question'][:80]}")
        if 'error' in e:
            print(f"         ERR: {e['error'][:120]}")
        print(f"         CYP: {e['cypher'][:150]}")
        print()

# write problems to a file for downstream fixing
with open("/home/reddy/Documents/Thesis_Sync/thesis_v1/verification_problems.json", "w") as f:
    json.dump(errors, f, indent=2, ensure_ascii=False)
print(f"Problems written to verification_problems.json ({len(errors)} entries)")
