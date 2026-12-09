"""Structural metrics shared by the smell scanner, the technique proxies and the evaluations."""

import ast
import collections
import re

CONTROL = (ast.If, ast.For, ast.AsyncFor, ast.While, ast.Try, ast.TryStar, ast.With, ast.AsyncWith, ast.Match)
FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)


def is_elif(node, parent):
    """True for an `elif`, which Python stores as the only statement of the parent's else."""
    return isinstance(node, ast.If) and isinstance(parent, ast.If) and parent.orelse == [node]


def deepest_control(node):
    """Return (depth, node) of the most deeply nested control statement below node.

    `elif` does not add a level, and nested functions and classes start again from zero
    because they are measured on their own.
    """
    best = (0, None)

    def visit(current, depth, parent):
        nonlocal best
        if isinstance(current, CONTROL) and not is_elif(current, parent):
            depth += 1
            if depth > best[0]:
                best = (depth, current)
        for child in ast.iter_child_nodes(current):
            if not isinstance(child, (*FUNCTIONS, ast.ClassDef)):
                visit(child, depth, current)

    for child in ast.iter_child_nodes(node):
        if not isinstance(child, (*FUNCTIONS, ast.ClassDef)):
            visit(child, 0, node)
    return best


def max_control_depth(source):
    tree = ast.parse(source)
    scopes = [tree, *(node for node in ast.walk(tree) if isinstance(node, FUNCTIONS))]
    return max(deepest_control(scope)[0] for scope in scopes)


def metrics(source, filename):
    """Size and nesting figures used to see whether a refactoring made code shallower."""
    lines = source.splitlines()
    result = {"lines": len(lines)}
    if filename.endswith(".py"):
        tree = ast.parse(source)
        result["max_control_depth"] = max_control_depth(source)
        result["branch_nodes"] = sum(isinstance(node, (*CONTROL, ast.IfExp)) for node in ast.walk(tree))
        result["functions"] = sum(isinstance(node, FUNCTIONS) for node in ast.walk(tree))
    else:
        result["if_tokens"] = len(re.findall(r"\bif\s*\(", source))
        result["max_indent_spaces"] = max((len(line) - len(line.lstrip()) for line in lines if line.strip()), default=0)
    return result


def attribute_chain(node):
    """Number of `.name` links in a chain such as a.b().c.d(), following calls and subscripts."""
    length = 0
    while True:
        if isinstance(node, ast.Attribute):
            length += 1
            node = node.value
        elif isinstance(node, (ast.Call, ast.Subscript)):
            node = node.func if isinstance(node, ast.Call) else node.value
        else:
            return length


def technique_metrics(source):
    """Counts compared before and after a technique to see whether its shape appeared."""
    tree = ast.parse(source)
    nodes = list(ast.walk(tree))

    def count(kind):
        return sum(isinstance(node, kind) for node in nodes)

    functions = [node for node in nodes if isinstance(node, FUNCTIONS)]
    classes = [node for node in nodes if isinstance(node, ast.ClassDef)]
    stored = [node.id for node in nodes if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store)]
    ownership = {node.name: [item.name for item in node.body if isinstance(item, FUNCTIONS)] for node in classes}
    class_names = {node.name for node in classes}
    run = next((node for node in functions if node.name == "run"), None)
    run_nodes = list(ast.walk(run)) if run else []

    def decorated_property(function):
        return any(isinstance(item, ast.Name) and item.id == "property" for item in function.decorator_list)

    def enum_class(node):
        return any(isinstance(base, ast.Name) and base.id in ("Enum", "IntEnum", "StrEnum") for base in node.bases)

    return {
        "tree": tree,
        "functions": len(functions),
        "classes": len(classes),
        "function_names": {node.name for node in functions},
        "module_functions": sum(isinstance(node, FUNCTIONS) for node in tree.body),
        "max_params": max([0, *(len(node.args.args) for node in functions)]),
        "if": count(ast.If),
        "ifexp": count(ast.IfExp),
        "loops": count((ast.For, ast.AsyncFor, ast.While)),
        "assignments": len(stored),
        "reassigned": sum(times > 1 for times in collections.Counter(stored).values()),
        "names": {node.id for node in nodes if isinstance(node, ast.Name)},
        "chain": max([0, *(attribute_chain(node) for node in nodes if isinstance(node, ast.Attribute))]),
        "dicts": count(ast.Dict),
        "comprehensions": count((ast.ListComp, ast.GeneratorExp, ast.DictComp, ast.SetComp)),
        "boolops": count(ast.BoolOp),
        "asserts": count(ast.Assert),
        "returns": count(ast.Return),
        "breaks": count(ast.Break),
        "match": count(ast.Match),
        "lambdas": count(ast.Lambda),
        "raises": count(ast.Raise),
        "nodes": len(nodes),
        "depth": max_control_depth(source),
        "ownership": ownership,
        "inherited_classes": sum(bool(node.bases) for node in classes),
        "enum_classes": sum(enum_class(node) for node in classes),
        "properties": sum(decorated_property(node) for node in functions),
        "globals": sum(isinstance(node, (ast.Assign, ast.AnnAssign)) for node in tree.body),
        "not_bool": sum(isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not) and isinstance(node.operand, ast.BoolOp) for node in nodes),
        "max_method_count": max([0, *(len(methods) for methods in ownership.values())]),
        "constant_left_comparisons": sum(isinstance(node, ast.Compare) and isinstance(node.left, ast.Constant) for node in nodes),
        "construction_calls_in_run": sum(isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in class_names for node in run_nodes),
        "calls_in_loops": sum(sum(isinstance(child, ast.Call) for child in ast.walk(node)) for node in nodes if isinstance(node, (ast.For, ast.While))),
        "bool_operand_orders": [[ast.dump(value) for value in node.values] for node in nodes if isinstance(node, ast.BoolOp)],
    }
