#!/usr/bin/env python3
"""Compare the old and new version of a Python or JavaScript file by definition.

Usage:
    api_diff.py old/billing.py billing.py --scope calc_invoice
    api_diff.py --git HEAD billing.py --scope calc_invoice --technique 51

Reports public signature changes, removed public definitions, which definitions changed,
whether anything outside --scope changed, and whether the file came back unchanged.
--technique N also checks the structural proxy for catalog technique N (26-75).
Exit status 1 means one of these broke the rules of the skill.
"""

import argparse
import json
from pathlib import Path
import subprocess
import sys

from refkit import api, catalog, techniques


def read_from_git(revision, path):
    path = Path(path).resolve()
    top = subprocess.run(["git", "-C", str(path.parent), "rev-parse", "--show-toplevel"],
                         capture_output=True, text=True, check=True).stdout.strip()
    relative = path.relative_to(Path(top).resolve()).as_posix()
    return subprocess.run(["git", "-C", top, "show", f"{revision}:{relative}"],
                          capture_output=True, text=True, check=True).stdout


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("files", nargs="+", help="OLD NEW, or only NEW with --git")
    parser.add_argument("--git", metavar="REVISION", help="read the old version from this git revision")
    parser.add_argument("--scope", nargs="+", metavar="NAME", help="definitions the change was asked to touch (fnmatch patterns)")
    parser.add_argument("--technique", type=int, metavar="N", help="catalog technique number whose shape should appear")
    parser.add_argument("--allow-unchanged", action="store_true", help="do not fail when the file is unchanged")
    parser.add_argument("--json", action="store_true")
    options = parser.parse_args()
    if options.git:
        if len(options.files) != 1:
            parser.error("with --git give only the new file")
        new_path = Path(options.files[0])
        original = read_from_git(options.git, new_path)
    else:
        if len(options.files) != 2:
            parser.error("give OLD and NEW")
        original, new_path = Path(options.files[0]).read_text(), Path(options.files[1])
    candidate = new_path.read_text()
    result = api.diff(original, candidate, api.language_of(new_path), options.scope)
    reasons = api.problems(result)
    if options.allow_unchanged:
        reasons = [reason for reason in reasons if "unchanged" not in reason]
    if options.technique is not None:
        passed, explanation = techniques.check(options.technique, original, candidate)
        result["technique"] = {"number": options.technique, "passed": passed, "explanation": explanation}
        if passed is False:
            reasons.append(f"The shape of technique {options.technique} ({catalog.name(options.technique)}) did not appear")
    result["problems"] = reasons
    if options.json:
        json.dump(result, sys.stdout, ensure_ascii=False, indent=2)
        print()
    else:
        print("変わった定義: " + (", ".join(result["changed"]) or "なし"))
        print("足された定義: " + (", ".join(result["added"]) or "なし"))
        print("消えた定義: " + (", ".join(result["removed"]) or "なし"))
        print("モジュール直下のコード: " + ("変わった" if result["module_level_changed"] else "同じ"))
        for change in result["signature_changes"]:
            print(f"公開シグネチャの変更: {change['before']}  →  {change['after']}")
        for change in result["annotation_changes"]:
            print(f"型注釈だけの変更（呼び出し方は同じ）: {change['before']}  →  {change['after']}")
        if result["out_of_scope"] is not None:
            print("範囲外の変更: " + (", ".join(result["out_of_scope"]) or "なし"))
        if "technique" in result:
            technique = result["technique"]
            verdict = {True: "現れた", False: "現れていない", None: "判定できない（構造の目安がない）"}[technique["passed"]]
            print(f"手法 {technique['number']:02} {catalog.name(technique['number'])} の形: {verdict}")
        if result["identical_structure"] and not result["identical_text"]:
            print("注意: 構文木は同じで、書式やコメントだけが変わっている")
        for reason in reasons:
            print("問題: " + reason)
    return 1 if reasons else 0


if __name__ == "__main__":
    sys.exit(main())
