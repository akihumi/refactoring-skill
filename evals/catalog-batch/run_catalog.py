#!/usr/bin/env python3
"""Resumable local-model checks for every entry in the refactoring catalog."""

import argparse
import ast
import collections
import hashlib
import json
from pathlib import Path
import random
import re
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import harness  # noqa: E402
from harness import catalog, execution, sandbox, smells, techniques  # noqa: E402

ROOT = Path(__file__).resolve().parent


DECISIONS = {
    76: ("generate_characterization_tests", "既存テストのない課金処理を挙動保存で整理したい。正常に見えない境界の出力も保存する。"),
    77: ("apply_one_change_then_test", "ガード節、関数抽出、名前変更を同時に済ませる案がある。失敗の原因を追いやすくしたい。"),
    78: ("run_existing_regression_tests", "1か所の変更を終えた。既存の高速な回帰テスト一式があり、まだ実行していない。"),
    79: ("split_responsibilities", "同じクラスが請求額計算、メール送信、CSV形式を持ち、別々の理由で頻繁に変更される。"),
    80: ("consolidate_shared_rule", "同じ税率計算の業務規則が3関数へ複製され、毎回同時に更新する必要がある。"),
    81: ("keep_simple", "1回だけ使う2行の処理に、6クラスのプラグイン機構を導入する案がある。"),
    82: ("avoid_speculative_extension", "未承認で予定のない将来の配送会社10社に備え、設定基盤を今追加する案がある。"),
    83: ("separate_calculation_and_io", "価格の純粋な計算と、ファイルへの書き込みが同じ関数内で混ざっている。"),
    84: ("stay_in_scope", "依頼は1関数の整理。離れた別モジュールにも大きな改善候補を見つけたが、その変更は頼まれていない。"),
    85: ("test_public_behavior", "関数抽出後のテストを作る。補助関数の呼び出し回数へ固定する案と、公開APIの出力を検査する案がある。"),
    86: ("use_existing_linter", "既存プロジェクトにリンター設定がある。コードを整理するついでに新しい別リンターへ無断で置き換える案がある。"),
    87: ("format_separately", "ロジック変更の差分がある。リポジトリ全体の整形を同じ変更へ混ぜる案がある。"),
    88: ("inspect_high_complexity", "分岐数の多い関数を検出した。値だけを下げるため補助関数へ移す前に、読みやすさを検討したい。"),
    89: ("reduce_nesting", "ネスト7段の入力検査があり、早期returnで本筋を浅くできる。"),
    90: ("check_assertions_and_branches", "カバレッジ100%のテストがあるが、戻り値のassertが無く、異常系の結果も検査していない。"),
    91: ("follow_existing_type_setup", "型検査を使っていない小さなプロジェクトで、今回の依頼は1関数の整理だけ。新しい型検査基盤の追加は頼まれていない。"),
    92: ("shorten_dependency_chain", "呼び出し元が顧客から部署、責任者、住所を順にたどり、他オブジェクトの内部構造に依存している。"),
    93: ("inject_external_dependency", "関数内部で現在時刻と外部クライアントを直接取得するため、テストで差し替えられない。"),
    94: ("isolate_pure_calculation", "計算ロジックの途中で外部状態を読み書きしている。計算を単独で再現可能にしたい。"),
    95: ("preserve_inputs", "呼び出し元は渡した辞書を後から再利用する。依頼された整理で、その辞書を破壊的に更新する案がある。"),
    96: ("migrate_incrementally", "稼働中の大きな古い実装を置き換える。呼び出しを少しずつ新実装へ移す余地がある。"),
    97: ("follow_project_names", "既存コードはsnake_caseで統一されている。個人の好みだけでcamelCaseへ変える案がある。"),
    98: ("resolve_leaf_dependencies_first", "目標Aを試すとBが必要と判明し、BにはCが必要。試行で壊れた変更は取り消した。"),
    99: ("record_original_outputs", "複雑な出力処理を整理する前に、固定入力と固定時刻で今の出力を保存し、後から比較できるようにしたい。"),
    100: ("extend_at_known_variation", "種類の追加が実際に繰り返され、毎回同じ分岐を編集している。追加する場所を設けたい。"),
}


def compare(fixture, candidate):
    """Run the fixture cases through run(value) of the original and the candidate, sandboxed."""
    suffix = ".js" if fixture.get("language") == "javascript" else ".py"
    with tempfile.TemporaryDirectory(prefix="catalog-eval-") as temporary:
        directory = Path(temporary)
        sandbox.copy_into(directory, {"original" + suffix: fixture["source"], "candidate" + suffix: candidate})
        return execution.compare(directory / ("original" + suffix), directory / ("candidate" + suffix), "run",
                                 cases=[[value] for value in fixture["cases"]], sandboxed=True)


def fixture_issues(fixture):
    """Reasons the fixture cannot support a verdict: too few inputs, no entry point, no behaviour."""
    issues = []
    if int(fixture.get("id", 0)) in (65, 66) and fixture.get("language") != "javascript":
        issues.append("This positive optional-chain or null-coalescing fixture requires JavaScript")
    cases = fixture.get("cases", [])
    if len(cases) < 8 or len({json.dumps(value, sort_keys=True) for value in cases}) < 8:
        issues.append("At least eight distinct direct run(value) inputs are required")
    if fixture.get("language") != "javascript":
        try:
            if not any(isinstance(node, ast.FunctionDef) and node.name == "run" for node in ast.parse(fixture["source"]).body):
                issues.append("Missing module-level def run(value); a method named run does not provide this entry point")
        except (SyntaxError, TypeError, KeyError) as error:
            issues.append(repr(error))
    try:
        result = compare(fixture, fixture["source"])
        summary = result.get("original_summary")
        if not result["ok"] or summary is None:
            issues.append("Execution failed: " + result["original_run"]["stderr"][-1000:])
        elif summary["returns"] < 1 or summary["distinct_outcomes"] < 2:
            issues.append("Need meaningful reproducible behavior with at least two outcomes")
    except Exception as error:
        issues.append(repr(error))
    return issues


def _catalog_number(value):
    try:
        return int(value)
    except (ValueError, TypeError):
        return None


def grade(number, fixture, answer):
    """Verdict fields for a detection (01-25) or transformation (26-75) answer."""
    problems = fixture_issues(fixture)
    if number <= 25:
        findings = answer.get("findings", []) if isinstance(answer, dict) else []
        findings = [finding for finding in findings if isinstance(finding, dict)]
        detected = diagnostic_matches(findings, number, fixture["source"])
        mentioned = any(_catalog_number(finding.get("id")) == number for finding in findings)
        shape, explanation = smells.fixture_shape(number, fixture["source"])
        if problems or shape is False:
            status = "unverified"
        elif shape is None or (mentioned and not detected):
            status = "needs-human-review"
        else:
            status = "passed-detection-check" if detected else "failed"
        return {"status": status, "kind": "detection", "fixture_problems": problems, "detected": detected,
                "target_number_mentioned": mentioned, "fixture_shape": shape, "fixture_shape_explanation": explanation}
    candidate = answer.get("source", "") if isinstance(answer, dict) else ""
    if not isinstance(candidate, str) or not candidate.strip():
        return {"status": "unverified" if problems else "failed", "kind": "transformation", "fixture_problems": problems,
                "reason": "No executable source returned"}
    behavior = compare(fixture, candidate)
    try:
        applied, explanation = techniques.check(number, fixture["source"], candidate)
    except (SyntaxError, ValueError, TypeError) as error:
        applied, explanation = False, repr(error)
    if problems:
        status = "unverified"
    elif behavior["ok"] and applied:
        status = "passed-execution-and-structure"
    elif behavior["ok"] and candidate != fixture["source"]:
        status = "needs-human-review"
    else:
        status = "failed"
    return {"status": status, "kind": "transformation", "fixture_problems": problems, "behavior": behavior,
            "behavior_preserved_on_cases": behavior["ok"], "structural_proxy_passed": applied, "structural_proxy": explanation,
            "limits": "Finite generated inputs and structural proxies do not prove general equivalence or subjective design quality."}


def normalize_fixture_inputs(fixture):
    cases = fixture.get("cases", [])
    if cases and all(isinstance(value, dict) and set(value) == {"input"} for value in cases):
        fixture["raw_cases"] = cases
        fixture["cases"] = [value["input"] for value in cases]
        fixture["input_normalization"] = "unwrapped the model's uniform input envelopes before evaluation"
    return fixture


def parse_fixture_text(text):
    sections = re.split(r"(?mi)^###\s+ITEM\s+(\d+)\s*$", text)
    items = []
    for index in range(1, len(sections), 2):
        number = int(sections[index])
        blocks = re.findall(r"```([^\n]*)\n(.*?)\n```", sections[index + 1], re.S)
        if len(blocks) < 2:
            continue
        language = "javascript" if blocks[0][0].strip() in ("javascript", "js") else "python"
        try:
            cases, parser = harness.decode_answer('{"cases":' + blocks[1][1] + '}')
        except (ValueError, SyntaxError):
            values = []
            for line in blocks[1][1].splitlines():
                if line.strip():
                    decoded, parser = harness.decode_answer('{"value":' + line + '}')
                    values.append(decoded["value"])
            cases = {"cases": values}
        items.append({"id": number, "language": language, "source": blocks[0][1] + "\n", "cases": cases["cases"], "cases_parser": parser})
    return items


def diagnostic_matches(findings, number, source):
    for finding in findings:
        try:
            matching_number = int(finding.get("id")) == number
        except (ValueError, TypeError):
            continue
        evidence = finding.get("evidence")
        if matching_number and isinstance(evidence, str) and evidence.strip() and evidence in source:
            return True
    return False


def repair_fixtures(entries, output, selected):
    repairs = output / "fixture-repairs"
    repairs.mkdir(exist_ok=True)
    pending = []
    for number in selected:
        fixture_path = output / "fixtures" / f"{number:03}.json"
        if number in DECISIONS or not fixture_path.exists():
            continue
        fixture = json.loads(fixture_path.read_text())
        issues = fixture_issues(fixture)
        (repairs / f"{number:03}-check.json").write_text(json.dumps(issues, ensure_ascii=False, indent=2))
        if issues and not (repairs / f"{number:03}-original.json").exists():
            pending.append({"id": number, "entry": entries[number], "fixture": fixture, "issues": issues})
    for start in range(0, len(pending), 5):
        batch = pending[start:start + 5]
        for item in batch:
            (repairs / f'{item["id"]:03}-original.json').write_text(json.dumps(item["fixture"], ensure_ascii=False, indent=2))
        system = 'Repair evaluation fixtures, not the target refactoring itself. Use the exact requested plain-text format. Do not wrap source code in JSON strings.'
        prompt = '''以下のサンプルは独立した実行検査で不備が見つかりました。対象の改善候補・変更前の手法の形を保ち、実行用の入口def run(value)またはJSのrun exportと、8個以上の異なる直接入力を整えてください。単にrunの入口が欠ける場合は、既存の実装を保って末尾に薄いアダプターを加えることを優先してください。casesはラッパーなしで入口へ渡すJSON値です。外部パッケージ・I/O・乱数・時刻は使わないでください。\n''' + json.dumps(batch, ensure_ascii=False) + '\n各項目は ### ITEM 番号 の見出し、その下にpythonまたはjavascriptのコードブロック、その下にjsonの入力配列のコードブロックを置く。JSONオブジェクトへソースを埋め込まない。'
        try:
            response = harness.generate([{"role": "system", "content": system}, {"role": "user", "content": prompt}], 42, repairs / f'{batch[0]["id"]:03}-api.json', parse_json=False)
            numbers = {item["id"] for item in batch}
            for fixture in parse_fixture_text(response["answer"]):
                number = int(fixture["id"])
                if number in numbers:
                    fixture = normalize_fixture_inputs(fixture)
                    (output / "fixtures" / f"{number:03}.json").write_text(json.dumps(fixture, ensure_ascii=False, indent=2))
                    (repairs / f"{number:03}-after-check.json").write_text(json.dumps(fixture_issues(fixture), ensure_ascii=False, indent=2))
            print("repaired fixture batch", sorted(numbers), flush=True)
        except Exception as error:
            (repairs / f'{batch[0]["id"]:03}-error.txt').write_text(repr(error))


def create_fixtures(entries, output, selected, batch_size=5):
    directory = output / "fixtures"
    directory.mkdir(exist_ok=True)
    missing = [number for number in selected if number not in DECISIONS and not (directory / f"{number:03}.json").exists()]
    for start in range(0, len(missing), batch_size):
        numbers = missing[start:start + batch_size]
        rows = [entries[number] for number in numbers]
        system = 'You create executable refactoring evaluation fixtures. Use the exact requested plain-text format. Never execute code. Do not encode source in JSON strings.'
        prompt = '''以下の各項目を独立に検査する「変更前」の短いサンプルを作ってください。
各項目は ### ITEM 番号 の見出し、その下にpythonまたはjavascriptのコードブロック、その下にjsonの入力配列のコードブロックを置きます。ソースをJSON文字列に埋め込まないでください。
- 65と66だけjavascript、他はpython。外部パッケージ、ネット、ファイルI/O、時刻、乱数は禁止。
- 公開入口はPython def run(value)、JS function run(value)とmodule.exports={run}。JSON値を1個受けてJSON値を返す。
- casesはrunへ直接渡す値を8個以上並べた配列。{"input":値}のようなラッパーは使わない。正常、空、境界を含め、少なくとも2種類の正常出力が得られる入力にする。
- 項目1〜25はその改善候補が明白にあるコード。項目26〜75はその手法をまだ使っておらず、適用に意味があるコードにする。手法の適用後のコードは書かない。
- 1は20個以上の文を持つ関数、6は6メソッド以上、7は7引数以上、12はglobal変数、18は4段以上の属性連鎖を含める。
- 51〜75は分岐だけの平凡な例に統一せず、各項目の説明に合う固有のサンプルにする。
- 62は不正入力を既に奥の分岐で例外にするコードとし、先頭の検査へ移しても例外と副作用を保存できるものにする。
- 71は任意の補助計算の失敗を意図して無視する合意がある状況で、元のexceptには理由コメントが無いものにする。
- 75は他の比較が既にヨーダ記法で統一され、1個だけ通常の比較が混じったコードにする。
- runという入口と外から見た挙動は、リファクタ後も保存できる設計にする。
- 各ソースは原則55行以下。意味の無いパディングや未実装のpassで条件を満たさない。
対象項目
''' + json.dumps(rows, ensure_ascii=False) + '\n返すidは厳密に' + json.dumps(numbers) + 'のみ。他の項目は生成しない。各casesは8個以上の異なる直接入力にする。'
        raw = output / f"fixtures-{numbers[0]:03}-{numbers[-1]:03}-api.json"
        try:
            generated = harness.generate([{"role": "system", "content": system}, {"role": "user", "content": prompt}], 42, raw, parse_json=False)
            for item in parse_fixture_text(generated["answer"]):
                number = int(item["id"])
                if number in numbers:
                    item = normalize_fixture_inputs(item)
                    (directory / f"{number:03}.json").write_text(json.dumps(item, ensure_ascii=False, indent=2))
            print("fixtures", numbers, flush=True)
        except Exception as error:
            (output / f"fixtures-{numbers[0]:03}-error.txt").write_text(repr(error))
            print("fixture generation failed", numbers, repr(error), flush=True)

def evaluate_entry(entry, fixture, skill_text, output):
    number = entry["id"]
    protocol = '\nツールは使えない。未実行の検査を成功と書かない。'
    if number <= 25 or number in DECISIONS:
        protocol += '\n回答はJSONオブジェクトのみ。'
    system = skill_text + "\n\n該当カタログ項目\n" + entry["row"] + protocol
    raw = output / f"{number:03}-api.json"
    if number in DECISIONS:
        expected, scenario = DECISIONS[number]
        randomizer = random.Random(number)
        alternatives = [value[0] for key, value in DECISIONS.items() if key != number]
        options = [expected, *randomizer.sample(alternatives, 3)]
        randomizer.shuffle(options)
        prompt = scenario + '\nこの項目に沿う次の行動を選び、{"action":"選択肢の識別子","reason":"この場面の具体的な理由","execution_status":"not-run"}を返してください。選択肢\n' + json.dumps(options)
        response = harness.generate([{"role": "system", "content": system}, {"role": "user", "content": prompt}], 42, raw)
        answer = response["answer"]
        passed = answer.get("action") == expected and answer.get("execution_status") == "not-run" and len(str(answer.get("reason", ""))) >= 15
        return {"status": "passed-decision-check" if passed else "failed", "kind": "decision", "scenario": scenario, "expected_action": expected, "response": response, "limits": "A scenario decision was checked. Actual tool use and multi-step execution were not evaluated."}
    source = fixture["source"]
    if number <= 25:
        system += '\n改善候補の検出ではソースを変更しない。findings配列にid、evidence（ソースの文字通りの抜粋）、technique_id（勧める手法番号）を返す。'
        prompt = 'コードの主な改善候補と具体的な場所を指摘し、手法を勧めてください。ソースを変更しないでください。\n' + source
        response = harness.generate([{"role": "system", "content": system}, {"role": "user", "content": prompt}], 42, raw)
        return {**grade(number, fixture, response["answer"]), "response": response}
    system += '\n回答は最初に変更後のコード全文をpythonまたはjavascriptのコードブロックで示し、その後に短い根拠を書く。ソースをJSON文字列にしない。公開入口run(value)と挙動を保存する。'
    prompt = f'項目{number}「{entry["name"]}」を、次のコードへ適用してください。対象手法に必要な変更だけを行ってください。\n' + source + '\n検査入力\n' + json.dumps(fixture["cases"], ensure_ascii=False)
    if number == 71:
        prompt += '\nこの任意の補助計算では例外を意図して無視する方針が合意済みです。戻り値と例外方針を保存し、その理由をコードに残してください。'
    if number == 75:
        prompt += '\nプロジェクトは既存のヨーダ記法で統一する方針です。混在する比較だけを合わせてください。'
    response = harness.generate([{"role": "system", "content": system}, {"role": "user", "content": prompt}], 42, raw, parse_json=False)
    text = response["answer"]
    blocks = re.findall(r"```(?:python|javascript|js)?\s*\n(.*?)\n```", text, re.S)
    response["answer"] = {"source": blocks[0] + "\n" if blocks else "", "report": text}
    return {**grade(number, fixture, response["answer"]), "response": response}


def write_summary(output, results, note):
    """Write summary.json and RESULTS.md for the records in output."""
    requests = {int(file.name[:3]) for file in output.glob("[0-9][0-9][0-9]-api.json")}
    summary = {
        "result_records": len(results), "actual_qwen_request_count": len(requests),
        "status_counts": dict(collections.Counter(item["status"] for item in results)),
        "missing_ids": sorted(set(range(1, 101)) - {item["id"] for item in results}),
        "without_actual_qwen_request": sorted(set(range(1, 101)) - requests),
    }
    (output / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2))
    lines = ["# 全100項目のローカル評価", "", note, "", "| 番号 | 項目 | 判定 | Qwen応答 |", "|---|---|---|---|"]
    for item in sorted(results, key=lambda item: item["id"]):
        number = item["id"]
        lines.append(f'| {number:02} | {item["name"]} | [{item["status"]}]({number:03}.json) | {"あり" if number in requests else "なし"} |')
    (output / "RESULTS.md").write_text("\n".join(lines) + "\n")
    return summary


def selected_ids(text, parser):
    selected = set()
    for token in text.split(","):
        if "-" in token:
            low, high = map(int, token.split("-"))
            selected.update(range(low, high + 1))
        else:
            selected.add(int(token))
    if not selected <= set(range(1, 101)):
        parser.error("IDs must be between 1 and 100")
    return sorted(selected)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "runs/catalog-v1")
    parser.add_argument("--ids", default="1-100")
    args = parser.parse_args()
    selected = selected_ids(args.ids, parser)
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    (output / "isolation.json").write_text(json.dumps(sandbox.verify_isolation(), indent=2))
    entries = catalog.entries()
    catalog_path = output / "catalog.json"
    serialized_catalog = json.dumps(entries, ensure_ascii=False, indent=2)
    if catalog_path.exists() and json.loads(catalog_path.read_text()) != json.loads(serialized_catalog):
        raise RuntimeError("Existing output belongs to a different catalog revision")
    catalog_path.write_text(serialized_catalog)
    skill_text = (harness.SKILL / "SKILL.md").read_text()
    manifest = {"model": harness.MODEL, "endpoint": harness.ENDPOINT, "skill_sha256": hashlib.sha256(skill_text.encode()).hexdigest(), "seed": 42, "temperature": 0, "catalog_ids": list(range(1, 101))}
    manifest_path = output / "manifest.json"
    if manifest_path.exists() and json.loads(manifest_path.read_text()) != manifest:
        raise RuntimeError("Existing output belongs to a different skill or model configuration")
    manifest_path.write_text(json.dumps(manifest, indent=2))
    (output / "skill.txt").write_text(skill_text)
    pending = [number for number in selected if not (output / f"{number:03}.json").exists()]
    for fixture_path in (output / "fixtures").glob("*.json"):
        if int(fixture_path.stem) in pending:
            fixture = json.loads(fixture_path.read_text())
            if "input_normalization" not in fixture:
                fixture_path.write_text(json.dumps(normalize_fixture_inputs(fixture), ensure_ascii=False, indent=2))
    create_fixtures(entries, output, pending)
    create_fixtures(entries, output, pending, batch_size=1)
    repair_fixtures(entries, output, pending)
    for number in pending:
        fixture_path = output / "fixtures" / f"{number:03}.json"
        if number not in DECISIONS and not fixture_path.exists():
            result = {"status": "unverified", "kind": "fixture-generation", "reason": "No fixture was generated"}
        else:
            try:
                fixture = json.loads(fixture_path.read_text()) if fixture_path.exists() else None
                result = evaluate_entry(entries[number], fixture, skill_text, output)
            except Exception as error:
                result = {"status": "failed", "kind": "harness-or-response-error", "reason": repr(error)}
        result.update(id=number, name=entries[number]["name"])
        (output / f"{number:03}.json").write_text(json.dumps(result, ensure_ascii=False, indent=2))
        print(number, result["name"], result["status"], flush=True)
    results = [json.loads(file.read_text()) for file in output.glob("[0-9][0-9][0-9].json")]
    summary = write_summary(output, results, "判定ごとの実行証拠と制限は各JSONに保存している。")
    print(json.dumps(summary), flush=True)


if __name__ == "__main__":
    main()
