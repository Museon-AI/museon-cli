from __future__ import annotations

import json
from pathlib import Path
import shutil

import pytest

from museoncli import setup_agent
from museoncli.setup_agent import (
    INSTALL_RECORD,
    MANAGED_SKILLS,
    STAFF_SKILLS,
    _released_digests,
    _resolve_agents,
    _tree_digest,
    install_agent_skill,
    skill_drift,
    skills_for,
    stale_skill_agents,
)

HIREAICREATOR = "museon-content-workflow-hireaicreator"
INTERNAL_RESEARCH_FILES = (
    ("references", "vmos-natural-reels.md"),
    ("scripts", "prepare_lark_card.py"),
    ("scripts", "upload_lark_media.py"),
)


def _as_older_release(skill_dir: Path) -> None:
    """Change an installed Skill the way an older CLI release would have installed it."""
    skill = skill_dir / "SKILL.md"
    skill.write_text(skill.read_text() + "\nolder release\n")
    record = json.loads((skill_dir / INSTALL_RECORD).read_text())
    record["digest"] = _tree_digest(skill_dir)
    (skill_dir / INSTALL_RECORD).write_text(json.dumps(record))


def _signed_in(monkeypatch: pytest.MonkeyPatch, cli, *, staff: bool = False) -> None:
    from museoncli.config import Config

    monkeypatch.setattr(cli, "load_config", Config)
    monkeypatch.setattr(cli, "auth_headers", lambda _: {"Authorization": "Bearer test"})
    monkeypatch.setattr(cli, "_current_caller_is_staff", lambda: staff)


def _edit(skill_dir: Path) -> None:
    skill = skill_dir / "SKILL.md"
    skill.write_text(skill.read_text() + "\nMy team's own rule.\n")


def test_setup_agent_installs_and_verifies_codex_skill(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    codex_home = tmp_path / "codex"
    monkeypatch.setenv("CODEX_HOME", str(codex_home))

    first = install_agent_skill("codex")
    second = install_agent_skill("codex")

    destination = codex_home / "skills" / "museon-content-workflow-base"
    research_destination = codex_home / "skills" / "museon-research"
    slideshow_destination = codex_home / "skills" / "museon-content-workflow-ai-slideshow"
    campaign_destination = codex_home / "skills" / "museon-content-workflow-campaigns"
    assert first["agents"][0]["status"] == "installed"
    assert second["agents"][0]["status"] == "current"
    assert destination.joinpath("SKILL.md").is_file()
    assert destination.joinpath("agents", "openai.yaml").is_file()
    assert research_destination.joinpath("SKILL.md").is_file()
    assert campaign_destination.joinpath("references", "synced-store.md").is_file()
    assert not (codex_home / "skills" / "museon-content-workflow-account-operation").exists()
    assert slideshow_destination.joinpath("SKILL.md").is_file()
    assert research_destination.joinpath("scripts", "rank_hooks.py").is_file()
    assert first["skills"] == list(skills_for(False))
    assert [item["name"] for item in first["agents"][0]["skills"]] == list(skills_for(False))
    assert first["agents"][0]["digest"] == second["agents"][0]["digest"]
    assert any("museoncli skills +list" in step for step in first["next_steps"])


def test_setup_agent_auto_uses_detected_host(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    codex_home = tmp_path / "codex"
    monkeypatch.setenv("CODEX_HOME", str(codex_home))
    monkeypatch.setenv("CODEX_THREAD_ID", "thread-1")
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    monkeypatch.delenv("CLAUDECODE", raising=False)
    monkeypatch.delenv("CURSOR_HOME", raising=False)
    monkeypatch.delenv("CURSOR_TRACE_ID", raising=False)

    result = install_agent_skill("auto")

    assert [item["agent"] for item in result["agents"]] == ["codex"]


def test_setup_agent_auto_active_marker_wins_over_other_existing_homes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    codex_home = tmp_path / "codex"
    claude_home = tmp_path / "claude"
    cursor_home = tmp_path / "cursor"
    claude_home.mkdir()
    cursor_home.mkdir()
    monkeypatch.setenv("CODEX_HOME", str(codex_home))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(claude_home))
    monkeypatch.setenv("CURSOR_HOME", str(cursor_home))
    monkeypatch.setenv("CODEX_THREAD_ID", "thread-1")
    monkeypatch.delenv("CLAUDECODE", raising=False)
    monkeypatch.delenv("CURSOR_TRACE_ID", raising=False)

    assert _resolve_agents("auto") == ["codex"]


def test_setup_agent_auto_uses_only_existing_home_when_no_marker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    codex_home = tmp_path / "codex"
    codex_home.mkdir()
    monkeypatch.setenv("CODEX_HOME", str(codex_home))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "missing-claude"))
    monkeypatch.setenv("CURSOR_HOME", str(tmp_path / "missing-cursor"))
    monkeypatch.delenv("CODEX_THREAD_ID", raising=False)
    monkeypatch.delenv("CLAUDECODE", raising=False)
    monkeypatch.delenv("CURSOR_TRACE_ID", raising=False)

    assert _resolve_agents("auto") == ["codex"]


def test_setup_agent_auto_requires_choice_for_multiple_existing_homes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    codex_home = tmp_path / "codex"
    claude_home = tmp_path / "claude"
    codex_home.mkdir()
    claude_home.mkdir()
    monkeypatch.setenv("CODEX_HOME", str(codex_home))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(claude_home))
    monkeypatch.setenv("CURSOR_HOME", str(tmp_path / "missing-cursor"))
    monkeypatch.delenv("CODEX_THREAD_ID", raising=False)
    monkeypatch.delenv("CLAUDECODE", raising=False)
    monkeypatch.delenv("CURSOR_TRACE_ID", raising=False)

    with pytest.raises(RuntimeError, match="Multiple Agent homes"):
        _resolve_agents("auto")


def test_setup_agent_all_keeps_all_supported_targets() -> None:
    assert _resolve_agents("all") == ["codex", "claude-code", "cursor"]


def test_setup_agent_refuses_unmanaged_destination(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    codex_home = tmp_path / "codex"
    destination = codex_home / "skills" / "museon-content-workflow-base"
    destination.mkdir(parents=True)
    destination.joinpath("SKILL.md").write_text("name: something-else\n", encoding="utf-8")
    monkeypatch.setenv("CODEX_HOME", str(codex_home))

    with pytest.raises(RuntimeError, match="unmanaged"):
        install_agent_skill("codex")


def test_setup_agent_preflights_all_skill_destinations_before_writing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    codex_home = tmp_path / "codex"
    unmanaged = codex_home / "skills" / "museon-content-workflow-ai-slideshow"
    unmanaged.mkdir(parents=True)
    unmanaged.joinpath("SKILL.md").write_text("name: local-custom-skill\n", encoding="utf-8")
    monkeypatch.setenv("CODEX_HOME", str(codex_home))

    with pytest.raises(RuntimeError, match="unmanaged"):
        install_agent_skill("codex")

    assert not (codex_home / "skills" / "museon-research").exists()


def test_stale_skill_agents_flags_only_agents_whose_installed_skills_drifted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name, variable in (("codex", "CODEX_HOME"), ("claude", "CLAUDE_CONFIG_DIR"), ("cursor", "CURSOR_HOME")):
        monkeypatch.setenv(variable, str(tmp_path / name))
    install_agent_skill("codex")
    install_agent_skill("claude-code")
    assert stale_skill_agents() == []  # cursor never ran setup: no reminder

    _as_older_release(tmp_path / "codex" / "skills" / "museon-research")
    shutil.rmtree(tmp_path / "claude" / "skills" / "museon-content-workflow-base")
    assert stale_skill_agents() == ["codex", "claude-code"]

    install_agent_skill("all")
    assert stale_skill_agents() == []


def test_cli_syncs_stale_skills_unless_updates_are_pinned(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import argparse
    import os

    import museoncli.main as cli
    from museoncli.main import with_notice

    _signed_in(monkeypatch, cli)

    install_agent_skill("codex")
    _as_older_release(Path(os.environ["CODEX_HOME"]) / "skills" / "museon-research")
    args = argparse.Namespace(command="version")

    pinned = with_notice({"ok": True}, args, {"status": "disabled"})
    assert pinned["_notice"]["skills"]["command"] == "museoncli setup --agent codex"
    assert stale_skill_agents() == ["codex"]

    synced = with_notice({"ok": True}, args, {"status": "current"})
    assert synced["_notice"]["skills"]["updated"] == ["codex"]
    assert stale_skill_agents() == []
    assert with_notice({"ok": True}, args, {"status": "current"}) == {"ok": True}


def test_setup_removes_the_skill_2_0_renamed_but_not_a_users_own(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A host that ran 1.x setup keeps no Skill teaching the removed campaign-monitor commands."""
    codex_home = tmp_path / "codex"
    claude_home = tmp_path / "claude"
    monkeypatch.setenv("CODEX_HOME", str(codex_home))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(claude_home))
    old = "museon-content-workflow-campaign-monitor"
    managed = codex_home / "skills" / old
    managed.mkdir(parents=True)
    managed.joinpath("SKILL.md").write_text(f"---\nname: {old}\n---\n", encoding="utf-8")
    own = claude_home / "skills" / old
    own.mkdir(parents=True)
    own.joinpath("SKILL.md").write_text("---\nname: my-own-notes\n---\n", encoding="utf-8")

    assert "codex" in stale_skill_agents()
    result = install_agent_skill("codex")
    install_agent_skill("claude-code")

    assert not managed.exists()
    assert result["agents"][0]["removed_retired_skills"] == [old]
    assert own.joinpath("SKILL.md").is_file()
    assert (codex_home / "skills" / "museon-content-workflow-campaigns" / "SKILL.md").is_file()


def test_setup_installs_internal_skills_and_files_only_for_staff(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex"))
    skills = tmp_path / "codex" / "skills"

    public = install_agent_skill("codex")
    assert HIREAICREATOR not in public["skills"]
    assert not (skills / HIREAICREATOR).exists()
    for parts in INTERNAL_RESEARCH_FILES:
        assert not skills.joinpath("museon-research", *parts).exists()
    assert skills.joinpath("museon-research", "scripts", "rank_hooks.py").is_file()
    assert stale_skill_agents() == []

    staff = install_agent_skill("codex", include_staff=True)
    assert staff["skills"] == list(MANAGED_SKILLS)
    assert (skills / HIREAICREATOR / "SKILL.md").is_file()
    for parts in INTERNAL_RESEARCH_FILES:
        assert skills.joinpath("museon-research", *parts).is_file()
    assert stale_skill_agents(include_staff=True) == []
    # Signed out again: the unedited internal Skill and files are taken back.
    assert stale_skill_agents() == ["codex"]
    result = install_agent_skill("codex")
    assert result["agents"][0]["removed_staff_only_skills"] == [HIREAICREATOR]
    assert not (skills / HIREAICREATOR).exists()
    assert not skills.joinpath("museon-research", *INTERNAL_RESEARCH_FILES[0]).exists()


def test_sync_and_setup_keep_a_skill_the_user_edited(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex"))
    research = tmp_path / "codex" / "skills" / "museon-research"
    install_agent_skill("codex")
    _as_older_release(research)
    _edit(research)
    edited = (research / "SKILL.md").read_text()

    drift = skill_drift()
    assert drift["stale"] == []  # Nothing setup may change without --force.
    assert [(item["agent"], item["skill"]) for item in drift["modified"]] == [
        ("codex", "museon-research")
    ]
    result = install_agent_skill("codex")
    assert result["agents"][0]["kept_modified_skills"] == ["museon-research"]
    assert "--force" in result["next_steps"][0]
    assert (research / "SKILL.md").read_text() == edited

    install_agent_skill("codex", force=True)
    assert "My team's own rule." not in (research / "SKILL.md").read_text()
    assert skill_drift() == {"stale": [], "modified": []}


def test_skills_installed_before_install_records_count_as_edited_unless_released(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """3.13.0 and older wrote no install record: only released content may be replaced."""
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex"))
    skills = tmp_path / "codex" / "skills"
    install_agent_skill("codex", include_staff=True)
    released = {}
    for name in MANAGED_SKILLS:
        (skills / name / INSTALL_RECORD).unlink()
        released[name] = frozenset({_tree_digest(skills / name)})
    # As if these were the folders an older release installed.
    monkeypatch.setattr(setup_agent, "_released_digests", lambda: released)

    _edit(skills / "museon-content-workflow-base")
    drift = skill_drift()
    assert drift["stale"] == ["codex"]  # The released full research Skill is replaced.
    assert [item["skill"] for item in drift["modified"]] == ["museon-content-workflow-base"]
    result = install_agent_skill("codex")
    assert result["agents"][0]["kept_modified_skills"] == ["museon-content-workflow-base"]
    assert result["agents"][0]["removed_staff_only_skills"] == sorted(STAFF_SKILLS)
    assert "My team's own rule." in (
        skills / "museon-content-workflow-base" / "SKILL.md"
    ).read_text()


def test_cli_tells_the_agent_about_an_edited_skill_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import argparse
    import os

    import museoncli.main as cli
    from museoncli.main import with_notice

    monkeypatch.setenv("MUSEONCLI_CONFIG", str(tmp_path / "home" / "config.json"))
    _signed_in(monkeypatch, cli)

    research = Path(os.environ["CODEX_HOME"]) / "skills" / "museon-research"
    install_agent_skill("codex")
    _as_older_release(research)
    _edit(research)
    args = argparse.Namespace(command="version")
    update = {"status": "current", "install_method": "pip"}

    first = with_notice({"ok": True}, args, update)["_notice"]["skills"]
    assert [item["skill"] for item in first["modified"]] == ["museon-research"]
    assert "museoncli setup --agent codex --force" in first["message"]
    assert "My team's own rule." in (research / "SKILL.md").read_text()
    assert with_notice({"ok": True}, args, update) == {"ok": True}


def test_released_digests_cover_every_bundled_skill() -> None:
    """Without them, Skills installed by 3.13.0 and older would never sync again."""
    released = _released_digests()
    assert set(released) == set(MANAGED_SKILLS)
    assert all(released[name] for name in MANAGED_SKILLS)


def test_cli_does_not_sync_skills_while_signed_out(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A staff member whose login expired keeps the internal Skills (no remove/reinstall)."""
    import argparse
    import os

    import museoncli.main as cli
    from museoncli.config import Config

    install_agent_skill("codex", include_staff=True)
    monkeypatch.setattr(cli, "load_config", Config)  # No credential.
    args = argparse.Namespace(command="auth")
    assert cli.with_notice({"ok": True}, args, {"status": "current"}) == {"ok": True}
    assert (Path(os.environ["CODEX_HOME"]) / "skills" / HIREAICREATOR / "SKILL.md").is_file()
