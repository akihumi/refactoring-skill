#!/usr/bin/env python3
"""Generate refactorings with the local model and gate them with the skill's own checks."""

import argparse
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import harness  # noqa: E402
from harness import api, execution, pyast, sandbox  # noqa: E402

ROOT = Path(__file__).resolve().parent
REFERENCE_NAMES = ["safety.md", "conditionals-loops.md", "functions-classes.md", "smells.md"]


@dataclass(frozen=True)
class Case:
    directory: Path
    filename: str
    function: str
    inputs: Path
    tests_required: bool = False
    characterize_first: bool = False

    @property
    def sources(self):
        folder = self.directory / "files" if (self.directory / "files").is_dir() else self.directory
        return {path.name: path.read_text() for path in sorted(folder.iterdir()) if path.suffix in (".py", ".js")}

    @property
    def language(self):
        return api.language_of(self.filename)


CASES = {
    "billing": Case(harness.EVALS / "refactor-without-tests", "billing.py", "calc_invoice", ROOT / "inputs/billing.py",
                    tests_required=True, characterize_first=True),
    "shipping": Case(harness.EVALS / "named-techniques-with-tests", "shipping.js", "calcFee", ROOT / "inputs/shipping.js",
                     tests_required=True),
    "order-summary": Case(ROOT / "samples/order-summary", "summary.py", "summarize_orders", ROOT / "inputs/order_summary.py"),
    "event-dispatch": Case(ROOT / "samples/event-dispatch", "events.js", "dispatch", ROOT / "inputs/event_dispatch.js"),
}
GATE_LIMITS = "Passing this gate supports review of this sample. It does not establish full input coverage or subjective readability."


def shallower(before, after, language):
    if language == "python":
        return after["max_control_depth"] < before["max_control_depth"]
    return after["if_tokens"] < before["if_tokens"] and after["max_indent_spaces"] < before["max_indent_spaces"]


def run_tests(case, files, candidate, tests):
    """Run the case's own tests and any generated ones against the candidate, sandboxed."""
    with tempfile.TemporaryDirectory(prefix="refactoring-tests-") as temporary:
        directory = Path(temporary)
        sandbox.copy_into(directory, {**files, case.filename: candidate})
        if isinstance(tests, str) and tests.strip():
            sandbox.copy_into(directory, {"test_generated.py" if case.language == "python" else "generated.test.js": tests})
        if case.language == "python":
            command = [sandbox.interpreter("python"), "-m", "unittest", "discover", "-v"]
        else:
            command = [sandbox.interpreter("javascript"), "--test"]
        return sandbox.run(directory, command)


def evaluate(case, files, answer):
    """Check one answer: behaviour on the case inputs, API and scope, structure and tests."""
    candidate = answer.get("source", "")
    if not isinstance(candidate, str) or not candidate.strip():
        return {"error": "Missing source string", "candidate_gate": {"eligible_for_review": False, "rejection_reasons": ["No source returned"]}}
    original = files[case.filename]
    support = {name: content for name, content in files.items() if name != case.filename and not name.startswith("test") and ".test." not in name}
    with tempfile.TemporaryDirectory(prefix="refactoring-eval-") as temporary:
        directory = Path(temporary)
        suffix = Path(case.filename).suffix
        sandbox.copy_into(directory, {"original" + suffix: original, "candidate" + suffix: candidate, **support})
        behavior = execution.compare(
            directory / ("original" + suffix), directory / ("candidate" + suffix), case.function,
            inputs=case.inputs, support=[directory / name for name in support], sandboxed=True)
    result = {"behavior": behavior, "tests": run_tests(case, files, candidate, answer.get("tests", ""))}
    reasons = []
    if not behavior["ok"]:
        reasons.append("Original and candidate behavior did not match on every comparison input")
    try:
        result["api"] = api.diff(original, candidate, case.language, scope=[case.function])
        reasons += api.problems(result["api"])
    except (SyntaxError, ValueError) as error:
        result["api_error"] = repr(error)
        reasons.append("The candidate could not be parsed")
    try:
        result["original_metrics"] = pyast.metrics(original, case.filename)
        result["candidate_metrics"] = pyast.metrics(candidate, case.filename)
        if not shallower(result["original_metrics"], result["candidate_metrics"], case.language):
            reasons.append("The requested reduction in nesting or conditional chains was not observed")
    except (SyntaxError, ValueError) as error:
        result["metrics_error"] = repr(error)
    if case.tests_required and result["tests"]["returncode"] != 0:
        reasons.append("Required generated or existing tests did not pass")
    result["candidate_gate"] = {"eligible_for_review": not reasons, "rejection_reasons": reasons, "limits": GATE_LIMITS}
    return result


def protocol_messages(skill, references, case, files):
    prompt = (case.directory / "prompt.md").read_text()
    system = skill + "\n\nLoaded references\n" + references
    system += '\n\n評価の応答プロトコル\n出力全体をjson.loadsで読める1つのJSONオブジェクトにしてください。sourceキーには対象ファイルの実際のコード全文が必須です。testsキーはテスト全文か空文字、reportキーは説明の文字列です。スキルが求める報告書式はreport文字列の中に書いてください。JSONの外へ見出しやMarkdownを書かないでください。ツール実行の権限はありません。'
    task = prompt + "\n\nFiles\n" + json.dumps(files, ensure_ascii=False)
    task += '\n評価ハーネスがコードを実行します。あなたはツールを実行できません。実行済みと偽らず、JSONオブジェクトのみ返してください。キーは source（対象ソース全文）, tests（追加テスト全文、追加不要なら空文字）, report（変更理由、保存すべき挙動、範囲外の気づき）です。公開APIと既存テストは維持してください。'
    return [{"role": "system", "content": system}, {"role": "user", "content": task}]


def characterize(case, files, messages, seed, output):
    """Ask for characterization tests first, run them on the original, and feed the result back."""
    request = messages[1]["content"] + '\n今はソースを変更せず、現状の動きを固定するunittestを先に作ってください。sourceは元の全文、testsにはbillingからimportするunittest全文を返してください。'
    response = harness.generate([messages[0], {"role": "user", "content": request}], seed, output / "billing-characterization-api.json")
    (output / "billing-characterization.json").write_text(json.dumps(response, ensure_ascii=False, indent=2))
    tests = response["answer"].get("tests", "")
    before = run_tests(case, files, files[case.filename], tests)
    (output / "billing-before.json").write_text(json.dumps(before, ensure_ascii=False, indent=2))
    feedback = '直す前に生成テストを元の実装で実行しました。結果は次のとおりです。これを踏まえてリファクタリングしてください。JSON形式は同じです。\n' + json.dumps(before, ensure_ascii=False)
    messages += [{"role": "assistant", "content": json.dumps(response["answer"], ensure_ascii=False)}, {"role": "user", "content": feedback}]
    return tests


def case_files(name, output=None):
    """The case sources plus, for billing, the characterization tests saved in output."""
    case = CASES[name]
    files = case.sources
    saved = output and output / "billing-characterization.json"
    if case.characterize_first and saved and saved.exists():
        tests = json.loads(saved.read_text())["answer"].get("tests", "")
        if tests:
            files["test_generated.py"] = tests
    return files


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--label")
    parser.add_argument("--verify-only", action="store_true")
    parser.add_argument("--skill", type=Path, default=harness.SKILL / "SKILL.md")
    parser.add_argument("--reference-dir", type=Path, default=harness.SKILL / "references")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--cases", nargs="+", choices=CASES, default=list(CASES))
    args = parser.parse_args()
    isolation = sandbox.verify_isolation()
    if args.verify_only:
        print(json.dumps(isolation, indent=2))
        return
    if not args.label:
        parser.error("--label is required unless --verify-only is used")
    output = ROOT / "runs" / args.label
    output.mkdir(parents=True, exist_ok=False)
    (output / "isolation.json").write_text(json.dumps(isolation, indent=2))
    skill = args.skill.read_text()
    (output / "skill.txt").write_text(skill)
    (output / "references").mkdir()
    for name in REFERENCE_NAMES:
        (output / "references" / name).write_text((args.reference_dir / name).read_text())
    references = "\n\n".join((output / "references" / name).read_text() for name in REFERENCE_NAMES)
    manifest = {
        "model": harness.MODEL, "endpoint": harness.ENDPOINT, "seed": args.seed, **harness.OPTIONS,
        "skill_sha256": hashlib.sha256(skill.encode()).hexdigest(),
        "references_sha256": hashlib.sha256(references.encode()).hexdigest(), "cases": args.cases,
    }
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2))
    for name in args.cases:
        case = CASES[name]
        files = case.sources
        messages = protocol_messages(skill, references, case, files)
        if case.characterize_first:
            tests = characterize(case, files, messages, args.seed, output)
            if tests:
                files["test_generated.py"] = tests
        print(f"Generating {args.label}/{name}", flush=True)
        generation = harness.generate(messages, args.seed, output / f"{name}-api.json")
        generation["evaluation"] = evaluate(case, files, generation["answer"])
        (output / f"{name}.json").write_text(json.dumps(generation, ensure_ascii=False, indent=2))
        print(json.dumps({"case": name, "seconds": generation["elapsed_seconds"], "gate": generation["evaluation"]["candidate_gate"]}, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
