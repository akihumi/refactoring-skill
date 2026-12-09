#!/usr/bin/env python3
"""Re-evaluate saved answers with the current checks, without model requests."""

import argparse
import hashlib
import json
from pathlib import Path

import run as evaluator


def checker_digest():
    files = [Path(evaluator.__file__), *sorted((evaluator.harness.SKILL / "scripts/refkit").rglob("*.py")),
             *sorted((evaluator.harness.SKILL / "scripts/refkit/runners").glob("*.js")), *sorted((evaluator.ROOT / "inputs").iterdir())]
    digest = hashlib.sha256()
    for file in files:
        digest.update(file.read_bytes())
    return digest.hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directories", type=Path, nargs="+")
    args = parser.parse_args()
    digest = checker_digest()
    evaluator.sandbox.verify_isolation()
    for directory in args.directories:
        for name, case in evaluator.CASES.items():
            record_path = directory / f"{name}.json"
            if not record_path.exists():
                continue
            record = json.loads(record_path.read_text())
            record["evaluation"] = evaluator.evaluate(case, evaluator.case_files(name, directory), record["answer"])
            record["checker_sha256"] = digest
            record_path.write_text(json.dumps(record, ensure_ascii=False, indent=2))
            print(directory.name, name, json.dumps(record["evaluation"]["candidate_gate"], ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
