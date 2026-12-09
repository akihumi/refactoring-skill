"""Structural proxies that show whether a technique (catalog 26-75) left its shape in the code.

A proxy compares counts before and after the change. Passing it shows that the shape of the
technique appeared; it does not show that the change is a good one.
"""

import ast
import re

from .pyast import technique_metrics


def _has_exception_reason(source):
    return bool(re.search(r"(?im)#.*(?:意図|無視|任意|optional|intentional|ignore)", source))


def _reordered_boolean_operands(before, after):
    return any(left != right and sorted(left) == sorted(right) for left in before for right in after)


RULES = {
    26: lambda b, a: a["functions"] > b["functions"],
    27: lambda b, a: a["names"] != b["names"] and a["nodes"] == b["nodes"],
    28: lambda b, a: a["function_names"] != b["function_names"],
    29: lambda b, a: a["assignments"] > b["assignments"],
    30: lambda b, a: a["classes"] > b["classes"],
    31: lambda b, a: a["functions"] < b["functions"],
    32: lambda b, a: a["reassigned"] < b["reassigned"],
    33: lambda b, a: a["max_params"] < b["max_params"],
    34: lambda b, a: a["max_params"] < b["max_params"] and a["functions"] >= b["functions"],
    35: lambda b, a: a["functions"] > b["functions"],
    36: lambda b, a: a["ownership"] != b["ownership"],
    37: lambda b, a: a["functions"] > b["functions"] or a["loops"] > b["loops"],
    38: lambda b, a: a["classes"] > b["classes"] and a["module_functions"] < b["module_functions"],
    39: lambda b, a: a["assignments"] < b["assignments"],
    40: lambda b, a: a["nodes"] < b["nodes"],
    41: lambda b, a: ast.dump(b["tree"]) != ast.dump(a["tree"]) and a["nodes"] == b["nodes"],
    42: lambda b, a: a["functions"] < b["functions"] and a["max_params"] > b["max_params"],
    43: lambda b, a: a["chain"] < b["chain"],
    44: lambda b, a: a["classes"] < b["classes"] or a["functions"] < b["functions"],
    45: lambda b, a: a["classes"] < b["classes"],
    46: lambda b, a: bool(a["function_names"] - b["function_names"]) and a["construction_calls_in_run"] < b["construction_calls_in_run"],
    47: lambda b, a: a["globals"] < b["globals"] or a["properties"] > b["properties"],
    48: lambda b, a: a["functions"] < b["functions"] and a["inherited_classes"] > 0,
    49: lambda b, a: a["classes"] > b["classes"] and a["inherited_classes"] > b["inherited_classes"],
    50: lambda b, a: a["inherited_classes"] < b["inherited_classes"],
    51: lambda b, a: a["depth"] < b["depth"],
    52: lambda b, a: a["functions"] > b["functions"],
    53: lambda b, a: a["if"] < b["if"] and a["boolops"] > b["boolops"],
    54: lambda b, a: a["if"] < b["if"] and a["classes"] > b["classes"],
    55: lambda b, a: a["loops"] > b["loops"],
    56: lambda b, a: a["classes"] > b["classes"] and a["if"] < b["if"],
    57: lambda b, a: a["asserts"] > b["asserts"],
    58: lambda b, a: a["assignments"] < b["assignments"] and a["returns"] + a["breaks"] > b["returns"] + b["breaks"],
    59: lambda b, a: a["loops"] < b["loops"] and a["comprehensions"] > b["comprehensions"],
    60: lambda b, a: a["if"] < b["if"] and a["dicts"] > b["dicts"],
    61: lambda b, a: a["if"] < b["if"] and a["functions"] + a["lambdas"] > b["functions"] + b["lambdas"],
    62: lambda b, a: a["depth"] < b["depth"] and a["raises"] >= b["raises"] > 0,
    63: lambda b, a: a["ifexp"] > b["ifexp"] and a["if"] < b["if"],
    64: lambda b, a: a["not_bool"] < b["not_bool"],
    67: lambda b, a: a["enum_classes"] > b["enum_classes"],
    68: lambda b, a: a["classes"] > b["classes"] and a["if"] < b["if"],
    69: lambda b, a: a["match"] > b["match"] and a["if"] < b["if"],
    70: lambda b, a: _reordered_boolean_operands(b["bool_operand_orders"], a["bool_operand_orders"]),
    72: lambda b, a: a["calls_in_loops"] < b["calls_in_loops"],
    73: lambda b, a: a["dicts"] > b["dicts"] and a["reassigned"] <= b["reassigned"],
    74: lambda b, a: a["dicts"] > b["dicts"] and a["depth"] < b["depth"],
    75: lambda b, a: a["constant_left_comparisons"] > b["constant_left_comparisons"],
}

SOURCE_RULES = {
    65: (lambda b, a: "?." not in b and "?." in a, "optional-chain syntax introduced"),
    66: (lambda b, a: "??" not in b and "??" in a, "null-coalescing syntax introduced"),
    71: (lambda b, a: _has_exception_reason(a) and not _has_exception_reason(b), "reason comment added to the ignored exception"),
}


def check(number, original, candidate):
    """Return (passed, explanation). passed is None when no proxy exists for the number."""
    if number in SOURCE_RULES:
        rule, explanation = SOURCE_RULES[number]
        return rule(original, candidate), explanation
    if number not in RULES:
        return None, "no structural proxy for this catalog entry"
    return RULES[number](technique_metrics(original), technique_metrics(candidate)), "catalog-specific AST structural proxy"
