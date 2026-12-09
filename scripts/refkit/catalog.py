"""Read catalog entries and the smell-to-technique table from the skill's own files."""

from functools import cache
from pathlib import Path
import re

SKILL_DIR = Path(__file__).resolve().parents[2]
_ENTRY_ROW = re.compile(r"^\| (\d+) \| ([^|]+) \|")
_FIRST_TECHNIQUE_ROW = re.compile(r"^\| (\d{2}) \S+ \| (.+?) \|$")


@cache
def entries(skill_dir=SKILL_DIR):
    """Return {number: {id, name, row, reference}} for catalog entries 1-100."""
    found = {}
    for file in sorted((Path(skill_dir) / "references").glob("*.md")):
        for line in file.read_text().splitlines():
            match = _ENTRY_ROW.match(line)
            if match:
                number = int(match[1])
                found[number] = {"id": number, "name": match[2].strip(), "row": line, "reference": file.name}
    if set(found) != set(range(1, 101)):
        raise RuntimeError("The catalog must contain exactly entries 1 through 100")
    return found


@cache
def first_techniques(skill_dir=SKILL_DIR):
    """Return {smell number: techniques to try first} from the table in SKILL.md."""
    table = {}
    for line in (Path(skill_dir) / "SKILL.md").read_text().splitlines():
        match = _FIRST_TECHNIQUE_ROW.match(line)
        if match:
            table[int(match[1])] = match[2].strip()
    return table


def name(number):
    return entries()[number]["name"]
