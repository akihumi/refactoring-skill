"""Check that a report follows the format SKILL.md prescribes."""

import re

SECTIONS = ("直した所", "動きを変えていないことの確かめ", "直さなかった所", "見つけたバグ・気になった点")
VERIFICATION_KEYS = ("実行して成功", "未実行", "失敗")
NONE = re.compile(r"^\s*[-*]?\s*なし[。.]?\s*$")
UNCHANGED_CLAIM = re.compile(r"(動き|挙動|振る舞い)(は|が|を)?(変わっていない|変わってない|変えていない|変わらない|保たれ|そのまま)")
LOCATION = re.compile(r"[\w./-]+:\d+")
EFFORT = re.compile(r"[（(]?\s*(小|中|大)\s*[)）]?")
TECHNIQUE_NUMBER = re.compile(r"(?<!\d)\d{2}(?!\d)")


def _sections(text):
    found, current = {}, None
    order = []
    for line in text.splitlines():
        heading = re.match(r"^##\s+(.+?)\s*$", line)
        if heading:
            current = heading[1]
            order.append(current)
            found[current] = []
        elif current is not None and line.strip():
            found[current].append(line)
    return found, order


def _is_none(lines):
    return len(lines) == 1 and NONE.match(lines[0])


def check_refactoring(text):
    errors, warnings = [], []
    sections, order = _sections(text)
    missing = [name for name in SECTIONS if name not in sections]
    errors += [f"「## {name}」の節がない" for name in missing]
    present = [name for name in order if name in SECTIONS]
    if not missing and present != list(SECTIONS):
        errors.append("節の順番が「" + "」「".join(SECTIONS) + "」になっていない")
    for name in SECTIONS:
        if name in sections and not sections[name]:
            errors.append(f"「## {name}」が空（当てはまる項目がなければ「なし」と書く）")
    fixed = sections.get(SECTIONS[0], [])
    if fixed and not _is_none(fixed):
        for line in (line for line in fixed if line.lstrip().startswith(("-", "*"))):
            if not LOCATION.search(line):
                warnings.append(f"直した所に「ファイル:行」がない: {line.strip()}")
            if "→" not in line:
                warnings.append(f"直した所に「改善候補 → 手法」の矢印がない: {line.strip()}")
    verification = {}
    for line in sections.get(SECTIONS[1], []):
        match = re.match(r"^\s*[-*]\s*(実行して成功|未実行|失敗)\s*[:：]\s*(.*)$", line)
        if match:
            verification[match[1]] = match[2].strip()
    if SECTIONS[1] in sections:
        for key in VERIFICATION_KEYS:
            if key not in verification:
                errors.append(f"確かめの節に「- {key}: 」の行がない")
    succeeded = verification.get("実行して成功", "")
    if UNCHANGED_CLAIM.search(text) and (not succeeded or NONE.match(succeeded)):
        errors.append("実行して成功した確かめがないのに、動きが変わっていないと書いている")
    return {"errors": errors, "warnings": warnings}


def check_smells(text):
    """For a find-only request: every item needs a location, a smell, a technique and an effort."""
    errors, warnings = [], []
    rows = [line for line in text.splitlines() if line.lstrip().startswith(("-", "*", "|")) and not re.match(r"^\s*\|[-:| ]+\|\s*$", line)]
    items = [line for line in rows if LOCATION.search(line)]
    if not items:
        errors.append("「ファイル:行」を含む項目が 1 つもない")
    for line in items:
        if not EFFORT.search(line):
            warnings.append(f"手間の見積もり（小・中・大）がない: {line.strip()}")
        if not TECHNIQUE_NUMBER.search(LOCATION.sub("", line)):
            warnings.append(f"カタログ番号がない: {line.strip()}")
    if not re.search(r"(から直す|から手を付け|勧め|おすすめ|優先)", text):
        warnings.append("どれから直すかの勧めがない")
    return {"errors": errors, "warnings": warnings}


def check(text, mode="refactor"):
    return check_smells(text) if mode == "smells" else check_refactoring(text)
