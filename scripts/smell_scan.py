#!/usr/bin/env python3
"""List the code smells that can be found from the structure of Python files.

Usage:
    smell_scan.py src/ app/billing.py
    smell_scan.py --only 4 5 --nesting 3 src/
    smell_scan.py --json src/

Each finding gives the location, the catalog number and name, what was measured, and the
techniques SKILL.md says to try first. Smells that depend on meaning or change history are
listed at the end as ones to judge by reading.
"""

import argparse
from dataclasses import asdict, fields
import json
from pathlib import Path
import sys

from refkit import catalog, smells

SKIPPED_DIRECTORIES = {".git", ".venv", "venv", "node_modules", "__pycache__", "build", "dist", ".tox"}


def python_files(paths, skipped):
    for path in map(Path, paths):
        if path.is_dir():
            for file in sorted(path.rglob("*.py")):
                if not SKIPPED_DIRECTORIES & set(file.relative_to(path).parts):
                    yield file
        elif path.suffix == ".py":
            yield path
        else:
            skipped.append(str(path))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("paths", nargs="+", help="Python files or directories")
    parser.add_argument("--only", nargs="+", type=int, metavar="N", help="catalog numbers to report")
    parser.add_argument("--json", action="store_true", help="print JSON instead of text")
    parser.add_argument("--entry-points", nargs="+", default=["main"], metavar="NAME",
                        help="definitions called from outside by design, never reported as unused (default: main)")
    for limit in fields(smells.Thresholds):
        parser.add_argument("--" + limit.name.replace("_", "-"), type=int, default=limit.default,
                            help=f"report at or above this value (default {limit.default})")
    options = parser.parse_args()
    limits = smells.Thresholds(**{limit.name: getattr(options, limit.name) for limit in fields(smells.Thresholds)})
    first = catalog.first_techniques()
    findings, failures, skipped, sources = [], [], [], {}
    for file in python_files(options.paths, skipped):
        try:
            text = file.read_text()
            sources[file] = (text, smells.references(text))
        except (SyntaxError, UnicodeDecodeError) as error:
            failures.append(f"{file}: {error}")
    # Unused public definitions can only be judged when the files that might use them were read too.
    project_wide = len(sources) > 1 or any(Path(path).is_dir() for path in options.paths)
    known = set().union(*(used for _, used in sources.values())) if project_wide else None
    for file, (text, _) in sources.items():
        findings += smells.scan(text, str(file), limits, options.only, known_references=known, entry_points=options.entry_points)
    manual = sorted(smells.MANUAL if options.only is None else smells.MANUAL & set(options.only))
    if options.json:
        rows = [{**asdict(finding), "name": catalog.name(finding.number), "first_techniques": first.get(finding.number, "")} for finding in findings]
        json.dump({"findings": rows, "read_to_judge": manual, "unparsed": failures, "not_python": skipped}, sys.stdout, ensure_ascii=False, indent=2)
        print()
    else:
        for finding in findings:
            symbol = f" {finding.symbol}" if finding.symbol else ""
            print(f"{finding.path}:{finding.line}{symbol}  {finding.number:02} {catalog.name(finding.number)}  {finding.measure}")
            print(f"    最初に試す手法: {first.get(finding.number, '-')}")
        print(f"\n{len(findings)} 件。")
        if manual:
            print("読んで判断する改善候補（このスクリプトでは探さない）: " + "、".join(f"{number:02} {catalog.name(number)}" for number in manual))
        for path in skipped:
            print("Python 以外なので調べていない: " + path, file=sys.stderr)
        for failure in failures:
            print("解析できなかったファイル: " + failure, file=sys.stderr)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
