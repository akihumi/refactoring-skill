#!/usr/bin/env python3
"""Pin down what a function does before refactoring, and check it afterwards.

Usage:
    golden_master.py record  --module billing.py --function calc_invoice --inputs inputs.py --out golden.json
    golden_master.py verify  --golden golden.json
    golden_master.py compare --original old/billing.py --candidate billing.py --function calc_invoice --cases cases.json

Cases come from a JSON file (a list; each case is a list of positional arguments or
{"args": [...], "kwargs": {...}}) or from an inputs module in the same language whose
inputs() returns them. In an inputs module a case may also be a zero-argument function that
builds fresh arguments, for values JSON cannot hold (dates, objects, callbacks).

Each call records the return value or exception (type and message), the arguments after the
call, and what it printed. Exit status 1 means the behaviour differs or could not be observed.
"""

import argparse
import json
from pathlib import Path
import sys

from refkit import execution


def add_source(parser, required=True):
    group = parser.add_mutually_exclusive_group(required=required)
    group.add_argument("--cases", type=Path, help="JSON file with the list of cases")
    group.add_argument("--inputs", type=Path, help="module whose inputs() returns the cases")


def add_run_options(parser):
    parser.add_argument("--sandbox", action="store_true", help="run under macOS sandbox-exec (no network, no reads under /Users)")
    parser.add_argument("--support", nargs="+", type=Path, default=[], help="files the module needs beside it when sandboxed")
    parser.add_argument("--timeout", type=int, default=60)


def run_options(options):
    return {"sandboxed": options.sandbox, "support": options.support, "timeout": options.timeout}


def print_differences(result):
    if result.get("error"):
        print("失敗: " + result["error"])
        for key in ("stderr",):
            if result.get(key):
                print(result[key])
        for run in ("original_run", "candidate_run"):
            if result.get(run, {}).get("stderr"):
                print(f"{run}:\n{result[run]['stderr']}")
        return
    print(f"{result['cases']} 件中 {result['mismatches']} 件が違う")
    for example in result["examples"]:
        print(f"\n#{example['index']} 入力: {json.dumps(example['input'], ensure_ascii=False)}")
        print("  前: " + json.dumps(example["expected"], ensure_ascii=False))
        print("  後: " + json.dumps(example["actual"], ensure_ascii=False))


def warn_if_weak(summary):
    if summary["cases"] == 0:
        print("注意: ケースが 0 件で、何も固定していない")
    elif summary["distinct_outcomes"] < 2:
        print("注意: すべてのケースが同じ結果で、分岐の違いを捉えていない。入力を増やす")
    elif summary["returns"] == 0:
        print("注意: すべてのケースが例外で、正常な結果を固定していない")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    recording = commands.add_parser("record", help="observe the current code and save the results")
    recording.add_argument("--module", type=Path, required=True)
    recording.add_argument("--function", required=True)
    recording.add_argument("--out", type=Path, required=True)
    add_source(recording)
    add_run_options(recording)
    verifying = commands.add_parser("verify", help="observe the code again and compare with a saved recording")
    verifying.add_argument("--golden", type=Path, required=True)
    verifying.add_argument("--module", type=Path, help="observe this file instead of the recorded one")
    add_run_options(verifying)
    comparing = commands.add_parser("compare", help="observe two versions with the same cases")
    comparing.add_argument("--original", type=Path, required=True)
    comparing.add_argument("--candidate", type=Path, required=True)
    comparing.add_argument("--function", required=True)
    add_source(comparing)
    add_run_options(comparing)
    for command in (recording, verifying, comparing):
        command.add_argument("--json", action="store_true")
    options = parser.parse_args()

    if options.command == "record":
        golden = execution.record(options.module, options.function, cases=options.cases, inputs=options.inputs, **run_options(options))
        options.out.write_text(json.dumps(golden, ensure_ascii=False, indent=1))
        summary = golden["summary"]
        if options.json:
            json.dump(summary, sys.stdout)
            print()
        else:
            print(f"{options.out} に {summary['cases']} 件を記録した（正常 {summary['returns']}、例外 {summary['raises']}、結果の種類 {summary['distinct_outcomes']}）")
            warn_if_weak(summary)
        return 0
    if options.command == "verify":
        result = execution.verify(json.loads(options.golden.read_text()), options.module, **run_options(options))
    else:
        result = execution.compare(options.original, options.candidate, options.function,
                                   cases=options.cases, inputs=options.inputs, **run_options(options))
    if options.json:
        json.dump(result, sys.stdout, ensure_ascii=False, indent=2)
        print()
    else:
        print_differences(result)
        if "original_summary" in result:
            warn_if_weak(result["original_summary"])
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
