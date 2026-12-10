#!/usr/bin/env python3
"""Install the built wheel into a clean venv and exercise its public entry points."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import tempfile
import tomllib
from pathlib import Path

from smoke_auto_update import smoke_auto_update

ROOT = Path(__file__).resolve().parents[1]


def _reviewed_catalog_entries() -> list[dict[str, object]]:
    metadata = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    document = json.loads(
        (ROOT / "contracts" / "command-catalog.json").read_text(encoding="utf-8")
    )
    version = metadata["project"]["version"]
    if document.get("contract_revision") != version:
        raise RuntimeError("reviewed command contract version does not match the package")
    commands = document.get("catalog", {}).get("commands")
    if not isinstance(commands, dict):
        raise RuntimeError("reviewed command contract has no command catalog")
    entries = [
        entry
        for domain_entries in commands.values()
        for entry in domain_entries
        if isinstance(entry, dict) and isinstance(entry.get("name"), str)
    ]
    if len(entries) != sum(len(domain_entries) for domain_entries in commands.values()):
        raise RuntimeError("reviewed command contract contains an invalid command")
    names = [str(entry["name"]) for entry in entries]
    if len(names) != len(set(names)):
        raise RuntimeError("reviewed command contract contains duplicate command names")
    return entries


def reviewed_command_names() -> frozenset[str]:
    return frozenset(str(entry["name"]) for entry in _reviewed_catalog_entries())


def reviewed_public_command_names() -> frozenset[str]:
    public: list[str] = []
    for entry in _reviewed_catalog_entries():
        auth = entry.get("authorization")
        roles = auth.get("required_roles", []) if isinstance(auth, dict) else []
        if "staff" not in roles:
            public.append(str(entry["name"]))
    return frozenset(public)


def _run(command: list[str], *, env: dict[str, str] | None = None) -> str:
    try:
        result = subprocess.run(
            command,
            check=True,
            encoding="utf-8",
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=env,
        )
    except subprocess.CalledProcessError as exc:
        raise RuntimeError(
            f"command failed: {command!r}\nstdout:\n{exc.stdout}\nstderr:\n{exc.stderr}"
        ) from exc
    return result.stdout.strip()


def _parse_envelope(raw: str) -> dict[str, object]:
    payload = json.loads(raw.splitlines()[-1])
    if not isinstance(payload, dict) or payload.get("ok") is not True:
        raise RuntimeError(f"unexpected CLI envelope: {payload!r}")
    return payload


def _assert_guide_works(command: Path, env: dict[str, str]) -> None:
    """The task guide reads the index bundled in the wheel, with no login."""
    overview = _parse_envelope(_run([str(command), "guide"], env=env))
    chapters = overview.get("data", {}).get("chapters") or []  # type: ignore[union-attr]
    tasks = [task["id"] for chapter in chapters for task in chapter.get("tasks", [])]
    if not tasks:
        raise RuntimeError(f"installed guide lists no tasks: {overview!r}")
    detail = _parse_envelope(_run([str(command), "guide", tasks[0]], env=env))
    if not detail.get("data", {}).get("steps"):  # type: ignore[union-attr]
        raise RuntimeError(f"installed guide task has no steps: {detail!r}")
    found = _parse_envelope(_run([str(command), "guide", "--search", "approve"], env=env))
    if not found.get("data", {}).get("tasks"):  # type: ignore[union-attr]
        raise RuntimeError(f"installed guide search found nothing: {found!r}")
    _parse_envelope(_run([str(command), "schema", "--compact", "ugc"], env=env))


def smoke_install(wheel: Path) -> None:
    if not wheel.is_file() or wheel.suffix != ".whl":
        raise RuntimeError(f"wheel not found: {wheel}")
    uv = shutil.which("uv")
    if not uv:
        raise RuntimeError("uv is required for the clean-install smoke test")

    with tempfile.TemporaryDirectory(
        prefix="museoncli-smoke-", ignore_cleanup_errors=True
    ) as temporary:
        root = Path(temporary)
        venv = root / "venv"
        home = root / "home"
        _run([uv, "venv", "--seed", str(venv)])
        python = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        command = venv / ("Scripts/museoncli.exe" if os.name == "nt" else "bin/museoncli")
        _run([uv, "pip", "install", "--python", str(python), str(wheel)])

        env = dict(os.environ)
        env.update(
            {
                "HOME": str(home),
                "USERPROFILE": str(home),
                "CODEX_HOME": str(home / ".codex"),
                "MUSEONCLI_CREDENTIAL_BACKEND": "file",
            }
        )
        version = _parse_envelope(_run([str(command), "version"], env=env))
        index = _parse_envelope(_run([str(command), "schema"], env=env))
        index_data = index.get("data", {})
        # The bare `schema` the install guide runs is a small domain index, not the catalog.
        if "commands" in index_data or not index_data.get("groups"):  # type: ignore[operator]
            raise RuntimeError(f"bare schema is not a domain index: {sorted(index_data)!r}")
        schema = _parse_envelope(_run([str(command), "schema", "--full"], env=env))
        _assert_guide_works(command, env)
        _run([str(command), "--help"], env=env)
        installed = _parse_envelope(
            _run([str(command), "setup", "--agent", "codex"], env=env)
        )
        current = _parse_envelope(
            _run([str(command), "setup", "--agent", "codex"], env=env)
        )

        commands = schema.get("data", {}).get("commands", {})  # type: ignore[union-attr]
        actual_name_list = [entry["name"] for items in commands.values() for entry in items]
        actual_names = frozenset(actual_name_list)
        if len(actual_names) != len(actual_name_list):
            raise RuntimeError("installed command schema contains duplicate command names")
        expected_public_names = reviewed_public_command_names()
        if actual_names != expected_public_names:
            missing = sorted(expected_public_names - actual_names)
            unexpected = sorted(actual_names - expected_public_names)
            raise RuntimeError(
                "unauthenticated installed command schema differs from the public contract: "
                f"missing={missing!r} unexpected={unexpected!r}"
            )

        staff_config = root / "staff-config.json"
        staff_config.write_text(
            json.dumps(
                {
                    "auth": {
                        "api_key": "ms_smoke_staff",
                        "user": {"id": "staff-smoke", "is_staff": True},
                    }
                }
            ),
            encoding="utf-8",
        )
        staff_env = dict(env)
        staff_env["MUSEONCLI_CONFIG"] = str(staff_config)
        staff_schema = _parse_envelope(
            _run([str(command), "schema", "--full"], env=staff_env)
        )
        staff_commands = staff_schema.get("data", {}).get("commands", {})  # type: ignore[union-attr]
        staff_name_list = [entry["name"] for items in staff_commands.values() for entry in items]
        staff_names = frozenset(staff_name_list)
        if len(staff_names) != len(staff_name_list):
            raise RuntimeError("staff installed command schema contains duplicate command names")
        expected_names = reviewed_command_names()
        if staff_names != expected_names:
            missing = sorted(expected_names - staff_names)
            unexpected = sorted(staff_names - expected_names)
            raise RuntimeError(
                "staff installed command schema differs from the reviewed contract: "
                f"missing={missing!r} unexpected={unexpected!r}"
            )
        installed_agents = installed.get("data", {}).get("agents", [])  # type: ignore[union-attr]
        current_agents = current.get("data", {}).get("agents", [])  # type: ignore[union-attr]
        if not installed_agents or installed_agents[0].get("status") != "installed":
            raise RuntimeError(f"Skill was not installed: {installed!r}")
        if not current_agents or current_agents[0].get("status") != "current":
            raise RuntimeError(f"Skill installation was not idempotent: {current!r}")
        for skill_name in ("museon-content-workflow-base", "museon-research"):
            skill = home / ".codex" / "skills" / skill_name / "SKILL.md"
            if not skill.is_file():
                raise RuntimeError(f"installed Skill is missing: {skill}")

        version_data = version.get("data", {})
        # `uv pip install` cannot replace itself: it is told how to upgrade instead.
        if version_data.get("install_method") != "uv_pip":  # type: ignore[union-attr]
            raise RuntimeError(f"install method not detected: {version!r}")
        print(
            "clean install smoke passed: "
            f"version={version_data.get('cli_version')} commands={len(actual_names)}"
        )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wheel", type=Path)
    parser.add_argument("--dist-dir", type=Path, default=ROOT / "dist")
    args = parser.parse_args()
    wheel = args.wheel
    if wheel is None:
        wheels = sorted(args.dist_dir.resolve().glob("*.whl"))
        if len(wheels) != 1:
            raise RuntimeError(f"expected one wheel in {args.dist_dir}, found {len(wheels)}")
        wheel = wheels[0]
    smoke_install(wheel.resolve())
    metadata = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    smoke_auto_update(wheel.resolve(), metadata["project"]["version"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
