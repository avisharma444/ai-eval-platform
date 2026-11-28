"""Load a JSONL test set into the evaluation API as a new dataset (draft v1).

Every case arrives UNREVIEWED (R-04). A set written by an LLM is added as GENERATED
with its generator recorded; a person must approve every case before it can be
published and run. This script never reviews or publishes anything.

Usage (from the repo root):
    backend/.venv/bin/python scripts/import_testset.py --api http://127.0.0.1:8000 \\
        --file data/testsets/rag-policy-v1.jsonl --name rag-policy-v1 --plugin rag \\
        --generator-model claude-opus-5-5      (or --human-written)
Provenance must be stated: an LLM-written set must not lose its generator.
The operator key is read from EVAL_API_KEY (needed when the API has one).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

import httpx


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--api", default="http://127.0.0.1:8000")
    parser.add_argument("--file", type=Path, required=True)
    parser.add_argument("--name", required=True, help="dataset name")
    parser.add_argument("--plugin", required=True, help="plugin id the cases are written for")
    parser.add_argument("--description", default="")
    provenance = parser.add_mutually_exclusive_group(required=True)
    provenance.add_argument("--generator-model", help="the LLM that wrote the cases")
    provenance.add_argument("--human-written", action="store_true",
                            help="the cases were written by people (imported as IMPORTED)")
    args = parser.parse_args()

    rows = [json.loads(line) for line in args.file.read_text().splitlines() if line.strip()]
    key = os.environ.get("EVAL_API_KEY")
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    origin = "GENERATED" if args.generator_model else "IMPORTED"
    generator = ({"model": args.generator_model, "source": args.file.name}
                 if args.generator_model else None)

    with httpx.Client(base_url=args.api, headers=headers, timeout=60) as client:
        dataset = client.post("/datasets", json={"name": args.name, "plugin_id": args.plugin,
                                                 "description": args.description})
        if dataset.status_code != 201:
            print(f"creating the dataset failed: {dataset.status_code} {dataset.text}")
            return 1
        version_id = dataset.json()["versions"][0]["id"]
        added = client.post(f"/versions/{version_id}/cases", json={
            "origin": origin, "generator": generator,
            "cases": [{"case_key": r["case_key"], "input": r["input"],
                       "expected": r.get("expected"), "metadata": r.get("metadata", {})}
                      for r in rows]})
        if added.status_code != 201:
            print(f"adding cases failed: {added.status_code} {added.text}")
            return 1

    print(f"dataset {dataset.json()['id']} ({args.name}), draft version {version_id}: "
          f"{len(added.json())} {origin} cases, all UNREVIEWED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
