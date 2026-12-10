#!/usr/bin/env python3
"""Record the content digest of every bundled Skill folder each release tag shipped.

`museoncli setup` writes an install record into each Skill folder it installs, so it
can tell a user's edits from its own copy. Folders installed by releases older than
that record have none; a folder whose content matches one of these released digests
is unedited and may be replaced, anything else is kept as the user's.

Run from a full clone with tags (`git fetch --tags`):

    uv run python scripts/gen_skill_release_digests.py
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "museoncli" / "skill_release_digests.json"
IGNORED_NAMES = {"__pycache__", ".DS_Store", ".museon-skill.json"}


def _git(*args: str) -> bytes:
    return subprocess.run(
        ["git", *args], cwd=ROOT, check=True, capture_output=True
    ).stdout


def _tags() -> list[str]:
    tags = _git("tag", "--list", "v*").decode().split()
    return sorted(
        (tag for tag in tags if re.fullmatch(r"v\d+\.\d+\.\d+", tag)),
        key=lambda tag: tuple(int(part) for part in tag[1:].split(".")),
    )


def _skill_digest(tag: str, skill: str) -> str | None:
    """The same digest as museoncli.setup_agent._tree_digest over skills/<skill> at tag."""
    listing = _git("ls-tree", "-r", "-z", tag, "--", f"skills/{skill}/").split(b"\0")
    entries = []
    for line in filter(None, listing):
        meta, path = line.decode().split("\t", 1)
        mode, kind, blob = meta.split()
        relative = path.removeprefix(f"skills/{skill}/")
        parts = relative.split("/")
        if kind != "blob" or mode == "120000":
            continue
        if any(part in IGNORED_NAMES for part in parts) or relative.endswith((".pyc", ".pyo")):
            continue
        entries.append((relative, blob))
    if not any(relative == "SKILL.md" for relative, _ in entries):
        return None
    digest = hashlib.sha256()
    for relative, blob in sorted(entries):
        digest.update(relative.encode("utf-8"))
        digest.update(b"\0")
        digest.update(_git("cat-file", "blob", blob))
        digest.update(b"\0")
    return digest.hexdigest()


def main() -> None:
    from museoncli.setup_agent import MANAGED_SKILLS

    skills: dict[str, set[str]] = {name: set() for name in MANAGED_SKILLS}
    tags = _tags()
    for tag in tags:
        for name in MANAGED_SKILLS:
            value = _skill_digest(tag, name)
            if value is not None:
                skills[name].add(value)
    payload = {
        "description": (
            "Content digests of bundled Skill folders shipped by released tags "
            "(scripts/gen_skill_release_digests.py)."
        ),
        "through": tags[-1] if tags else None,
        "skills": {name: sorted(values) for name, values in skills.items()},
    }
    OUTPUT.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(f"{OUTPUT.relative_to(ROOT)}: {sum(map(len, skills.values()))} digests through {payload['through']}")


if __name__ == "__main__":
    main()
