"""Locate the code smells (catalog 01-25) that can be found from the structure of Python code.

Smells that depend on why code changes or what a value means (09, 10, 11, 13, 15, 20,
21, 23, 24, 25) are not detected here; a person has to read the code for those.
"""

import ast
import collections
import copy
from dataclasses import dataclass, field, replace
import itertools
import re

from . import pyast

AUTOMATED = frozenset({1, 2, 3, 4, 5, 6, 7, 8, 12, 14, 16, 17, 18, 19, 22})
MANUAL = frozenset(range(1, 26)) - AUTOMATED

VAGUE_NAMES = frozenset({
    "tmp", "temp", "data", "data1", "data2", "foo", "bar", "baz", "flag", "val", "obj",
    "res", "ret", "stuff", "thing", "info", "dummy", "hoge", "fuga",
})


@dataclass(frozen=True)
class Thresholds:
    """A measured value at or above a threshold is reported."""
    function_statements: int = 20
    function_lines: int = 50
    nesting: int = 4
    parameters: int = 5
    class_methods: int = 10
    chain: int = 4
    switch_branches: int = 4
    duplicate_nodes: int = 12
    clump_size: int = 3


@dataclass(frozen=True)
class Finding:
    number: int
    line: int
    symbol: str
    measure: str
    path: str = ""
    related_lines: tuple = field(default=())


class _Scopes(ast.NodeVisitor):
    """Collect functions and classes with their qualified names."""

    def __init__(self):
        self.functions = []
        self.classes = []
        self._stack = []

    def _enter(self, node, bucket):
        qualname = ".".join([*self._stack, node.name])
        bucket.append((qualname, node))
        self._stack.append(node.name)
        self.generic_visit(node)
        self._stack.pop()

    def visit_FunctionDef(self, node):
        self._enter(node, self.functions)

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_ClassDef(self, node):
        self._enter(node, self.classes)


def _parents(tree):
    parents = {}
    for node in ast.walk(tree):
        for child in ast.iter_child_nodes(node):
            parents[child] = node
    return parents


def _body_without_docstring(function):
    body = function.body
    if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant) and isinstance(body[0].value.value, str):
        return body[1:]
    return body


def _own_nodes(function):
    """Nodes of a function, without descending into nested functions or classes."""
    stack = list(ast.iter_child_nodes(function))
    while stack:
        node = stack.pop()
        yield node
        if not isinstance(node, (*pyast.FUNCTIONS, ast.ClassDef, ast.Lambda)):
            stack.extend(ast.iter_child_nodes(node))


def _parameters(function, method):
    arguments = function.args
    names = [item.arg for item in (*arguments.posonlyargs, *arguments.args, *arguments.kwonlyargs)]
    if arguments.vararg:
        names.append("*" + arguments.vararg.arg)
    if arguments.kwarg:
        names.append("**" + arguments.kwarg.arg)
    if method and names and names[0] in ("self", "cls"):
        names = names[1:]
    return names


class _Normalize(ast.NodeTransformer):
    """Erase names and literal values so code that differs only in them compares equal."""

    def visit_Name(self, node):
        return ast.copy_location(ast.Name(id="_", ctx=node.ctx), node)

    def visit_Constant(self, node):
        return ast.copy_location(ast.Constant(value=None), node)

    def visit_arg(self, node):
        node.arg = "_"
        return node


def _shape(node):
    return ast.dump(_Normalize().visit(copy.deepcopy(node)))


def _long_functions(functions, limits):
    for qualname, node in functions:
        statements = sum(isinstance(item, ast.stmt) for item in _own_nodes(node))
        lines = node.end_lineno - node.lineno + 1
        if statements >= limits.function_statements or lines >= limits.function_lines:
            yield Finding(1, node.lineno, qualname, f"文 {statements} 個、{lines} 行")


def _duplicates(tree, parents, limits):
    groups = collections.defaultdict(list)
    for node in ast.walk(tree):
        if isinstance(node, ast.stmt) and not isinstance(node, (*pyast.FUNCTIONS, ast.ClassDef)):
            if sum(1 for _ in ast.walk(node)) >= limits.duplicate_nodes:
                groups[_shape(node)].append(node)
    repeated = {node for nodes in groups.values() if len(nodes) > 1 for node in nodes}

    def inside_repeated(node):
        parent = parents.get(node)
        while parent is not None:
            if parent in repeated:
                return True
            parent = parents.get(parent)
        return False

    for nodes in groups.values():
        if len(nodes) > 1 and not all(inside_repeated(node) for node in nodes):
            lines = tuple(sorted(node.lineno for node in nodes))
            yield Finding(2, lines[0], "", f"同じ形の文が {len(nodes)} か所（行 {', '.join(map(str, lines))}）", related_lines=lines[1:])


def _vague_names(functions):
    for qualname, node in functions:
        loop_targets = set()
        for item in _own_nodes(node):
            if isinstance(item, (ast.For, ast.AsyncFor, ast.comprehension)):
                loop_targets.update(name.id for name in ast.walk(item.target) if isinstance(name, ast.Name))
        candidates = [(argument.arg, node.lineno) for argument in (*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs)]
        candidates += [(item.id, item.lineno) for item in _own_nodes(node) if isinstance(item, ast.Name) and isinstance(item.ctx, ast.Store)]
        reported = set()
        for name, line in candidates:
            single_letter = re.fullmatch(r"[a-zA-Z]\d?", name) and name not in loop_targets
            if name in reported or name in ("self", "cls", "_"):
                continue
            if name.lower() in VAGUE_NAMES or single_letter:
                reported.add(name)
                yield Finding(3, line, qualname, f"名前 `{name}`")


def _deep_nesting(tree, functions, limits):
    for qualname, node in [("<module>", tree), *functions]:
        depth, deepest = pyast.deepest_control(node)
        if depth >= limits.nesting:
            yield Finding(4, deepest.lineno, qualname, f"入れ子 {depth} 段")


def _magic_numbers(tree, functions):
    named_constants = set()
    for scope in [tree, *(node for node in ast.walk(tree) if isinstance(node, ast.ClassDef))]:
        for statement in scope.body:
            targets = statement.targets if isinstance(statement, ast.Assign) else [statement.target] if isinstance(statement, ast.AnnAssign) else []
            if targets and all(isinstance(target, ast.Name) and target.id.isupper() for target in targets):
                named_constants.update(ast.walk(statement))
    owner = {}
    for qualname, function in functions:
        for node in _own_nodes(function):
            owner[node] = qualname
    by_scope = collections.defaultdict(list)
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and type(node.value) in (int, float) and node.value not in (0, 1) and node not in named_constants:
            by_scope[owner.get(node, "<module>")].append(node)
    for qualname, nodes in by_scope.items():
        nodes.sort(key=lambda node: (node.lineno, node.col_offset))
        listed = ", ".join(f"{node.value!r}（行 {node.lineno}）" for node in nodes)
        lines = tuple(sorted({node.lineno for node in nodes}))
        yield Finding(5, lines[0], qualname, f"説明のない数値 {len(nodes)} 個: {listed}", related_lines=lines[1:])


def _large_classes(classes, limits):
    for qualname, node in classes:
        methods = [item for item in node.body if isinstance(item, pyast.FUNCTIONS)]
        if len(methods) >= limits.class_methods:
            yield Finding(6, node.lineno, qualname, f"メソッド {len(methods)} 個")


def _long_parameter_lists(functions, classes, limits):
    methods = {id(item) for _, cls in classes for item in cls.body}
    for qualname, node in functions:
        names = _parameters(node, id(node) in methods)
        if len(names) >= limits.parameters:
            yield Finding(7, node.lineno, qualname, f"引数 {len(names)} 個（{', '.join(names)}）")


def references(source):
    """Names a source uses: loaded names, attributes, imported names and identifier-like strings."""
    tree = ast.parse(source)
    used = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
            used.add(node.id)
        elif isinstance(node, ast.Attribute):
            used.add(node.attr)
        elif isinstance(node, ast.alias):
            used.add(node.name.split(".")[-1])
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) and node.value.isidentifier():
            used.add(node.value)
    return used


def _dead_code(tree, functions, known_references, entry_points):
    for node in ast.walk(tree):
        for body_name in ("body", "orelse", "finalbody"):
            body = getattr(node, body_name, None)
            if not isinstance(body, list):
                continue
            for previous, statement in itertools.pairwise(body):
                if isinstance(previous, (ast.Return, ast.Raise, ast.Continue, ast.Break)):
                    yield Finding(8, statement.lineno, "", f"{type(previous).__name__.lower()} のあとの届かない文")
                    break
        if isinstance(node, (ast.If, ast.While)) and isinstance(node.test, ast.Constant) and not node.test.value:
            yield Finding(8, node.lineno, "", "条件が常に偽の分岐")
    referenced = references(ast.unparse(tree))
    for statement in tree.body:
        if isinstance(statement, (*pyast.FUNCTIONS, ast.ClassDef)) and statement.name not in entry_points:
            private = statement.name.startswith("_") and not statement.name.startswith("__")
            if private and statement.name not in referenced:
                yield Finding(8, statement.lineno, statement.name, "このファイルのどこからも参照されない非公開の定義")
            elif not private and known_references is not None and statement.name not in known_references | referenced:
                yield Finding(8, statement.lineno, statement.name, "調べたファイルのどこからも参照されない（外部や動的な呼び出しがないか確かめる）")
    for qualname, function in functions:
        nodes = list(ast.walk(function))
        declared = {name for node in nodes if isinstance(node, (ast.Global, ast.Nonlocal)) for name in node.names}
        loaded = {node.id for node in nodes if isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Load, ast.Del))}
        stored = {}
        for node in _own_nodes(function):
            if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
                stored.setdefault(node.id, node.lineno)
        for name, line in stored.items():
            if name not in loaded and name not in declared and name != "_":
                yield Finding(8, line, qualname, f"代入したが読まれない変数 `{name}`")


def _globals(functions):
    for qualname, function in functions:
        for node in _own_nodes(function):
            if isinstance(node, ast.Global):
                yield Finding(12, node.lineno, qualname, "global " + ", ".join(node.names))


def _data_clumps(functions, classes, limits):
    methods = {id(item) for _, cls in classes for item in cls.body}
    signatures = [(qualname, node, set(_parameters(node, id(node) in methods))) for qualname, node in functions]
    seen = set()
    for (left_name, left, left_params), (right_name, _, right_params) in itertools.combinations(signatures, 2):
        common = frozenset(left_params & right_params)
        if len(common) >= limits.clump_size and common not in seen:
            seen.add(common)
            yield Finding(14, left.lineno, left_name, f"引数 {', '.join(sorted(common))} が {left_name} と {right_name} に一緒に現れる")


def _switch_subject(test):
    if isinstance(test, ast.Compare) and len(test.ops) == 1 and isinstance(test.ops[0], (ast.Eq, ast.Is, ast.In)):
        return ast.dump(test.left)
    return None


def _switches(tree, parents, limits):
    chains = []
    for node in ast.walk(tree):
        if isinstance(node, ast.If) and not pyast.is_elif(node, parents.get(node)):
            branches, current = [], node
            while True:
                branches.append(current)
                if len(current.orelse) == 1 and isinstance(current.orelse[0], ast.If):
                    current = current.orelse[0]
                else:
                    break
            subjects = {_switch_subject(branch.test) for branch in branches}
            if len(branches) >= 2 and len(subjects) == 1 and None not in subjects:
                chains.append((subjects.pop(), node, len(branches)))
        elif isinstance(node, ast.Match):
            chains.append((ast.dump(node.subject), node, len(node.cases)))
    by_subject = collections.defaultdict(list)
    for subject, node, size in chains:
        by_subject[subject].append((node, size))
    for subject, occurrences in by_subject.items():
        lines = tuple(sorted(node.lineno for node, _ in occurrences))
        if len(occurrences) >= 2:
            yield Finding(16, lines[0], "", f"同じ値で分ける分岐が {len(occurrences)} か所（行 {', '.join(map(str, lines))}）", related_lines=lines[1:])
        elif occurrences[0][1] >= limits.switch_branches:
            yield Finding(16, lines[0], "", f"{occurrences[0][1]} 分岐の連鎖が 1 か所（繰り返しはない。60 ルックアップテーブルの候補）")


def _temporary_fields(classes):
    for qualname, node in classes:
        declared = set()
        for item in node.body:
            if isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name):
                declared.add(item.target.id)
            elif isinstance(item, ast.Assign):
                declared.update(target.id for target in item.targets if isinstance(target, ast.Name))
        assigned = collections.defaultdict(set)
        for method in (item for item in node.body if isinstance(item, pyast.FUNCTIONS)):
            for target in ast.walk(method):
                if isinstance(target, ast.Attribute) and isinstance(target.ctx, ast.Store) and isinstance(target.value, ast.Name) and target.value.id == "self":
                    assigned[target.attr].add(method.name)
        init_fields = {name for name, methods in assigned.items() if "__init__" in methods}
        for name, methods in sorted(assigned.items()):
            if name not in init_fields and name not in declared:
                yield Finding(17, node.lineno, qualname, f"self.{name} を __init__ の外（{', '.join(sorted(methods))}）でだけ設定している")
            elif name in init_fields and _reset_to_none(node, name):
                yield Finding(17, node.lineno, qualname, f"self.{name} は普段 None で、処理のあいだだけ値が入る")


def _reset_to_none(cls, name):
    """True when __init__ and at least one other method set self.<name> to None."""
    none_in = set()
    for method in (item for item in cls.body if isinstance(item, pyast.FUNCTIONS)):
        for statement in ast.walk(method):
            if isinstance(statement, ast.Assign) and isinstance(statement.value, ast.Constant) and statement.value.value is None:
                for target in statement.targets:
                    if isinstance(target, ast.Attribute) and target.attr == name and isinstance(target.value, ast.Name) and target.value.id == "self":
                        none_in.add(method.name)
    return "__init__" in none_in and len(none_in) >= 2


def _continues_chain(node, parent):
    return (
        isinstance(parent, (ast.Attribute, ast.Subscript)) and parent.value is node
        or isinstance(parent, ast.Call) and parent.func is node
    )


def _chains(tree, parents, limits):
    by_line = {}
    for node in ast.walk(tree):
        if isinstance(node, (ast.Attribute, ast.Call, ast.Subscript)) and not _continues_chain(node, parents.get(node)):
            length = pyast.attribute_chain(node)
            if length >= limits.chain and length > by_line.get(node.lineno, (0,))[0]:
                by_line[node.lineno] = (length, ast.unparse(node))
    for line, (length, text) in sorted(by_line.items()):
        shown = text if len(text) <= 60 else text[:57] + "..."
        yield Finding(18, line, "", f"{length} 段の連鎖 `{shown}`")


def _delegates(method):
    body = _body_without_docstring(method)
    if len(body) != 1 or not isinstance(body[0], (ast.Return, ast.Expr)):
        return False
    call = body[0].value
    return (
        isinstance(call, ast.Call)
        and isinstance(call.func, ast.Attribute)
        and isinstance(call.func.value, ast.Attribute)
        and isinstance(call.func.value.value, ast.Name)
        and call.func.value.value.id == "self"
    )


def _middle_men(classes):
    for qualname, node in classes:
        methods = [item for item in node.body if isinstance(item, pyast.FUNCTIONS) and item.name != "__init__"]
        delegating = [item.name for item in methods if _delegates(item)]
        if len(delegating) >= 2 and len(delegating) * 2 >= len(methods):
            yield Finding(19, node.lineno, qualname, f"{len(methods)} メソッド中 {len(delegating)} 個が別オブジェクトへ渡すだけ")


def _accessor(method):
    body = _body_without_docstring(method)
    if len(body) != 1:
        return False
    statement = body[0]
    if isinstance(statement, ast.Return):
        value = statement.value
        return isinstance(value, ast.Attribute) and isinstance(value.value, ast.Name) and value.value.id == "self"
    if isinstance(statement, ast.Assign) and len(statement.targets) == 1:
        target = statement.targets[0]
        return isinstance(target, ast.Attribute) and isinstance(target.value, ast.Name) and target.value.id == "self" and isinstance(statement.value, ast.Name)
    return False


def _data_classes(classes):
    for qualname, node in classes:
        methods = [item for item in node.body if isinstance(item, pyast.FUNCTIONS) and not (item.name.startswith("__") and item.name.endswith("__"))]
        is_dataclass = any("dataclass" in ast.unparse(decorator) for decorator in node.decorator_list)
        has_fields = is_dataclass or any(isinstance(item, pyast.FUNCTIONS) and item.name == "__init__" for item in node.body)
        if has_fields and all(_accessor(method) for method in methods) and (methods or is_dataclass):
            kind = "値と getter・setter だけ" if methods else "振る舞いのない dataclass"
            yield Finding(22, node.lineno, qualname, kind + "（値を運ぶだけの型なら対象外）")


def scan(source, path="", limits=Thresholds(), only=None, known_references=None, entry_points=("main",)):
    """Return the findings for one Python source, sorted by line.

    known_references is the set of names used across all scanned files (see references());
    when given, public module-level definitions that nothing uses are reported as dead code.
    entry_points names definitions that are called from outside by design.
    """
    tree = ast.parse(source)
    scopes = _Scopes()
    scopes.visit(tree)
    parents = _parents(tree)
    detectors = {
        1: lambda: _long_functions(scopes.functions, limits),
        2: lambda: _duplicates(tree, parents, limits),
        3: lambda: _vague_names(scopes.functions),
        4: lambda: _deep_nesting(tree, scopes.functions, limits),
        5: lambda: _magic_numbers(tree, scopes.functions),
        6: lambda: _large_classes(scopes.classes, limits),
        7: lambda: _long_parameter_lists(scopes.functions, scopes.classes, limits),
        8: lambda: _dead_code(tree, scopes.functions, known_references, set(entry_points)),
        12: lambda: _globals(scopes.functions),
        14: lambda: _data_clumps(scopes.functions, scopes.classes, limits),
        16: lambda: _switches(tree, parents, limits),
        17: lambda: _temporary_fields(scopes.classes),
        18: lambda: _chains(tree, parents, limits),
        19: lambda: _middle_men(scopes.classes),
        22: lambda: _data_classes(scopes.classes),
    }
    selected = AUTOMATED if only is None else AUTOMATED & set(only)
    findings = [replace(finding, path=path) for number in sorted(selected) for finding in detectors[number]()]
    return sorted(findings, key=lambda finding: (finding.line, finding.number))


def fixture_shape(number, source, limits=Thresholds(class_methods=6)):
    """Whether a source shows smell `number`; None when only a person can judge it."""
    if number in MANUAL:
        return None, "the smell depends on meaning or change history and needs human review"
    findings = scan(source, limits=limits, only={number}, known_references=references(source), entry_points=("main", "run"))
    found = any(finding.number == number for finding in findings)
    return found, "structural smell scanner (refkit.smells)"
