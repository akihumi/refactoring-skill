#!/usr/bin/env python3
"""Check a refactoring report against the format in SKILL.md.

Usage:
    check_report.py report.md
    check_report.py --mode smells findings.md
    pbpaste | check_report.py -

refactor mode: the four sections in order, none empty, the verification section split into
"実行して成功", "未実行" and "失敗", and no claim that behaviour is unchanged without a
successful run. smells mode: every item has a location, a catalog number and an effort.
Exit status 1 means at least one error; warnings alone exit 0.
"""

import argparse
import json
from pathlib import Path
import sys

from refkit import report


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("file", help="Markdown file, or - for standard input")
    parser.add_argument("--mode", choices=("refactor", "smells"), default="refactor")
    parser.add_argument("--json", action="store_true")
    options = parser.parse_args()
    text = sys.stdin.read() if options.file == "-" else Path(options.file).read_text()
    result = report.check(text, options.mode)
    if options.json:
        json.dump(result, sys.stdout, ensure_ascii=False, indent=2)
        print()
    else:
        for error in result["errors"]:
            print("エラー: " + error)
        for warning in result["warnings"]:
            print("注意: " + warning)
        if not result["errors"] and not result["warnings"]:
            print("問題なし")
    return 1 if result["errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
