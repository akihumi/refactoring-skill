"""Compare two versions of a source file by definition.

For Python the definitions come from the AST. For JavaScript they come from a scanner that
finds top-level `function` declarations and functions assigned to `const`, `let` or `var`;
class bodies and other forms are compared as part of the module-level code.
"""

import ast
import copy
from dataclasses import dataclass, field
import fnmatch
import re

from . import pyast

MODULE = "<module>"


@dataclass(frozen=True)
class Definition:
    signature: str
    body: str
    public: bool
    line: int = field(compare=False)
    annotated: str = field(default="", compare=False)


# Python ------------------------------------------------------------------------------------


def _python_signature(node, annotations=True):
    """The call signature; without annotations unless asked, since type hints do not change calls."""
    arguments = node.args
    if not annotations:
        arguments = copy.deepcopy(arguments)
        for argument in (*arguments.posonlyargs, *arguments.args, *arguments.kwonlyargs, arguments.vararg, arguments.kwarg):
            if argument is not None:
                argument.annotation = None
    prefix = "async def " if isinstance(node, ast.AsyncFunctionDef) else "def "
    returns = " -> " + ast.unparse(node.returns) if annotations and node.returns else ""
    decorators = "".join("@" + ast.unparse(item) + " " for item in node.decorator_list)
    return f"{decorators}{prefix}{node.name}({ast.unparse(arguments)}){returns}"


def _python_definition(node, public):
    return Definition(_python_signature(node, annotations=False), ast.dump(node), public, node.lineno, _python_signature(node))


def _python_public(name):
    return not name.startswith("_") or (name.startswith("__") and name.endswith("__"))


def _python_definitions(source):
    tree = ast.parse(source)
    definitions = {}
    module_level = []
    for statement in tree.body:
        if isinstance(statement, pyast.FUNCTIONS):
            definitions[statement.name] = _python_definition(statement, _python_public(statement.name))
        elif isinstance(statement, ast.ClassDef):
            class_public = _python_public(statement.name)
            bases = ", ".join(ast.unparse(base) for base in [*statement.bases, *statement.keywords])
            class_level = []
            for item in statement.body:
                if isinstance(item, pyast.FUNCTIONS):
                    definitions[f"{statement.name}.{item.name}"] = _python_definition(item, class_public and _python_public(item.name))
                else:
                    class_level.append(ast.dump(item))
            decorators = "".join("@" + ast.unparse(item) + " " for item in statement.decorator_list)
            definitions[statement.name] = Definition(
                f"{decorators}class {statement.name}({bases})", "\n".join(class_level), class_public, statement.lineno)
        else:
            module_level.append(ast.dump(statement))
    definitions[MODULE] = Definition("", "\n".join(module_level), False, 1)
    return definitions


# JavaScript --------------------------------------------------------------------------------

_JS_FUNCTION = re.compile(
    r"^(?P<export>export\s+(?:default\s+)?)?(?:async\s+)?function\s*\*?\s*(?P<name>[A-Za-z_$][\w$]*)\s*\(", re.M)
_JS_ASSIGNED = re.compile(
    r"^(?P<export>export\s+)?(?:const|let|var)\s+(?P<name>[A-Za-z_$][\w$]*)\s*=\s*(?:async\s+)?"
    r"(?:function\b[^(]*\(|\((?=[^)]*\)\s*=>)|(?P<single>[A-Za-z_$][\w$]*)\s*=>)", re.M)
_JS_EXPORTS = re.compile(r"module\.exports\s*=\s*\{([^}]*)\}|(?:module\.)?exports\.([A-Za-z_$][\w$]*)\s*=")


def _blank_comments_and_strings(source):
    """Replace comment and string contents with spaces, keeping offsets and newlines."""
    output = list(source)
    index, length = 0, len(source)
    while index < length:
        character = source[index]
        pair = source[index:index + 2]
        if pair in ("//", "/*"):
            end = source.find("\n", index) if pair == "//" else source.find("*/", index + 2)
            end = length if end == -1 else end + (0 if pair == "//" else 2)
        elif character in "'\"`":
            end = index + 1
            while end < length and source[end] != character:
                end += 2 if source[end] == "\\" else 1
            end = min(end + 1, length)
            for position in range(index + 1, end - 1):
                if output[position] != "\n":
                    output[position] = " "
            index = end
            continue
        else:
            index += 1
            continue
        for position in range(index, end):
            if output[position] != "\n":
                output[position] = " "
        index = end
    return "".join(output)


def _matching(blanked, start, opening, closing):
    depth = 0
    for position in range(start, len(blanked)):
        if blanked[position] == opening:
            depth += 1
        elif blanked[position] == closing:
            depth -= 1
            if depth == 0:
                return position
    raise ValueError(f"Unbalanced {opening}{closing} starting at offset {start}")


def _js_extent(blanked, start):
    """Return (parameters_end, definition_end) for a function whose parameter list starts at start."""
    if blanked[start] == "(":
        parameters_end = _matching(blanked, start, "(", ")")
    else:
        parameters_end = start + re.match(r"[A-Za-z_$][\w$]*", blanked[start:]).end() - 1
    rest = parameters_end + 1
    brace = re.compile(r"\s*(?:=>\s*)?\{").match(blanked, rest)
    if brace:
        end = _matching(blanked, brace.end() - 1, "{", "}")
    else:
        semicolon = blanked.find(";", rest)
        newline = blanked.find("\n", rest)
        end = min(value for value in (semicolon, newline, len(blanked) - 1) if value != -1)
    return parameters_end, end


def _normalize_js(text):
    return re.sub(r"\s+", " ", text).strip()


def _javascript_definitions(source):
    blanked = _blank_comments_and_strings(source)
    exported = set()
    for match in _JS_EXPORTS.finditer(blanked):
        if match[1] is not None:
            exported.update(part.split(":")[0].strip() for part in match[1].split(",") if part.strip())
        else:
            exported.add(match[2])
    spans = []
    for pattern in (_JS_FUNCTION, _JS_ASSIGNED):
        for match in pattern.finditer(blanked):
            single = match.groupdict().get("single")
            parameters_start = match.start("single") if single else match.end() - 1
            parameters_end, end = _js_extent(blanked, parameters_start)
            spans.append((match.start(), end, match["name"], parameters_start, parameters_end, bool(match["export"])))
    spans.sort()
    definitions = {}
    module_level, cursor = [], 0
    for start, end, name, parameters_start, parameters_end, export in spans:
        if start < cursor:
            continue
        module_level.append(blanked[cursor:start])
        signature = _normalize_js(source[start:parameters_end + 1])
        public = export or name in exported or not exported
        definitions[name] = Definition(
            signature, _normalize_js(_blank_comments_only(source[start:end + 1])), public, source.count("\n", 0, start) + 1)
        cursor = end + 1
    module_level.append(blanked[cursor:])
    definitions[MODULE] = Definition("", _normalize_js("".join(module_level)), False, 1)
    return definitions


def _blank_comments_only(text):
    return re.sub(r"/\*.*?\*/|//[^\n]*", " ", text, flags=re.S)


# Diff --------------------------------------------------------------------------------------


def definitions(source, language):
    return _python_definitions(source) if language == "python" else _javascript_definitions(source)


def language_of(path):
    return "python" if str(path).endswith(".py") else "javascript"


def _in_scope(name, scope):
    return any(fnmatch.fnmatchcase(name, pattern) or name.startswith(pattern + ".") for pattern in scope)


def diff(original, candidate, language, scope=None):
    """Describe what changed between two versions of one file.

    scope lists the definitions the change was asked to touch (fnmatch patterns; a class name
    covers its methods). When given, changes to other existing definitions are reported as
    out of scope. New definitions are allowed because extracting functions adds them.
    """
    before, after = definitions(original, language), definitions(candidate, language)
    public_before = {name: item for name, item in before.items() if item.public}
    public_after = {name: item for name, item in after.items() if item.public}
    signature_changes = [
        {"name": name, "before": public_before[name].signature, "after": public_after[name].signature}
        for name in sorted(public_before.keys() & public_after.keys())
        if public_before[name].signature != public_after[name].signature
    ]
    annotation_changes = [
        {"name": name, "before": public_before[name].annotated, "after": public_after[name].annotated}
        for name in sorted(public_before.keys() & public_after.keys())
        if public_before[name].annotated != public_after[name].annotated and public_before[name].signature == public_after[name].signature
    ]
    removed_public = sorted(public_before.keys() - public_after.keys())
    changed = sorted(name for name in before.keys() & after.keys() if before[name] != after[name] and name != MODULE)
    removed = sorted(before.keys() - after.keys())
    added = sorted(after.keys() - before.keys())
    result = {
        "language": language,
        "identical_text": original == candidate,
        "identical_structure": all(before.get(name) == after.get(name) for name in before.keys() | after.keys()),
        "signature_changes": signature_changes,
        "annotation_changes": annotation_changes,
        "removed_public": removed_public,
        "changed": changed,
        "removed": removed,
        "added": added,
        "module_level_changed": before[MODULE] != after[MODULE],
        "out_of_scope": None,
    }
    if scope:
        result["out_of_scope"] = [name for name in [*changed, *removed] if not _in_scope(name, scope)]
    return result


def problems(result):
    """Reasons, as sentences, why a diff breaks the rules of the skill."""
    reasons = []
    if result["identical_text"]:
        reasons.append("The candidate is the original source unchanged")
    if result["signature_changes"]:
        reasons.append("Public signatures changed: " + ", ".join(item["name"] for item in result["signature_changes"]))
    if result["removed_public"]:
        reasons.append("Public definitions were removed: " + ", ".join(result["removed_public"]))
    if result["out_of_scope"]:
        reasons.append("Definitions outside the requested scope changed: " + ", ".join(result["out_of_scope"]))
    return reasons
