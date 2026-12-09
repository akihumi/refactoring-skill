#!/usr/bin/env python3
"""Tests for refkit. Run: python3 -m unittest discover -s scripts/tests"""

import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))

from refkit import api, catalog, execution, pyast, report, sandbox, smells, techniques  # noqa: E402


def dedent(text):
    return textwrap.dedent(text).lstrip()


def numbers(source, only=None, **limits):
    return [finding.number for finding in smells.scan(dedent(source), limits=smells.Thresholds(**limits), only=only)]


class CatalogTest(unittest.TestCase):
    def test_entries_cover_one_to_hundred(self):
        self.assertEqual(sorted(catalog.entries()), list(range(1, 101)))
        self.assertEqual(catalog.name(51), "ガード節")

    def test_first_techniques_come_from_skill_table(self):
        self.assertIn("51 ガード節", catalog.first_techniques()[4])
        self.assertEqual(set(catalog.first_techniques()), set(range(1, 26)))


class MetricsTest(unittest.TestCase):
    def test_elif_does_not_add_a_level(self):
        source = "def f(x):\n    if x == 1:\n        return 1\n    elif x == 2:\n        return 2\n    elif x == 3:\n        return 3\n"
        self.assertEqual(pyast.max_control_depth(source), 1)

    def test_nested_function_is_measured_on_its_own(self):
        source = "def f(x):\n    if x:\n        def g(y):\n            if y:\n                return y\n        return g\n"
        self.assertEqual(pyast.max_control_depth(source), 1)

    def test_attribute_chain_follows_calls(self):
        import ast
        node = ast.parse("a.b().c.d()", mode="eval").body
        self.assertEqual(pyast.attribute_chain(node), 3)


class SmellTest(unittest.TestCase):
    def test_deep_nesting(self):
        source = """
        def f(a, b, c, d):
            if a:
                for x in b:
                    while c:
                        if d:
                            return x
        """
        self.assertIn(4, numbers(source))
        self.assertNotIn(4, numbers(source, nesting=5))

    def test_long_parameter_list_ignores_self(self):
        source = """
        class A:
            def m(self, a, b, c, d):
                return a
        """
        self.assertNotIn(7, numbers(source))
        self.assertIn(7, numbers(source, parameters=4))

    def test_magic_numbers_skip_named_constants(self):
        self.assertEqual(numbers("RATE = 0.08\ndef f(price):\n    return price * RATE\n"), [])
        self.assertEqual(numbers("def f(price):\n    return price * 0.08\n"), [5])

    def test_duplicates_ignore_names_and_values(self):
        source = """
        def f(order, lines):
            if order["kind"] == "a":
                lines.append(order["name"] + ": " + str(int(order["price"] * 2)))
            if order["kind"] == "b":
                lines.append(order["title"] + "; " + str(int(order["cost"] * 3)))
        """
        self.assertIn(2, numbers(source))

    def test_dead_code(self):
        source = """
        def f(x):
            unused = 3
            return x
            print(x)

        def _helper():
            return 1
        """
        findings = [finding.measure for finding in smells.scan(dedent(source), only={8})]
        self.assertEqual(len(findings), 3, findings)
        unused = [finding.symbol for finding in smells.scan(dedent(source), only={8}, known_references={"f"}) if "調べたファイル" in finding.measure]
        self.assertEqual(unused, [])
        self.assertEqual([finding.symbol for finding in smells.scan("def g():\n    return 1\n", only={8}, known_references=set())], ["g"])

    def test_temporary_field_reset_to_none(self):
        source = """
        class Processor:
            def __init__(self):
                self.pending = None

            def process(self, data):
                self.pending = data
                return self.finish()

            def finish(self):
                value = self.pending
                self.pending = None
                return value
        """
        self.assertIn(17, numbers(source, only={17}))

    def test_single_letter_loop_variable_is_not_vague(self):
        self.assertEqual(numbers("def f(items):\n    for i in items:\n        print(i)\n", ), [])
        self.assertIn(3, numbers("def f(items):\n    t = len(items)\n    return t\n"))

    def test_switch_repeated_on_same_subject(self):
        source = """
        def price(kind):
            if kind == "a":
                return 1
            elif kind == "b":
                return 2

        def label(kind):
            if kind == "a":
                return "A"
            elif kind == "b":
                return "B"
        """
        self.assertIn(16, numbers(source))

    def test_message_chain(self):
        self.assertIn(18, numbers("def f(c):\n    return c.department().manager.address.city\n"))
        self.assertNotIn(18, numbers("def f(c):\n    return c.manager.address\n"))

    def test_global_temporary_field_middle_man_and_data_class(self):
        source = """
        count = 0

        def bump():
            global count
            count += 1

        class Job:
            def __init__(self):
                self.name = ""

            def start(self):
                self.started = True

        class Proxy:
            def __init__(self, inner):
                self.inner = inner

            def a(self):
                return self.inner.a()

            def b(self):
                return self.inner.b()

        class Point:
            def __init__(self, x, y):
                self.x = x
                self.y = y

            def get_x(self):
                return self.x
        """
        found = set(numbers(source))
        self.assertTrue({12, 17, 19, 22} <= found, found)

    def test_data_clump(self):
        source = "def a(start, end, zone):\n    return 1\n\ndef b(start, end, zone, extra):\n    return 2\n"
        self.assertIn(14, numbers(source))

    def test_fixture_shape_marks_semantic_smells_for_review(self):
        self.assertIsNone(smells.fixture_shape(9, "x = 1\n")[0])
        self.assertTrue(smells.fixture_shape(4, "def f(a):\n" + "".join("    " * level + "    if a:\n" for level in range(4)) + "    " * 5 + "return 1\n")[0])


class TechniqueTest(unittest.TestCase):
    NESTED = "def run(v):\n    if v:\n        if v > 2:\n            return 'big'\n    return 'small'\n"
    GUARDED = "def run(v):\n    if not v or v <= 2:\n        return 'small'\n    return 'big'\n"

    def test_guard_clause_proxy(self):
        self.assertEqual(techniques.check(51, self.NESTED, self.GUARDED)[0], True)
        self.assertEqual(techniques.check(51, self.NESTED, self.NESTED)[0], False)

    def test_numbers_without_proxy(self):
        self.assertIsNone(techniques.check(80, self.NESTED, self.GUARDED)[0])

    def test_source_proxy_for_javascript(self):
        self.assertTrue(techniques.check(65, "a && a.b", "a?.b")[0])


class ApiTest(unittest.TestCase):
    ORIGINAL = dedent("""
        LIMIT = 10

        def total(items, rate=0.1):
            return sum(items) * (1 + rate)

        def label(name):
            return name.upper()

        class Cart:
            def add(self, item):
                return item
    """)

    def test_type_hints_alone_are_not_a_signature_change(self):
        hinted = self.ORIGINAL.replace("def total(items, rate=0.1):", "def total(items: list, rate: float = 0.1) -> float:")
        result = api.diff(self.ORIGINAL, hinted, "python")
        self.assertEqual(result["signature_changes"], [])
        self.assertEqual([item["name"] for item in result["annotation_changes"]], ["total"])

    def test_moved_definition_is_not_changed(self):
        moved = "\n\n" + self.ORIGINAL
        self.assertEqual(api.diff(self.ORIGINAL, moved, "python")["changed"], [])

    def test_signature_change_is_reported(self):
        changed = self.ORIGINAL.replace("rate=0.1", "rate=0.2")
        result = api.diff(self.ORIGINAL, changed, "python")
        self.assertEqual([item["name"] for item in result["signature_changes"]], ["total"])
        self.assertTrue(api.problems(result))

    def test_scope_allows_new_helpers_and_flags_other_changes(self):
        candidate = self.ORIGINAL.replace("return sum(items) * (1 + rate)", "return _scale(sum(items), rate)")
        candidate += "\n\ndef _scale(value, rate):\n    return value * (1 + rate)\n"
        candidate = candidate.replace("name.upper()", "name.title()")
        result = api.diff(self.ORIGINAL, candidate, "python", scope=["total"])
        self.assertEqual(result["added"], ["_scale"])
        self.assertEqual(result["out_of_scope"], ["label"])

    def test_class_scope_covers_methods(self):
        candidate = self.ORIGINAL.replace("return item\n", "return [item][0]\n")
        self.assertEqual(api.diff(self.ORIGINAL, candidate, "python", scope=["Cart"])["out_of_scope"], [])

    def test_unchanged_source(self):
        self.assertIn("The candidate is the original source unchanged", api.problems(api.diff(self.ORIGINAL, self.ORIGINAL, "python")))

    def test_formatting_only_change(self):
        result = api.diff(self.ORIGINAL, self.ORIGINAL.replace("(1 + rate)", "( 1 + rate )"), "python")
        self.assertTrue(result["identical_structure"])
        self.assertFalse(result["identical_text"])

    def test_javascript_definitions_and_exports(self):
        source = dedent("""
            // a comment with function fake() {
            function visible(a, b) { return "}" + a + b; }
            const hidden = (x) => { return x * 2; };
            const single = y => y + 1;
            module.exports = { visible };
        """)
        found = api.definitions(source, "javascript")
        self.assertEqual(set(found) - {api.MODULE}, {"visible", "hidden", "single"})
        self.assertTrue(found["visible"].public)
        self.assertFalse(found["hidden"].public)
        changed = source.replace("x * 2", "x + x")
        self.assertEqual(api.diff(source, changed, "javascript", scope=["visible"])["out_of_scope"], ["hidden"])


class ReportTest(unittest.TestCase):
    GOOD = dedent("""
        ## 直した所
        - billing.py:12 深いネスト → ガード節（入れ子が 6 段から 2 段になった）

        ## 動きを変えていないことの確かめ
        - 実行して成功: python3 -m unittest（12 件成功）
        - 未実行: なし
        - 失敗: なし

        ## 直さなかった所
        なし

        ## 見つけたバグ・気になった点
        - billing.py:19 gift のまとめ買いだけ 10 個より多いときに割り引く。直していない
    """)

    def test_good_report(self):
        self.assertEqual(report.check(self.GOOD), {"errors": [], "warnings": []})

    def test_missing_section_and_key(self):
        broken = self.GOOD.replace("## 直さなかった所\nなし\n\n", "").replace("- 失敗: なし\n", "")
        errors = report.check(broken)["errors"]
        self.assertTrue(any("直さなかった所" in error for error in errors))
        self.assertTrue(any("失敗" in error for error in errors))

    def test_claim_without_successful_run(self):
        claimed = self.GOOD.replace("python3 -m unittest（12 件成功）", "なし") + "\n動きは変わっていない。\n"
        self.assertTrue(any("動きが変わっていない" in error for error in report.check(claimed)["errors"]))

    def test_smells_mode(self):
        good = "- billing.py:4 01 長すぎる関数 → 26 関数の抽出（中）\n\n01 から直すのを勧める。\n"
        self.assertEqual(report.check(good, "smells"), {"errors": [], "warnings": []})
        self.assertTrue(report.check("- 長い関数がある\n", "smells")["errors"])


class ExecutionTest(unittest.TestCase):
    def setUp(self):
        self.directory = Path(tempfile.mkdtemp(prefix="refkit-test-"))
        self.addCleanup(shutil.rmtree, self.directory)

    def write(self, name, text):
        path = self.directory / name
        path.write_text(dedent(text))
        return path

    def test_python_compare_catches_return_mutation_output_and_type(self):
        original = self.write("original.py", """
            def f(items, flag=False):
                items.append(1)
                print("seen", len(items))
                return 1 if flag else 2
        """)
        same = self.write("same.py", """
            def f(items, flag=False):
                items.append(1)
                print("seen", len(items))
                if flag:
                    return 1
                return 2
        """)
        cases = [[[], True], [[5], False], {"args": [[]], "kwargs": {"flag": True}}]
        self.assertTrue(execution.compare(original, same, "f", cases=cases)["ok"])
        for body in ("return 1.0 if flag else 2", "items.pop()\n    return 1 if flag else 2"):
            changed = self.write("changed.py", f"""
                def f(items, flag=False):
                    items.append(1)
                    print("seen", len(items))
                    {body}
            """.replace("\n    return", "\n                    return"))
            self.assertFalse(execution.compare(original, changed, "f", cases=cases)["ok"], body)
        quiet = self.write("quiet.py", "def f(items, flag=False):\n    items.append(1)\n    return 1 if flag else 2\n")
        self.assertEqual(execution.compare(original, quiet, "f", cases=cases)["mismatches"], 3)

    def test_exceptions_compare_type_and_message(self):
        original = self.write("original.py", "def f(x):\n    if x < 0:\n        raise ValueError('negative')\n    return x\n")
        other = self.write("other.py", "def f(x):\n    if x < 0:\n        raise ValueError('below zero')\n    return x\n")
        result = execution.compare(original, other, "f", cases=[[-1], [1]])
        self.assertEqual(result["mismatches"], 1)
        self.assertEqual(result["examples"][0]["expected"]["result"], {"raise": "ValueError", "message": "negative"})

    def test_inputs_module_with_factories_and_golden_round_trip(self):
        module = self.write("calendar_math.py", "import datetime\ndef days(a, b):\n    return (b - a).days\n")
        inputs = self.write("inputs.py", """
            import datetime
            def inputs():
                start = datetime.date(2026, 1, 1)
                return [lambda n=n: (start, start + datetime.timedelta(days=n)) for n in range(5)]
        """)
        golden = execution.record(module, "days", inputs=inputs)
        self.assertEqual(golden["summary"]["distinct_outcomes"], 5)
        self.assertTrue(execution.verify(golden)["ok"])
        module.write_text("import datetime\ndef days(a, b):\n    return abs((a - b).days) + 0\n")
        self.assertTrue(execution.verify(golden)["ok"])
        module.write_text("def days(a, b):\n    return (b - a).days + 1\n")
        self.assertEqual(execution.verify(golden)["mismatches"], 5)
        inputs.write_text(inputs.read_text() + "\n")
        with self.assertRaises(ValueError):
            execution.verify(golden)

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_javascript_compare(self):
        original = self.write("original.js", "function f(o) { o.seen = true; return o.a ?? null; }\nmodule.exports = { f };\n")
        same = self.write("same.js", "function f(o) { o.seen = true; return o.a === undefined || o.a === null ? null : o.a; }\nmodule.exports = { f };\n")
        changed = self.write("changed.js", "function f(o) { return o.a || null; }\nmodule.exports = { f };\n")
        cases = [[{"a": 1}], [{"a": 0}], [{}], [{"a": None}]]
        self.assertTrue(execution.compare(original, same, "f", cases=cases)["ok"])
        self.assertEqual(execution.compare(original, changed, "f", cases=cases)["mismatches"], 4)

    @unittest.skipUnless(sandbox.available(), "sandbox-exec is not available")
    def test_sandbox_denies_home_and_runs_comparison(self):
        sandbox.verify_isolation()
        original = self.write("original.py", "def f(x):\n    return x * 2\n")
        self.assertTrue(execution.compare(original, original, "f", cases=[[1], [2]], sandboxed=True)["ok"])

    def test_invalid_case_shape_fails_the_run(self):
        module = self.write("m.py", "def f(x):\n    return x\n")
        self.assertIsNone(execution.observe(module, "f", cases=[5])["observations"])


class CommandLineTest(unittest.TestCase):
    def run_script(self, *arguments, stdin=None):
        return subprocess.run([sys.executable, str(SCRIPTS / arguments[0]), *arguments[1:]],
                              capture_output=True, text=True, input=stdin)

    def test_smell_scan_json(self):
        with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False) as handle:
            handle.write("def f(x):\n    return x * 86400\n")
        self.addCleanup(Path(handle.name).unlink)
        result = self.run_script("smell_scan.py", "--json", handle.name)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual([row["number"] for row in json.loads(result.stdout)["findings"]], [3, 5])

    def test_api_diff_exit_status(self):
        directory = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, directory)
        (directory / "old.py").write_text("def f(a):\n    return a\n")
        (directory / "new.py").write_text("def f(a, b):\n    return a\n")
        self.assertEqual(self.run_script("api_diff.py", str(directory / "old.py"), str(directory / "new.py")).returncode, 1)
        (directory / "new.py").write_text("def f(a):\n    return (a)\n")
        self.assertEqual(self.run_script("api_diff.py", str(directory / "old.py"), str(directory / "new.py")).returncode, 0)

    def test_check_report_from_stdin(self):
        self.assertEqual(self.run_script("check_report.py", "-", stdin=ReportTest.GOOD).returncode, 0)
        self.assertEqual(self.run_script("check_report.py", "-", stdin="## 直した所\n").returncode, 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
