#!/usr/bin/env python3
"""Call one function for every case and print what it did as JSON.

This file depends only on the standard library because it is copied next to the code
under test when the checks run in a sandbox.

A case is a list of positional arguments, {"args": [...], "kwargs": {...}}, or (from an
inputs module) a zero-argument callable that returns either form. Cases are deep-copied
before each call so that each call sees fresh arguments.
"""

import argparse
import asyncio
import contextlib
import copy
import enum
import importlib.util
import inspect
import io
import json
import math
from pathlib import Path
import sys


def canonical(value, active=frozenset()):
    """Convert a value into JSON that two runs can compare exactly.

    Types stay distinguishable (1, 1.0 and True differ; tuples differ from lists), and
    containers record their contents. Dict keys are compared as a set, as == does.
    """
    if value is None or isinstance(value, (bool, str, int)) and not isinstance(value, enum.Enum):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else {"$float": repr(value)}
    if id(value) in active:
        return {"$cycle": type(value).__qualname__}
    inner = active | {id(value)}
    if isinstance(value, enum.Enum):
        return {"$enum": f"{type(value).__qualname__}.{value.name}"}
    if isinstance(value, list):
        return [canonical(item, inner) for item in value]
    if isinstance(value, tuple):
        return {"$tuple": [canonical(item, inner) for item in value]}
    if isinstance(value, dict):
        if all(isinstance(key, str) and not key.startswith("$") for key in value):
            return {key: canonical(item, inner) for key, item in value.items()}
        pairs = [[canonical(key, inner), canonical(item, inner)] for key, item in value.items()]
        return {"$dict": sorted(pairs, key=lambda pair: json.dumps(pair, sort_keys=True))}
    if isinstance(value, (set, frozenset)):
        items = [canonical(item, inner) for item in value]
        return {"$" + type(value).__name__: sorted(items, key=lambda item: json.dumps(item, sort_keys=True))}
    if isinstance(value, (bytes, bytearray)):
        return {"$bytes": value.hex()}
    if isinstance(value, BaseException):
        return {"$exception": type(value).__qualname__, "message": str(value)}
    if inspect.isroutine(value) or inspect.isclass(value) or inspect.ismodule(value):
        return {"$callable": getattr(value, "__qualname__", repr(value))}
    if hasattr(value, "__dict__") and type(value).__repr__ is object.__repr__:
        return {"$object": type(value).__qualname__, "attributes": canonical(vars(value), inner)}
    return {"$repr": type(value).__qualname__, "value": repr(value)}


def arguments(case):
    if callable(case):
        case = case()
    if isinstance(case, dict) and set(case) <= {"args", "kwargs"}:
        return list(copy.deepcopy(case.get("args", []))), dict(copy.deepcopy(case.get("kwargs", {})))
    if isinstance(case, (list, tuple)):
        return list(copy.deepcopy(case)), {}
    raise TypeError("A case must be a list of arguments, {'args': [...], 'kwargs': {...}}, or a callable returning one")


async def _settle(awaitable):
    return await awaitable


def observe(function, case):
    args, kwargs = arguments(case)
    shown = canonical({"args": args, "kwargs": kwargs})
    printed = io.StringIO()
    with contextlib.redirect_stdout(printed):
        try:
            value = function(*args, **kwargs)
            if inspect.isawaitable(value):
                value = asyncio.run(_settle(value))
            result = {"return": canonical(value)}
        except Exception as error:
            result = {"raise": type(error).__qualname__, "message": str(error)}
    return {"input": shown, "result": result, "after": canonical({"args": args, "kwargs": kwargs}), "stdout": printed.getvalue()}


def load(path, name):
    path = Path(path).resolve()
    sys.path.insert(0, str(path.parent))
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--module", required=True)
    parser.add_argument("--function", required=True, help="name, or Class.method for a static or class method")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--cases", help="JSON file with a list of cases")
    source.add_argument("--inputs", help="Python file whose inputs() returns the cases")
    options = parser.parse_args()
    cases = json.loads(Path(options.cases).read_text()) if options.cases else load(options.inputs, "_refkit_inputs").inputs()
    target = load(options.module, "_refkit_target")
    function = target
    for part in options.function.split("."):
        function = getattr(function, part)
    observations = [observe(function, case) for case in cases]
    json.dump({"function": options.function, "observations": observations}, sys.stdout, ensure_ascii=False, allow_nan=False)


if __name__ == "__main__":
    main()
