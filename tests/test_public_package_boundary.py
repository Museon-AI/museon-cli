from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
import tarfile
from pathlib import Path

from museoncli.config import AuthState, stored_auth_fields

ROOT = Path(__file__).resolve().parents[1]


def test_private_host_prompt_is_not_part_of_the_public_package() -> None:
    assert not (ROOT / "museoncli" / "prompt.py").exists()
    assert not (ROOT / "museoncli" / "system.md").exists()


def test_runtime_does_not_link_to_private_distribution_surfaces() -> None:
    runtime = (ROOT / "museoncli" / "main.py").read_text(encoding="utf-8")
    for private_reference in (
        "museon-ai" + ".feishu.cn",
        "/admin" + "/cli",
        "Museon-AI/" + "museon/main/apps/web/public/cli",
    ):
        assert private_reference not in runtime


def test_generated_contract_hides_monorepo_implementation_paths() -> None:
    contract_path = ROOT / "contracts" / "command-catalog.json"
    contract = json.loads(contract_path.read_text(encoding="utf-8"))
    serialized = json.dumps(contract, ensure_ascii=False)
    for private_reference in (
        "apps/" + "api",
        "apps/" + "agents",
        "gcs_path",
        "/admin" + "/",
    ):
        assert private_reference not in serialized


def test_public_auth_surface_only_persists_scoped_api_keys() -> None:
    assert set(AuthState.__dataclass_fields__) == {
        "expires_at",
        "user",
        "api_key",
        "method",
        "provider",
        "managed_by",
        "secret_ref",
        "version",
        "persistable",
        "resolution_error",
    }
    assert stored_auth_fields() == ("api_key",)
    config_source = (ROOT / "museoncli" / "config.py").read_text(encoding="utf-8")
    assert "MUSEON_AUTH_TOKEN" not in config_source


def test_release_workflow_rejects_commits_outside_main() -> None:
    workflow = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")

    assert "fetch-depth: 0" in workflow
    assert "refs/heads/main:refs/remotes/origin/main" in workflow
    assert 'git merge-base --is-ancestor "${GITHUB_SHA}" origin/main' in workflow
    assert "docs/install.md" in workflow


def test_release_workflow_uses_short_lived_credentials() -> None:
    workflow = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")

    assert "actions/create-github-app-token@" in workflow
    assert "MUSEON_RUNTIME_APP_ID" in workflow
    assert "MUSEON_RUNTIME_APP_PRIVATE_KEY" in workflow
    assert "permission-contents: write" in workflow
    assert "MUSEON_RUNTIME_DISPATCH_TOKEN" not in workflow


def test_release_workflow_builds_one_wheel_before_privileged_publication() -> None:
    workflow = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    build, publish = workflow.split("\n  publish:\n", 1)

    assert "uv build --wheel" in build
    assert "contents: write" not in build
    assert "contents: write" in publish
    assert "scripts/sync_release_assets.py" in publish
    assert "npm" not in workflow.lower()
    assert "native-signing" not in workflow
    assert "pyinstaller" not in workflow.lower()


def test_release_workflow_publishes_deterministic_skills_asset(tmp_path: Path) -> None:
    workflow = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    first = tmp_path / "first.tar.gz"
    second = tmp_path / "second.tar.gz"
    command = [sys.executable, str(ROOT / "scripts" / "build_skills_archive.py")]

    subprocess.run([*command, "--output", str(first)], check=True)
    subprocess.run([*command, "--output", str(second)], check=True)

    assert (
        hashlib.sha256(first.read_bytes()).digest() == hashlib.sha256(second.read_bytes()).digest()
    )
    with tarfile.open(first, "r:gz") as archive:
        members = archive.getmembers()
    top_level_skills = {
        member.name.split("/")[1]
        for member in members
        if member.name.startswith("skills/") and member.name.count("/") >= 1
    }
    assert top_level_skills == {
        "museon-content-workflow-base",
        "museon-research",
        "museon-content-workflow-hireaicreator",
        "museon-content-workflow-ai-slideshow",
        "museon-content-workflow-campaigns",
    }
    assert "skills/museon-content-workflow-base/SKILL.md" in {member.name for member in members}
    assert "skills/museon-research/SKILL.md" in {member.name for member in members}
    assert "skills/experiment-brain/SKILL.md" not in {member.name for member in members}
    assert "skills/museon-content-workflow-ai-slideshow/SKILL.md" in {
        member.name for member in members
    }
    assert "skills/museon-research/scripts/rank_hooks.py" in {member.name for member in members}
    assert not any(
        "__pycache__" in member.name or member.name.endswith((".pyc", ".pyo")) for member in members
    )
    assert all(
        member.mtime == 0
        and member.uid == 0
        and member.gid == 0
        and member.uname == "root"
        and member.gname == "root"
        for member in members
    )

    assert "uv run python scripts/build_skills_archive.py" in workflow
    assert "(cd release && sha256sum -- * > checksums.txt)" in workflow
    assert "skills_url: $skills_url" in workflow
    assert "skills_sha256: $skills_sha256" in workflow


# The public docs and changelog entries from here on name no staff command (M-338): staff
# commands are MuseOn's internal operations, not part of what customers install or read.
_STAFF_DOCS_PENDING_PLUGIN = frozenset(
    {
        # HireAICreator's own guides move with the staff commands into the private plugin.
        "docs/hireaicreator-api-reference.md",
        "docs/hireaicreator-formats.md",
        "docs/hireaicreator-test-coverage.md",
        "docs/hireaicreator-test-groups.md",
        "docs/hireaicreator-video-operations.md",
        "docs/hireaicreator-warmup.md",
    }
)


def _public_docs() -> list[str]:
    docs = sorted(
        path.relative_to(ROOT).as_posix()
        for path in [*(ROOT / "docs").rglob("*.md"), ROOT / "docs" / "llms.txt"]
    )
    return [
        "README.md",
        "README.zh-CN.md",
        *(d for d in docs if d not in _STAFF_DOCS_PENDING_PLUGIN),
    ]


_LAST_CHANGELOG_WITH_STAFF_ENTRIES = (3, 13, 0)


def _staff_command_pattern() -> re.Pattern[str]:
    from museoncli.domains import command_specs

    names = {
        name
        for spec in command_specs()
        if spec.is_staff_only
        for name in (spec.cli_path.removeprefix("museoncli "), spec.schema_name)
    }
    alternatives = "|".join(re.escape(name) for name in sorted(names, key=len, reverse=True))
    return re.compile(r"(?<![\w.-])(?:" + alternatives + r")(?![\w-])")


def _changelog_entries_after_last_staff_release() -> str:
    text = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    kept: list[str] = []
    for section in re.split(r"(?m)^(?=## )", text):
        heading = re.match(r"## (?:\[?v?(\d+)\.(\d+)\.(\d+))", section)
        if heading is None:
            if section.startswith("## "):
                kept.append(section)  # Unreleased and the like
            continue
        if tuple(int(part) for part in heading.groups()) > _LAST_CHANGELOG_WITH_STAFF_ENTRIES:
            kept.append(section)
    return "".join(kept)


def test_public_docs_and_new_changelog_entries_name_no_staff_command() -> None:
    pattern = _staff_command_pattern()
    sources = {name: (ROOT / name).read_text(encoding="utf-8") for name in _public_docs()}
    sources["CHANGELOG.md (after 3.13.0)"] = _changelog_entries_after_last_staff_release()
    found = {
        name: sorted(set(pattern.findall(text)))
        for name, text in sources.items()
        if pattern.search(text)
    }
    assert not found, f"public docs name staff commands: {found}"
