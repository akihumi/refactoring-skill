#!/usr/bin/env python3
"""Regression checks for observed protocol and grading errors; no model requests."""

import unittest

import run_catalog as catalog


class ProtocolChecks(unittest.TestCase):
    def test_padded_catalog_number(self):
        self.assertTrue(catalog.diagnostic_matches([{"id": "03", "evidence": "tmp = 1"}], 3, "tmp = 1\n"))

    def test_fabricated_evidence_is_rejected(self):
        self.assertFalse(catalog.diagnostic_matches([{"id": "03", "evidence": "missing = 1"}], 3, "tmp = 1\n"))

    def test_literal_boolean_normalization_preserves_source(self):
        answer, parser = catalog.harness.decode_answer('{"flag": True, "missing": null, "source": "def run(v):\\n    return v"}')
        self.assertEqual(parser, "safe-literal-normalization")
        self.assertEqual(answer["source"], "def run(v):\n    return v")
        self.assertIs(answer["flag"], True)
        self.assertIsNone(answer["missing"])

    def test_data_parser_rejects_executable_calls(self):
        with self.assertRaises((ValueError, SyntaxError)):
            catalog.harness.decode_answer('{"value": forbidden_function()}')

    def test_json_lines_input_cases(self):
        text = '### ITEM 26\n```python\ndef run(value):\n    return value\n```\n```json\n1\n2\n3\n4\n5\n6\n7\n8\n```'
        items = catalog.parse_fixture_text(text)
        self.assertEqual(items[0]["cases"], list(range(1, 9)))
        self.assertEqual(items[0]["id"], 26)

    def test_input_envelopes_are_recorded(self):
        fixture = {"source": "def run(value): return value", "cases": [{"input": 1}, {"input": 2}]}
        normalized = catalog.normalize_fixture_inputs(fixture)
        self.assertEqual(normalized["cases"], [1, 2])
        self.assertEqual(normalized["raw_cases"], [{"input": 1}, {"input": 2}])

    def test_grade_rejects_a_changed_result(self):
        fixture = {"id": 51, "language": "python", "source": "def run(value):\n    if value:\n        if value > 2:\n            return 'big'\n    return 'small'\n",
                   "cases": list(range(-3, 6))}
        changed = "def run(value):\n    if not value:\n        return 'small'\n    return 'big'\n"
        verdict = catalog.grade(51, fixture, {"source": changed})
        self.assertEqual(verdict["status"], "failed")
        self.assertGreater(verdict["behavior"]["mismatches"], 0)

    def test_grade_accepts_a_guard_clause(self):
        fixture = {"id": 51, "language": "python", "source": "def run(value):\n    if value:\n        if value > 2:\n            return 'big'\n    return 'small'\n",
                   "cases": list(range(-3, 6))}
        guarded = "def run(value):\n    if not value or value <= 2:\n        return 'small'\n    return 'big'\n"
        self.assertEqual(catalog.grade(51, fixture, {"source": guarded})["status"], "passed-execution-and-structure")


if __name__ == "__main__":
    unittest.main(verbosity=2)
