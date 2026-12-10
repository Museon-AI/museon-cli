"""Fail-closed hiding of staff-only commands from help, guide, schema, and public docs."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys

import pytest

import museoncli.main as cli
from museoncli import guide
from museoncli.auth import caller_is_hosted_agent, caller_is_staff
from museoncli.config import AuthState, Config, OrganizationState
from museoncli.domains import command_specs, schema_payload
from museoncli.domains._model import hosted_agent_caller

STAFF_ONLY_DOMAINS = {"staff-ops", "cloud-phone", "html-documents"}
STAFF_SPECS = [spec for spec in command_specs() if spec.is_staff_only]


def _cfg(*, is_staff: bool | None = None, api_key: str | None = "test-key") -> Config:
    user: dict[str, object] | None = None
    if api_key:
        user = {"id": "u-1", "email": "u@example.test"}
        if is_staff is not None:
            user["is_staff"] = is_staff
    return Config(
        auth=AuthState(api_key=api_key, user=user),
        organization=OrganizationState(id="70000000-0000-4000-8000-000000000001", name="Org"),
    )


def test_caller_is_staff_fails_closed() -> None:
    assert caller_is_staff(None) is False
    assert caller_is_staff(_cfg(api_key=None)) is False
    assert caller_is_staff(_cfg(is_staff=None)) is False
    assert caller_is_staff(_cfg(is_staff=False)) is False
    assert caller_is_staff(_cfg(is_staff=True)) is True


def _hosted_agent_cfg(*, managed_by: str = "agents_host", api_key: str | None = "cap") -> Config:
    return Config(
        auth=AuthState(
            api_key=api_key,
            user={"id": "u-1", "email": "u@example.test", "is_staff": False},
            method="agent_capability",
            managed_by=managed_by,
        ),
        organization=OrganizationState(id="70000000-0000-4000-8000-000000000001", name="Org"),
    )


def test_caller_is_hosted_agent_fails_closed() -> None:
    assert caller_is_hosted_agent(None) is False
    assert caller_is_hosted_agent(_cfg(is_staff=False)) is False
    assert caller_is_hosted_agent(_hosted_agent_cfg(managed_by="user")) is False
    assert caller_is_hosted_agent(_hosted_agent_cfg(api_key=None)) is False
    assert caller_is_hosted_agent(_hosted_agent_cfg()) is True


def test_hireaicreator_is_staff_but_stays_visible_to_a_hosted_agent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The server answers HireAICreator to staff and to a Museon-hosted agent (D-018).
    hireaicreator = [spec for spec in command_specs() if spec.domain.value == "hireaicreator"]
    assert hireaicreator
    assert all(spec.required_roles == ("staff",) for spec in hireaicreator)

    monkeypatch.setattr(cli, "load_config", lambda: _cfg(is_staff=False))
    assert "hireaicreator" not in cli.build_parser(include_staff=False).format_help()
    with pytest.raises(ValueError, match="Unknown command schema"):
        asyncio.run(cli.dispatch(argparse.Namespace(command="schema", name="hireaicreator")))

    monkeypatch.setattr(cli, "load_config", _hosted_agent_cfg)
    assert cli._current_caller_is_hosted_agent() is True
    with hosted_agent_caller(True):
        top_help = cli.build_parser(include_staff=False).format_help()
        assert "hireaicreator" in top_help
        assert "cloud-phone" not in top_help
        domain = asyncio.run(
            cli.dispatch(argparse.Namespace(command="schema", name="hireaicreator"))
        )["data"]
        assert {item["name"] for item in domain["commands"]} == {
            spec.schema_name for spec in hireaicreator
        }
        # Other staff commands stay hidden from the hosted agent.
        with pytest.raises(ValueError, match="Unknown command schema"):
            asyncio.run(cli.dispatch(argparse.Namespace(command="schema", name="cloud-phone")))


def test_main_shows_hireaicreator_to_a_hosted_agent_only(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # main() decides the caller once; schema inside dispatch must see that decision.
    def run(argv: list[str]) -> dict[str, object]:
        monkeypatch.setattr(sys, "argv", ["museoncli", *argv])
        try:
            cli.main()
        except SystemExit:
            pass
        return json.loads(capsys.readouterr().out)

    monkeypatch.setattr(cli, "load_config", _hosted_agent_cfg)
    assert run(["schema", "hireaicreator"])["ok"] is True
    assert run(["schema", "cloud-phone"])["ok"] is False

    monkeypatch.setattr(cli, "load_config", lambda: _cfg(is_staff=False))
    assert run(["schema", "hireaicreator"])["ok"] is False


def test_help_hides_all_staff_domains_resources_and_actions_when_non_staff() -> None:
    non_staff_parser = cli.build_parser(include_staff=False)
    top_help = non_staff_parser.format_help()
    for domain in STAFF_ONLY_DOMAINS:
        assert domain not in top_help

    social_parser = non_staff_parser._subparsers._group_actions[0].choices["social-account"]
    social_help = social_parser.format_help()
    for hidden_resource in (
        "credentials",
        "registration",
        "registration-batch",
        "registration-reason",
        "handover",
        "folder",
    ):
        assert hidden_resource not in social_help
    assert "warmup" in social_help
    assert "ready" in social_help

    publish_parser = non_staff_parser._subparsers._group_actions[0].choices["publish"]
    publish_job_parser = publish_parser._subparsers._group_actions[0].choices["job"]
    assert "+verify-manual" not in publish_job_parser.format_help()

    ugc_parser = non_staff_parser._subparsers._group_actions[0].choices["ugc"]
    ugc_help = ugc_parser.format_help()
    assert "sourcing" not in ugc_help
    assert "discord-message" not in ugc_help
    assert "concierge" not in ugc_help


def test_help_shows_staff_commands_when_staff() -> None:
    staff_parser = cli.build_parser(include_staff=True)
    top_help = staff_parser.format_help()
    for domain in STAFF_ONLY_DOMAINS:
        assert domain in top_help

    social_parser = staff_parser._subparsers._group_actions[0].choices["social-account"]
    social_help = social_parser.format_help()
    assert "handover" in social_help
    assert "folder" in social_help
    assert "registration" in social_help
    assert "credentials" in social_help


def test_schema_hides_staff_commands_for_non_staff_and_reveals_for_staff(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(cli, "load_config", lambda: _cfg(is_staff=False))

    index = asyncio.run(cli.dispatch(argparse.Namespace(command="schema", name=None)))["data"]
    assert not (STAFF_ONLY_DOMAINS & set(index["domains"]))
    assert not (STAFF_ONLY_DOMAINS & {group["domain"] for group in index["groups"]})

    catalog = asyncio.run(
        cli.dispatch(argparse.Namespace(command="schema", name=None, full=True))
    )["data"]
    assert not (STAFF_ONLY_DOMAINS & set(catalog["domains"]))
    exposed_names = {item["name"] for entries in catalog["commands"].values() for item in entries}
    staff_names = {spec.schema_name for spec in STAFF_SPECS}
    assert not (exposed_names & staff_names)

    compact = asyncio.run(
        cli.dispatch(argparse.Namespace(command="schema", name=None, compact=True))
    )["data"]
    compact_names = {item["name"] for entries in compact["commands"].values() for item in entries}
    assert not (compact_names & staff_names)

    search_hit = asyncio.run(
        cli.dispatch(
            argparse.Namespace(command="schema", name=None, search=["handover", "totp", "staff"])
        )
    )["data"]["commands"]
    assert not ({item["name"] for item in search_hit} & staff_names)

    for hidden_target in (
        "staff-ops",
        "cloud-phone",
        "html-documents",
        "social-account.handover-preview",
        "social-account.credentials-get",
    ):
        with pytest.raises(ValueError, match="Unknown command schema"):
            asyncio.run(cli.dispatch(argparse.Namespace(command="schema", name=hidden_target)))

    # Staff sees them all.
    monkeypatch.setattr(cli, "load_config", lambda: _cfg(is_staff=True))
    staff_catalog = asyncio.run(cli.dispatch(argparse.Namespace(command="schema", name=None)))[
        "data"
    ]
    assert STAFF_ONLY_DOMAINS <= set(staff_catalog["domains"])
    handover_schema = asyncio.run(
        cli.dispatch(argparse.Namespace(command="schema", name="social-account.handover-preview"))
    )["data"]
    assert handover_schema["name"] == "social-account.handover-preview"


def test_guide_hides_staff_tasks_and_steps_for_non_staff(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(cli, "load_config", lambda: _cfg(is_staff=False))

    overview = asyncio.run(
        cli.dispatch(argparse.Namespace(command="guide", task=None, search=None))
    )["data"]
    task_ids = {t["id"] for ch in overview["chapters"] for t in ch["tasks"]}
    for staff_task in (
        "social-account-handover",
        "registration-sets",
        "ugc-creator-sourcing",
        "ugc-discord-messages",
        "html-documents",
        "cloud-phone-fleet",
    ):
        assert staff_task not in task_ids
    assert all(entry["match"] != "staff-ops.*" for entry in overview["unlisted"])

    # Mixed tasks stay visible, but their staff-only steps are stripped.
    publish_task = asyncio.run(
        cli.dispatch(argparse.Namespace(command="guide", task="publish-posts", search=None))
    )["data"]
    assert "publish.job-verify-manual" not in {s["command"] for s in publish_task["steps"]}

    phone_task = asyncio.run(
        cli.dispatch(argparse.Namespace(command="guide", task="cloud-phone-session", search=None))
    )["data"]
    phone_cmds = {s["command"] for s in phone_task["steps"]}
    assert "social-account.connect-adb" in phone_cmds
    assert not any(cmd.startswith("social-account.credentials-") for cmd in phone_cmds)

    with pytest.raises(LookupError, match="not_found"):
        asyncio.run(
            cli.dispatch(
                argparse.Namespace(command="guide", task="social-account-handover", search=None)
            )
        )

    # Staff sees pure-staff tasks and staff steps.
    monkeypatch.setattr(cli, "load_config", lambda: _cfg(is_staff=True))
    handover_task = asyncio.run(
        cli.dispatch(
            argparse.Namespace(command="guide", task="social-account-handover", search=None)
        )
    )["data"]
    assert [s["command"] for s in handover_task["steps"]] == [
        "social-account.handover-preview",
        "social-account.handover-commit",
    ]


def test_public_generated_docs_and_skill_omit_all_staff_commands() -> None:
    rendered_all = "\n".join(
        [
            guide.render_guide_markdown(),
            guide.render_llms_txt(),
            guide.render_skill_reference(),
        ]
    )
    for forbidden in (
        "staff-ops",
        "social-account handover",
        "social-account folder",
        "social-account registration",
        "social-account credentials",
        "html-documents",
        "cloud-phone fleet",
        "publish job +verify-manual",
        "ugc sourcing",
        "ugc discord-message",
        "ugc concierge",
        "museoncli hireaicreator",
    ):
        assert forbidden not in rendered_all


def test_whoami_persists_is_staff_and_flips_visibility(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cfg = _cfg(is_staff=None)
    saved: list[dict[str, object] | None] = []

    async def fake_whoami(_cfg: Config, method: str, path: str, **_: object) -> object:
        assert (method, path) == ("GET", "/agent-cli/whoami")
        return {
            "user": {"id": "u-1", "email": "staff@museon.ai", "is_staff": True},
            "organizations": [{"id": cfg.organization.id, "name": "Org"}],
            "default_organization_id": cfg.organization.id,
        }

    monkeypatch.setattr(cli, "load_config", lambda: cfg)
    monkeypatch.setattr(cli, "api_data", fake_whoami)
    monkeypatch.setattr(cli, "save_config", lambda value: saved.append(value.auth.user))

    assert caller_is_staff(cfg) is False
    asyncio.run(cli.dispatch(cli.build_parser(include_staff=False).parse_args(["whoami"])))
    assert caller_is_staff(cfg) is True
    assert saved[-1] == {"id": "u-1", "email": "staff@museon.ai", "is_staff": True}
    assert "staff-ops" in schema_payload(include_staff=caller_is_staff(cfg))["domains"]
