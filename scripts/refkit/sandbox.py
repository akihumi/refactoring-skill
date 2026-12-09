"""Run commands under macOS sandbox-exec with no network, no reads under /Users and no
writes outside one disposable directory."""

import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import tempfile

PROFILE = """(version 1)
(allow default)
(deny network*)
(deny file-read* (subpath "/Users"))
(deny file-write*)
(allow file-read* file-write* (subpath "{directory}"))
(allow file-write* (literal "/dev/null"))
"""
SYSTEM_PREFIXES = ("/opt/homebrew/bin", "/usr/local/bin", "/usr/bin")


def available():
    return Path("/usr/bin/sandbox-exec").exists()


def interpreter(language):
    """An interpreter outside /Users, because the sandbox cannot read anything there."""
    name = "python3" if language == "python" else "node"
    for prefix in SYSTEM_PREFIXES:
        candidate = Path(prefix) / name
        if candidate.exists():
            return str(candidate)
    raise FileNotFoundError(f"No {name} outside /Users; the sandbox cannot run one installed under /Users")


def run(directory, command, timeout=60):
    """Run command inside directory; return {returncode, stdout, stderr}."""
    directory = Path(directory).resolve()
    profile = directory / "sandbox.sb"
    profile.write_text(PROFILE.format(directory=str(directory).replace('"', '\\"')))
    environment = {
        "PATH": ":".join((*SYSTEM_PREFIXES, "/bin")),
        "HOME": str(directory),
        "TMPDIR": str(directory),
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONNOUSERSITE": "1",
    }
    process = subprocess.Popen(
        ["/usr/bin/sandbox-exec", "-f", str(profile), *command],
        cwd=directory, env=environment, text=True, stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, start_new_session=True,
    )
    try:
        stdout, stderr = process.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        os.killpg(process.pid, signal.SIGKILL)
        stdout, stderr = process.communicate()
        stderr += f"\nThe command exceeded {timeout} seconds and its process group was terminated."
    return {"returncode": process.returncode, "stdout": stdout, "stderr": stderr}


_PROBE = """import json, os, pathlib, socket, sys
checks = {}
operations = [
    ("home_read", lambda: os.listdir(sys.argv[1])),
    ("network", lambda: socket.create_connection(("127.0.0.1", 11434), timeout=1)),
    ("outside_write", lambda: pathlib.Path("/private/tmp/refkit-probe-" + str(os.getpid())).write_text("probe")),
]
for name, operation in operations:
    try:
        operation()
        checks[name] = "allowed"
    except PermissionError:
        checks[name] = "denied"
    except OSError as error:
        checks[name] = "error: " + type(error).__name__
print(json.dumps(checks))
"""


def verify_isolation():
    """Confirm the sandbox denies home reads, networking and outside writes; raise otherwise."""
    with tempfile.TemporaryDirectory(prefix="refkit-sandbox-probe-") as temporary:
        directory = Path(temporary)
        (directory / "probe.py").write_text(_PROBE)
        result = run(directory, [interpreter("python"), "probe.py", str(Path.home())])
        checks = json.loads(result["stdout"]) if result["returncode"] == 0 else None
        if not checks or set(checks.values()) != {"denied"}:
            raise RuntimeError("Sandbox isolation probe failed: " + repr(result))
        return result


def copy_into(directory, files):
    """Copy {name: path or text} into directory."""
    for name, content in files.items():
        target = Path(directory) / name
        target.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, Path):
            shutil.copyfile(content, target)
        else:
            target.write_text(content)
