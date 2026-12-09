"""Record what a function does for fixed inputs, and compare two recordings.

An observation holds the canonical input, the return value or raised exception, the
arguments after the call (to catch mutation) and what the call printed.
"""

import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from . import api, sandbox

RUNNERS = Path(__file__).resolve().parent / "runners"
GOLDEN_FORMAT = "refkit-golden/1"
COMPARED_FIELDS = ("result", "after", "stdout")


def _suffix(language):
    return ".py" if language == "python" else ".js"


def _local_interpreter(language):
    if language == "python":
        return sys.executable
    node = shutil.which("node")
    if not node:
        raise FileNotFoundError("node is not on PATH")
    return node


def observe(module, function, *, cases=None, inputs=None, support=(), sandboxed=False, timeout=60):
    """Run `function` from `module` for every case.

    cases is a list of cases or a JSON file holding one; inputs is a module (same language
    as `module`) whose inputs() returns the cases. support lists files the module needs next
    to it when sandboxed. Returns {returncode, stderr, observations}; observations is None
    when the run failed.
    """
    if (cases is None) == (inputs is None):
        raise ValueError("Give exactly one of cases or inputs")
    module = Path(module).resolve()
    language = api.language_of(module)
    runner = RUNNERS / ("observe" + _suffix(language))
    with tempfile.TemporaryDirectory(prefix="refkit-observe-") as temporary:
        work = Path(temporary)
        if cases is not None and not isinstance(cases, (str, Path)):
            (work / "cases.json").write_text(json.dumps(cases, ensure_ascii=False))
            cases = work / "cases.json"
        if sandboxed:
            files = {module.name: module, "_refkit_observe" + runner.suffix: runner}
            files.update({Path(item).name: Path(item) for item in support})
            arguments = ["--module", module.name, "--function", function]
            if inputs is not None:
                files["_refkit_inputs" + Path(inputs).suffix] = Path(inputs)
                arguments += ["--inputs", "_refkit_inputs" + Path(inputs).suffix]
            else:
                if Path(cases).resolve() != (work / "cases.json").resolve():
                    files["cases.json"] = Path(cases)
                arguments += ["--cases", "cases.json"]
            sandbox.copy_into(work, files)
            run = sandbox.run(work, [sandbox.interpreter(language), "_refkit_observe" + runner.suffix, *arguments], timeout)
        else:
            arguments = ["--module", str(module), "--function", function]
            arguments += ["--inputs", str(Path(inputs).resolve())] if inputs is not None else ["--cases", str(Path(cases).resolve())]
            try:
                process = subprocess.run(
                    [_local_interpreter(language), str(runner), *arguments],
                    cwd=module.parent, capture_output=True, text=True, timeout=timeout)
                run = {"returncode": process.returncode, "stdout": process.stdout, "stderr": process.stderr}
            except subprocess.TimeoutExpired as error:
                run = {"returncode": None, "stdout": "", "stderr": f"Timed out after {timeout} seconds\n{error.stderr or ''}"}
    observations = None
    if run["returncode"] == 0:
        try:
            observations = json.loads(run["stdout"])["observations"]
        except (ValueError, KeyError):
            pass
    return {"returncode": run["returncode"], "stderr": run["stderr"][-4000:], "observations": observations}


def _key(observation):
    return json.dumps({field: observation[field] for field in COMPARED_FIELDS}, sort_keys=True, ensure_ascii=False)


def summarize(observations):
    results = [observation["result"] for observation in observations]
    return {
        "cases": len(observations),
        "returns": sum("return" in result for result in results),
        "raises": sum("raise" in result for result in results),
        "distinct_outcomes": len({json.dumps(result, sort_keys=True) for result in results}),
    }


def differences(expected, actual, limit=3):
    """Count cases whose result, mutated arguments or printed output differ."""
    mismatches = []
    for index in range(max(len(expected), len(actual))):
        left = expected[index] if index < len(expected) else None
        right = actual[index] if index < len(actual) else None
        if left is None or right is None or _key(left) != _key(right):
            fields = [field for field in COMPARED_FIELDS if not left or not right or left[field] != right[field]]
            mismatches.append({
                "index": index,
                "input": (left or right)["input"],
                "expected": left and {field: left[field] for field in fields},
                "actual": right and {field: right[field] for field in fields},
            })
    return {"cases": max(len(expected), len(actual)), "mismatches": len(mismatches), "examples": mismatches[:limit]}


def compare(original, candidate, function, **options):
    """Observe both versions with the same cases and report where they differ."""
    left = observe(original, function, **options)
    right = observe(candidate, function, **options)
    result = {
        "original_run": {key: left[key] for key in ("returncode", "stderr")},
        "candidate_run": {key: right[key] for key in ("returncode", "stderr")},
    }
    if left["observations"] is None:
        return {**result, "ok": False, "error": "The original version could not be observed"}
    result["original_summary"] = summarize(left["observations"])
    if right["observations"] is None:
        return {**result, "ok": False, "error": "The candidate version could not be observed", "cases": len(left["observations"]), "mismatches": None}
    result.update(differences(left["observations"], right["observations"]))
    result["ok"] = result["mismatches"] == 0
    return result


def file_digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def record(module, function, *, cases=None, inputs=None, **options):
    """Observe module now and return a golden-master document to save."""
    source = Path(inputs if inputs is not None else cases).resolve()
    run = observe(module, function, cases=None if inputs is not None else source, inputs=inputs, **options)
    if run["observations"] is None:
        raise RuntimeError("Could not observe the function:\n" + run["stderr"])
    return {
        "format": GOLDEN_FORMAT,
        "module": str(Path(module).resolve()),
        "function": function,
        "source": {"kind": "inputs" if inputs is not None else "cases", "path": str(source), "sha256": file_digest(source)},
        "summary": summarize(run["observations"]),
        "observations": run["observations"],
    }


def verify(golden, module=None, **options):
    """Observe module (default: the recorded one) and compare it with a golden master."""
    if golden.get("format") != GOLDEN_FORMAT:
        raise ValueError(f"Not a {GOLDEN_FORMAT} document")
    source = golden["source"]
    if file_digest(source["path"]) != source["sha256"]:
        raise ValueError(f"{source['path']} changed after recording; record the golden master again")
    selector = {"inputs": source["path"]} if source["kind"] == "inputs" else {"cases": source["path"]}
    run = observe(module or golden["module"], golden["function"], **selector, **options)
    if run["observations"] is None:
        return {"ok": False, "error": "The function could not be observed", "stderr": run["stderr"]}
    result = differences(golden["observations"], run["observations"])
    result["ok"] = result["mismatches"] == 0
    return result
