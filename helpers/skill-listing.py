#!/usr/bin/env python3
"""Keep skills outside helpers/skill-listing.json out of every provider's skill listing.

Usage:
  python3 helpers/skill-listing.py check   # exit 1 when the tree disagrees with the allowlist
  python3 helpers/skill-listing.py apply   # write or remove the two markers

A hidden skill carries two markers, both derived from the allowlist:
  - `disable-model-invocation: true` in its SKILL.md frontmatter (Claude Code, opencode)
  - `agents/openai.yaml` beside it, denying implicit invocation (Codex)
The file stays where it is, so a load by path keeps working.

Skills under skills/third-party/ are never touched: their trees are pinned by hash (ADR-0047).
"""

import json
import os
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
ALLOWLIST_FILE = Path(__file__).resolve().with_suffix(".json")

FLAG_KEY = "disable-model-invocation"
FLAG_LINE = FLAG_KEY + ": true"
SIDECAR = Path("agents") / "openai.yaml"
SIDECAR_TEXT = "policy:\n  allow_implicit_invocation: false\n"
VENDORED_CATEGORY = "third-party"

_NAME = r"`[a-z0-9-]+`(?:\s*\([^()`]*\))?"
_NAMES = _NAME + r"(?:\s*(?:,\s*(?:and\b|or\b)?|and\b|or\b|[+&/])\s*(?:the\s+)?" + _NAME + r")*"
# Each pattern captures a whole clause; every backticked name inside it is a reference.
NAME_CLAUSES = (
    re.compile(r"(" + _NAMES + r")\s+skills?\b"),
    re.compile(r"\bskills?\s+(" + _NAMES + r")"),
    re.compile(r"\b[Ll]oad\s+(?:the\s+)?(" + _NAMES + r")"),
)
BACKTICKED = re.compile(r"`([a-z0-9-]+)`")
SKILL_FIELD = re.compile(r"\bskill:\s*[\"'`]?([a-z0-9-]+)")
# A name may stand alone only where the same file has already loaded the skill by path. The note
# exempts the name it is written against and no other name on the line.
LOADED_AFTER = re.compile(r"(?:\s+skills?)?[\s,(]*(?:already\s+)?(?:loaded above|already[- ]loaded)")
LOADED_BEFORE = re.compile(r"already[- ]loaded\s+(?:the\s+)?$")
PATH_REFERENCE = re.compile(r"\.dev-team-agents/skills/([a-z0-9-]+)/([a-z0-9-]+)/")


def load_allowlist():
    data = json.loads(ALLOWLIST_FILE.read_text(encoding="utf-8"))
    return (
        set(data["skill_tool"]) | set(data["always_loaded"]) | set(data["user_invocable"]),
        set(data["unreferenced"]),
    )


def skill_dirs(root):
    """{name: skill directory} for every skill in the tree, vendored ones included."""
    skills = root / "skills"
    found = sorted(list(skills.glob("*/SKILL.md")) + list(skills.glob("*/*/SKILL.md")))
    return {path.parent.name: path.parent for path in found}


def is_vendored(directory):
    return directory.parent.name == VENDORED_CATEGORY


def hidden_skills(root, allowed):
    return {name for name, d in skill_dirs(root).items() if not is_vendored(d) and name not in allowed}


def split_frontmatter(text):
    """(frontmatter lines, index of the closing `---` line, all lines), or None."""
    lines = text.splitlines(keepends=True)
    if not lines or lines[0].rstrip("\r\n") != "---":
        return None
    for index in range(1, len(lines)):
        if lines[index].rstrip("\r\n") == "---":
            return lines[1:index], index, lines
    return None


def with_flag(text, hidden):
    parsed = split_frontmatter(text)
    if parsed is None:
        raise ValueError("no frontmatter")
    body, closing, lines = parsed
    kept = [line for line in body if not line.startswith(FLAG_KEY + ":")]
    if hidden:
        kept.append(FLAG_LINE + "\n")
    return "".join([lines[0]] + kept + lines[closing:])


def _read(path):
    with open(path, encoding="utf-8", newline="") as handle:
        return handle.read()


def _write(path, text):
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="") as handle:
        handle.write(text)
    os.replace(tmp, path)


def apply(root, allowed):
    hidden = hidden_skills(root, allowed)
    for name, directory in skill_dirs(root).items():
        if is_vendored(directory):
            continue
        skill_md = directory / "SKILL.md"
        before = _read(skill_md)
        after = with_flag(before, name in hidden)
        if after != before:
            _write(skill_md, after)
        sidecar = directory / SIDECAR
        if name in hidden:
            if not sidecar.is_file() or _read(sidecar) != SIDECAR_TEXT:
                sidecar.parent.mkdir(exist_ok=True)
                _write(sidecar, SIDECAR_TEXT)
        elif sidecar.is_file() and _read(sidecar) == SIDECAR_TEXT:
            sidecar.unlink()
            if not any(sidecar.parent.iterdir()):
                sidecar.parent.rmdir()


def bare_names(line):
    """Names the line uses to reference a skill without saying it is already loaded."""
    found = {m.group(1) for m in SKILL_FIELD.finditer(line)}
    for pattern in NAME_CLAUSES:
        for clause in pattern.finditer(line):
            for name in BACKTICKED.finditer(line, clause.start(1), clause.end(1)):
                if LOADED_AFTER.match(line, name.end()) or LOADED_BEFORE.search(line, 0, name.start()):
                    continue
                found.add(name.group(1))
    return found


def check(root, allowed, unreferenced):
    errors = []
    dirs = skill_dirs(root)
    hidden = hidden_skills(root, allowed)
    for name in sorted((allowed | unreferenced) - set(dirs)):
        errors.append(f"helpers/skill-listing.json names `{name}`, which is not a skill")
    for name, directory in dirs.items():
        if is_vendored(directory):
            continue
        rel = directory.relative_to(root).as_posix()
        text = _read(directory / "SKILL.md")
        sidecar = directory / SIDECAR
        has_sidecar = sidecar.is_file() and _read(sidecar) == SIDECAR_TEXT
        if split_frontmatter(text) is None:
            errors.append(f"{rel}/SKILL.md: no frontmatter")
        elif with_flag(text, name in hidden) != text:
            want = "must carry" if name in hidden else "must not carry"
            errors.append(f"{rel}/SKILL.md: {want} `{FLAG_LINE}` (run helpers/skill-listing.py apply)")
        if has_sidecar != (name in hidden):
            want = "must have" if name in hidden else "must not have"
            errors.append(f"{rel}: {want} {SIDECAR.as_posix()} (run helpers/skill-listing.py apply)")

    reachable = set()
    sources = [p for top in ("agents", "commands", "skills", "templates") for p in sorted((root / top).rglob("*.md"))]
    for path in sources:
        rel = path.relative_to(root)
        if rel.parts[:2] == ("skills", VENDORED_CATEGORY):
            continue
        text = path.read_text(encoding="utf-8")
        own = rel.parts[2] if rel.parts[0] == "skills" and len(rel.parts) > 3 else None
        here = set()
        for category, name in PATH_REFERENCE.findall(text):
            if name in dirs and dirs[name].parent.name == category:
                here.add(name)
            elif name in dirs:
                errors.append(f"{rel.as_posix()}: path to `{name}` names category `{category}`")
        reachable |= here - {own}
        if rel.parts[0] not in ("agents", "commands"):
            continue
        for number, line in enumerate(text.splitlines(), 1):
            named = bare_names(line)
            on_line = {name for _, name in PATH_REFERENCE.findall(line)}
            for name in sorted((named & hidden) - on_line):
                errors.append(
                    f"{rel.as_posix()}:{number}: `{name}` is hidden from the skill listing; "
                    f"reference it as .dev-team-agents/skills/{dirs[name].parent.name}/{name}/SKILL.md"
                )
    for name in sorted(hidden - reachable - unreferenced):
        errors.append(f"`{name}` is hidden and no agent, command, skill or template names its path")
    return errors


def main(argv):
    if argv[1:] not in (["check"], ["apply"]):
        print(__doc__, file=sys.stderr)
        return 2
    allowed, unreferenced = load_allowlist()
    if argv[1] == "apply":
        apply(REPO_ROOT, allowed)
    errors = check(REPO_ROOT, allowed, unreferenced)
    for error in errors:
        print(f"  · {error}")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
