#!/usr/bin/env python3
"""Re-grade saved catalog answers with the current checks, without model requests."""

import argparse
import hashlib
import json
from pathlib import Path

import run_catalog as evaluator


def checker_digest():
    refkit = evaluator.harness.SKILL / "scripts/refkit"
    digest = hashlib.sha256()
    for file in [Path(evaluator.__file__), *sorted(refkit.rglob("*.py")), *sorted(refkit.rglob("*.js"))]:
        digest.update(file.read_bytes())
    return digest.hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    directory = args.directory.resolve()
    evaluator.sandbox.verify_isolation()
    digest = checker_digest()
    results = []
    for result_path in sorted(directory.glob("[0-9][0-9][0-9].json")):
        record = json.loads(result_path.read_text())
        previous = record["status"]
        fixture_path = directory / "fixtures" / result_path.name
        if record.get("response") and record["id"] not in evaluator.DECISIONS and fixture_path.exists():
            fixture = json.loads(fixture_path.read_text())
            for stale in ("execution", "original_check", "detected", "reason"):
                record.pop(stale, None)
            record.update(evaluator.grade(record["id"], fixture, record["response"]["answer"]))
            record["fixture_sha256"] = hashlib.sha256(fixture_path.read_bytes()).hexdigest()
        if previous != record["status"]:
            record.setdefault("status_history", []).append(previous)
        record["checker_sha256"] = digest
        record.pop("grader_sha256", None)
        result_path.write_text(json.dumps(record, ensure_ascii=False, indent=2))
        results.append(record)
        print(record["id"], record["status"], flush=True)
    summary = evaluator.write_summary(directory, results, "判定の範囲と限界はREADME、実行証拠は各JSONに保存している。")
    print(json.dumps(summary), flush=True)


if __name__ == "__main__":
    main()
