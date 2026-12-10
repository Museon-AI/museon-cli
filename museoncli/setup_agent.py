"""Install the bundled Museon Agent Skills into supported Agent homes.

Setup and the automatic sync never overwrite a Skill the user edited: each install
leaves a record of what it wrote, and a copy that no longer matches it (or, for
copies older than that record, any released version) is kept and reported.
Museon-internal Skills and files go only to Museon staff.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
from importlib.resources import files
from pathlib import Path
from typing import Any

from museoncli import __version__


SUPPORTED_AGENTS = ("codex", "claude-code", "cursor")
MANAGED_SKILLS = (
    "museon-research",
    "museon-content-workflow-base",
    "museon-content-workflow-hireaicreator",
    "museon-content-workflow-ai-slideshow",
    "museon-content-workflow-campaigns",
)
#: Museon-internal workflows: installed only for a signed-in Museon staff caller. The
#: release's skills archive (Museon's hosted Agent runtime) still carries all of them.
STAFF_SKILLS = frozenset({"museon-content-workflow-hireaicreator"})
STAFF_FILES = {
    # Cloud-phone feed collection and Feishu (Lark) delivery are Museon's own operations.
    "museon-research": frozenset(
        {
            "references/vmos-natural-reels.md",
            "scripts/prepare_lark_card.py",
            "scripts/upload_lark_media.py",
        }
    ),
}
#: What setup wrote into a Skill folder; it is not part of the Skill's content.
INSTALL_RECORD = ".museon-skill.json"
_IGNORED_NAMES = frozenset({"__pycache__", ".DS_Store", INSTALL_RECORD})
#: Skills an earlier release installed under a name this one no longer ships. Setup
#: removes them when Museon installed them (their SKILL.md names them), so an Agent never
#: keeps reading commands that are gone; a same-named folder of the user's is left alone.
RETIRED_SKILLS = (
    "museon-content-workflow-campaign-monitor",  # 2.0.0: museon-content-workflow-campaigns
)


def skills_for(include_staff: bool) -> tuple[str, ...]:
    """The bundled Skills a caller gets: staff-only workflows need a staff login."""
    return tuple(name for name in MANAGED_SKILLS if include_staff or name not in STAFF_SKILLS)


def _excluded_files(skill_name: str, include_staff: bool) -> frozenset[str]:
    return frozenset() if include_staff else STAFF_FILES.get(skill_name, frozenset())


def install_agent_skill(
    agent: str, *, force: bool = False, include_staff: bool = False
) -> dict[str, Any]:
    """Install this CLI's Skills; keep a Skill the user edited unless `force`."""
    targets = _resolve_agents(agent)
    sources = _skill_sources()
    names = skills_for(include_staff)
    for target in targets:
        for skill_name in names:
            _validate_destination(target, skill_name=skill_name, force=force)
    results = []
    kept_any = False
    for target in targets:
        installed = [
            _install_one(
                sources[skill_name],
                target,
                skill_name=skill_name,
                force=force,
                exclude=_excluded_files(skill_name, include_staff),
            )
            for skill_name in names
        ]
        retired = _remove_retired(target)
        removed = _remove_staff_only(target, include_staff=include_staff)
        kept = [item["name"] for item in installed if item["status"] == "modified"]
        kept_any = kept_any or bool(kept)
        primary = installed[0]
        results.append(
            {
                "agent": target,
                "status": (
                    "installed"
                    if any(item["status"] == "installed" for item in installed)
                    or retired
                    or removed
                    else "current"
                ),
                "path": primary["path"],
                "digest": primary["digest"],
                "skills": installed,
                **({"removed_retired_skills": retired} if retired else {}),
                **({"removed_staff_only_skills": removed} if removed else {}),
                **({"kept_modified_skills": kept} if kept else {}),
            }
        )
    next_steps = [
        "Restart the host Agent so it reloads installed Skills.",
        "Install and complete onboarding for ego lite when Instagram browsing is needed; "
        "the Museon research Skill checks the ego-browser command before use.",
        "Run `museoncli auth start`, approve access in the browser, then run "
        "`museoncli auth finish --wait` (waits up to five minutes by default).",
        "After authentication, run `museoncli skills +list` to discover the "
        "Business Skills available in the selected organization (`museoncli org current`).",
    ]
    if kept_any:
        next_steps.insert(
            0,
            "Skills listed under kept_modified_skills were edited locally and were not "
            "replaced. Ask the user before rerunning setup with --force, which replaces them.",
        )
    return {
        "cli_version": __version__,
        "skill": "museon-content-workflow-base",
        "skills": list(names),
        "agents": results,
        "next_steps": next_steps,
    }


def skill_drift(*, include_staff: bool = False) -> dict[str, list[Any]]:
    """Agents whose installed Museon Skills differ from this CLI's, and edits sync keeps.

    `stale`: Agents that setup would change (a Skill missing, out of date, retired, or
    staff-only for this caller). `modified`: Skills the user edited that differ from this
    CLI's version; sync leaves them alone (`agent`, `skill`, `path`, `key`).
    """
    sources = _skill_sources()
    names = skills_for(include_staff)
    expected = {
        name: _tree_digest(sources[name], exclude=_excluded_files(name, include_staff))
        for name in names
    }
    stale: list[str] = []
    modified: list[dict[str, str]] = []
    for agent in SUPPORTED_AGENTS:
        root = _agent_home(agent) / "skills"
        # An Agent that never ran setup, or a same-named unmanaged folder that
        # setup would refuse to touch, has nothing to remind about.
        managed = [name for name in MANAGED_SKILLS if _is_managed_skill(root / name, name)]
        retired = [name for name in RETIRED_SKILLS if _is_managed_skill(root / name, name)]
        if not managed and not retired:
            continue
        changes = bool(retired)
        for name in names:
            path = root / name
            state, local = _skill_state(path, name, expected[name])
            if state in {"missing", "outdated"}:
                changes = True
            elif state == "modified":
                modified.append(
                    {
                        "agent": agent,
                        "skill": name,
                        "path": str(path),
                        "key": f"{agent}/{name}/{local}/{expected[name]}",
                    }
                )
        for name in STAFF_SKILLS - set(names):
            state, _ = _skill_state(root / name, name, None)
            if state == "outdated":  # Unedited and no longer this caller's: remove it.
                changes = True
        if changes:
            stale.append(agent)
    return {"stale": stale, "modified": modified}


def stale_skill_agents(*, include_staff: bool = False) -> list[str]:
    """Agents whose installed Museon Skills setup would change (edited Skills excluded)."""
    return skill_drift(include_staff=include_staff)["stale"]


def _skill_state(path: Path, skill_name: str, expected: str | None) -> tuple[str, str | None]:
    """(missing | unmanaged | current | modified | outdated, the folder's content digest)."""
    if not path.exists():
        return "missing", None
    if not _is_managed_skill(path, skill_name):
        return "unmanaged", None
    local = _tree_digest(path)
    if local == expected:
        return "current", local
    return ("modified" if _locally_edited(path, skill_name, local) else "outdated"), local


def _locally_edited(path: Path, skill_name: str, local: str) -> bool:
    """True when the folder is not what a Museon setup wrote there."""
    record = _read_record(path)
    if isinstance(record.get("digest"), str):
        return local != record["digest"]
    # Installed before setup kept a record: unedited only if it is a released version.
    return local not in _released_digests().get(skill_name, ())


def _read_record(path: Path) -> dict[str, Any]:
    try:
        data = json.loads((path / INSTALL_RECORD).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _released_digests() -> dict[str, frozenset[str]]:
    """Content digests of every Skill folder a published release installed."""
    try:
        data = json.loads(
            files("museoncli").joinpath("skill_release_digests.json").read_text("utf-8")
        )
    except (OSError, ValueError):
        return {}
    return {name: frozenset(values) for name, values in data.get("skills", {}).items()}


def _resolve_agents(agent: str) -> list[str]:
    if agent in SUPPORTED_AGENTS:
        return [agent]
    if agent == "all":
        return list(SUPPORTED_AGENTS)
    if agent != "auto":
        raise ValueError(f"Unsupported Agent: {agent}")

    active_hosts = [
        name
        for name, marker in (
            ("codex", "CODEX_THREAD_ID"),
            ("claude-code", "CLAUDECODE"),
            ("cursor", "CURSOR_TRACE_ID"),
        )
        if os.environ.get(marker)
    ]
    if len(active_hosts) == 1:
        return active_hosts
    if len(active_hosts) > 1:
        raise RuntimeError(
            "Multiple host Agent environments were detected. Pass --agent codex, "
            "--agent claude-code, --agent cursor, or --agent all explicitly."
        )

    existing_homes = [name for name in SUPPORTED_AGENTS if _agent_home(name).is_dir()]
    if len(existing_homes) == 1:
        return existing_homes
    if not existing_homes:
        raise RuntimeError(
            "Could not detect the host Agent. Pass --agent codex, --agent claude-code, "
            "or --agent cursor."
        )
    detected_names = ", ".join(existing_homes)
    raise RuntimeError(
        f"Multiple Agent homes were detected ({detected_names}). "
        "Pass --agent codex, --agent claude-code, --agent cursor, or --agent all explicitly."
    )


def _agent_home(agent: str) -> Path:
    if agent == "codex":
        return Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex").expanduser()
    if agent == "claude-code":
        return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude").expanduser()
    if agent == "cursor":
        return Path(os.environ.get("CURSOR_HOME") or Path.home() / ".cursor").expanduser()
    raise ValueError(f"Unsupported Agent: {agent}")


def _skill_sources() -> dict[str, Any]:
    bundled_root = files("museoncli").joinpath("bundled_skills")
    development_root = Path(__file__).resolve().parents[1] / "skills"
    sources: dict[str, Any] = {}
    for skill_name in MANAGED_SKILLS:
        bundled = bundled_root.joinpath(skill_name)
        if bundled.joinpath("SKILL.md").is_file():
            sources[skill_name] = bundled
            continue
        development_source = development_root / skill_name
        if development_source.joinpath("SKILL.md").is_file():
            sources[skill_name] = development_source
            continue
        raise RuntimeError(
            f"The Museon CLI package does not contain its bundled {skill_name} Agent Skill."
        )
    return sources


def _install_one(
    source, agent: str, *, skill_name: str, force: bool, exclude: frozenset[str] = frozenset()
) -> dict[str, str]:
    destination = _agent_home(agent) / "skills" / skill_name
    source_digest = _tree_digest(source, exclude=exclude)
    state, _ = _skill_state(destination, skill_name, source_digest)
    if state == "current":
        return {
            "name": skill_name,
            "status": "current",
            "path": str(destination),
            "digest": source_digest,
        }
    if state == "unmanaged" and not force:
        raise RuntimeError(
            f"Refusing to replace an unmanaged path: {destination}. "
            "Move it aside or rerun with --force."
        )
    if state == "modified" and not force:
        # The user edited this copy: keep it; --force replaces it.
        return {
            "name": skill_name,
            "status": "modified",
            "path": str(destination),
            "digest": source_digest,
        }

    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = Path(tempfile.mkdtemp(prefix=".museon-cli-skill-", dir=destination.parent))
    backup = destination.with_name(f".{destination.name}.backup")
    try:
        _copy_tree(source, temporary, exclude=exclude)
        if _tree_digest(temporary) != source_digest:
            raise RuntimeError("Agent Skill verification failed after copying files.")
        temporary.joinpath(INSTALL_RECORD).write_text(
            json.dumps({"skill": skill_name, "cli_version": __version__, "digest": source_digest}),
            encoding="utf-8",
        )
        if backup.exists():
            _remove_path(backup)
        if destination.exists():
            destination.replace(backup)
        temporary.replace(destination)
        _remove_path(backup)
    except Exception:
        _remove_path(temporary)
        if backup.exists() and not destination.exists():
            backup.replace(destination)
        raise

    return {
        "name": skill_name,
        "status": "installed",
        "path": str(destination),
        "digest": source_digest,
    }


def _remove_retired(agent: str) -> list[str]:
    removed = []
    for skill_name in RETIRED_SKILLS:
        path = _agent_home(agent) / "skills" / skill_name
        if _is_managed_skill(path, skill_name):
            _remove_path(path)
            removed.append(skill_name)
    return removed


def _remove_staff_only(agent: str, *, include_staff: bool) -> list[str]:
    """Remove unedited staff-only Skills a non-staff caller still has from older releases."""
    if include_staff:
        return []
    removed = []
    for skill_name in sorted(STAFF_SKILLS):
        path = _agent_home(agent) / "skills" / skill_name
        state, _ = _skill_state(path, skill_name, None)
        if state == "outdated":
            _remove_path(path)
            removed.append(skill_name)
    return removed


def _validate_destination(agent: str, *, skill_name: str, force: bool) -> None:
    destination = _agent_home(agent) / "skills" / skill_name
    if destination.exists() and not force and not _is_managed_skill(destination, skill_name):
        raise RuntimeError(
            f"Refusing to replace an unmanaged path: {destination}. "
            "Move it aside or rerun with --force."
        )


def _copy_tree(source, destination: Path, *, exclude: frozenset[str] = frozenset()) -> None:
    for relative, item in _walk_files(source, exclude=exclude):
        target = destination.joinpath(*relative.split("/"))
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(item.read_bytes())
    destination.mkdir(parents=True, exist_ok=True)


def _tree_digest(root, *, exclude: frozenset[str] = frozenset()) -> str:
    """The content of a Skill folder: relative paths and bytes, install record excluded."""
    digest = hashlib.sha256()
    entries = sorted(_walk_files(root, exclude=exclude), key=lambda item: item[0])
    for relative, item in entries:
        digest.update(relative.encode("utf-8"))
        digest.update(b"\0")
        digest.update(item.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()


def _walk_files(root, prefix: str = "", *, exclude: frozenset[str] = frozenset()):
    for child in root.iterdir():
        if child.name in _IGNORED_NAMES or child.name.endswith((".pyc", ".pyo")):
            continue
        relative = f"{prefix}/{child.name}" if prefix else child.name
        if relative in exclude:
            continue
        if child.is_dir():
            yield from _walk_files(child, relative, exclude=exclude)
        elif child.is_file():
            yield relative, child


def _is_managed_skill(path: Path, skill_name: str) -> bool:
    skill_file = path / "SKILL.md"
    if not skill_file.is_file():
        return False
    try:
        return f"name: {skill_name}" in skill_file.read_text(encoding="utf-8")[:500]
    except OSError:
        return False


def _remove_path(path: Path) -> None:
    if path.is_dir():
        shutil.rmtree(path)
    else:
        try:
            path.unlink()
        except FileNotFoundError:
            pass
