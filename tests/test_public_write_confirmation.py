"""Writes that put something in front of the public ask for --yes first (M-341).

Reports stay private unless asked; a Museon-hosted agent (Mel) keeps the public default its
report workflow was built on. Each test drives the real CLI entry point over a mocked HTTP
transport, so what it asserts went out (or did not) is what would go out.
"""

from __future__ import annotations

import json
import sys
from email.parser import BytesParser
from email.policy import default
from typing import Any

import httpx
import pytest
from routes_stub import API, ORG, Server

import museoncli.main as cli
from museoncli.config import AuthState, Config, OrganizationState
from museoncli.secret_provider import AGENT_CAPABILITY_METHOD

_REAL_CLIENT = httpx.AsyncClient
ID = "11111111-1111-4111-8111-111111111111"
UPLOAD = "/api/v1/agent-cli/artifacts/upload"
ARTIFACT = f"/api/v1/agent-artifacts/{ID}"


@pytest.fixture
def cli_run(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]):
    def go(server: Server, *argv: str, hosted: bool = False) -> tuple[int, dict[str, Any]]:
        monkeypatch.setenv("MUSEONCLI_UPDATE_CHECK", "0")
        auth = (
            AuthState(api_key="test-only", method=AGENT_CAPABILITY_METHOD, managed_by="agents_host")
            if hosted
            else AuthState(api_key="test-only")
        )
        cfg = Config(
            api_base_url=f"{API}/api/v1",
            auth=auth,
            organization=OrganizationState(id=ORG, name="MuseOn"),
        )
        monkeypatch.setattr(cli, "load_config", lambda: cfg)
        monkeypatch.setattr(
            cli.httpx,
            "AsyncClient",
            lambda **kw: _REAL_CLIENT(**kw, transport=httpx.MockTransport(server)),
        )
        monkeypatch.setattr(sys, "argv", ["museoncli", *argv])
        code = 0
        try:
            cli.main()
        except SystemExit as exited:
            code = int(exited.code or 0)
        return code, json.loads(capsys.readouterr().out)

    return go


def form(request: httpx.Request) -> dict[str, bytes]:
    message = BytesParser(policy=default).parsebytes(
        f"Content-Type: {request.headers['content-type']}\r\n\r\n".encode() + request.content
    )
    return {
        part.get_param("name", header="content-disposition"): part.get_payload(decode=True)
        for part in message.iter_parts()
    }


@pytest.fixture
def report(tmp_path) -> str:
    path = tmp_path / "report.md"
    path.write_text("# Weekly report\n", encoding="utf-8")
    return str(path)


# -- artifacts ---------------------------------------------------------------


def test_upload_is_private_by_default_and_needs_no_yes(cli_run, report) -> None:
    server = Server({("POST", UPLOAD): {"success": True, "data": {"url": "https://org"}}})

    code, result = cli_run(server, "artifacts", "+upload", "--file", report)

    assert code == 0, result
    (sent,) = server.requests
    assert form(sent)["public"] == b"false"


def test_public_upload_without_yes_uploads_nothing(cli_run, report) -> None:
    server = Server({})

    code, result = cli_run(server, "artifacts", "+upload", "--file", report, "--public")

    assert code == cli.EXIT_FAILURE
    assert result["reason"] == "confirmation_required"
    assert "public link" in result["error"]["hint"]
    assert server.requests == []


def test_public_upload_with_yes_publishes(cli_run, report) -> None:
    server = Server({("POST", UPLOAD): {"success": True, "data": {"public_url": "https://p"}}})

    code, result = cli_run(server, "artifacts", "+upload", "--file", report, "--public", "--yes")

    assert code == 0, result
    assert form(server.requests[0])["public"] == b"true"


def test_hosted_agent_keeps_the_public_default_without_yes(cli_run, report) -> None:
    # Mel's report workflow hands out public_url; its behavior must not change.
    server = Server({("POST", UPLOAD): {"success": True, "data": {"public_url": "https://p"}}})

    code, result = cli_run(server, "artifacts", "+upload", "--file", report, hosted=True)

    assert code == 0, result
    assert form(server.requests[0])["public"] == b"true"


def test_runtime_fields_stay_accepted_but_leave_help_and_schema(cli_run, report) -> None:
    server = Server({("POST", UPLOAD): {"success": True, "data": {}}})

    code, result = cli_run(
        server,
        "artifacts",
        "+upload",
        "--file",
        report,
        "--no-public",
        "--artifact-type",
        "cloud_phone_publish_trace",
        "--runtime-context-json",
        '{"turn_id":"t-1"}',
    )

    assert code == 0, result
    sent = form(server.requests[0])
    assert sent["artifact_type"] == b"cloud_phone_publish_trace"
    assert json.loads(sent["runtime_context_json"]) == {"turn_id": "t-1"}
    schema = cli.get_command_spec("artifacts.upload").input_schema["properties"]
    assert not {"artifact_type", "runtime_context", "metadata"} & set(schema)
    help_text = cli.build_parser()._subparsers._group_actions[0].choices["artifacts"]
    rendered = help_text._subparsers._group_actions[0].choices["+upload"].format_help()
    assert "--artifact-type" not in rendered and "--runtime-context" not in rendered


@pytest.mark.parametrize(
    ("command", "write"),
    [
        ("+delete", ("DELETE", f"/api/v1/agent-cli/artifacts/{ID}")),
        ("+share", ("POST", f"/api/v1/agent-cli/artifacts/{ID}/share/enable")),
    ],
)
def test_delete_and_share_without_yes_show_the_artifact_and_write_nothing(
    cli_run, command: str, write: tuple[str, str]
) -> None:
    artifact = {"id": ID, "title": "Weekly report", "is_public": False, "public_url": None}
    server = Server({("GET", ARTIFACT): artifact, write: {"success": True, "data": {}}})

    code, result = cli_run(server, "artifacts", command, "--id", ID)

    assert code == cli.EXIT_FAILURE
    assert result["reason"] == "confirmation_required"
    assert result["preview"]["data"]["artifact"]["title"] == "Weekly report"
    assert server.calls() == [("GET", ARTIFACT)]


def test_delete_with_yes_deletes(cli_run) -> None:
    path = f"/api/v1/agent-cli/artifacts/{ID}"
    server = Server({("DELETE", path): {"success": True, "data": {"artifact": {"id": ID}}}})

    code, result = cli_run(server, "artifacts", "+delete", "--id", ID, "--yes")

    assert code == 0, result
    assert server.calls() == [("DELETE", path)]


# -- AI image post publish settings -----------------------------------------

CONFIG = f"/api/v1/agent-cli/social-accounts/{ID}/publish-config"


def test_turning_approval_off_without_yes_reads_and_writes_nothing(cli_run) -> None:
    server = Server({("GET", CONFIG): {"require_approval_before_publish": True}})

    code, result = cli_run(
        server,
        "ai-slideshow",
        "publish",
        "+update-config",
        "--id",
        ID,
        "--no-require-approval-before-publish",
    )

    assert code == cli.EXIT_FAILURE
    assert result["reason"] == "confirmation_required"
    assert result["preview"]["data"]["current"] == {"require_approval_before_publish": True}
    assert server.writes() == []


def test_a_language_change_needs_no_yes(cli_run) -> None:
    path = f"{CONFIG}/settings"
    server = Server({("PATCH", path): {"success": True, "data": {"result": {}}}})

    code, result = cli_run(
        server, "ai-slideshow", "publish", "+update-config", "--id", ID, "--output-language", "ja"
    )

    assert code == 0, result
    assert server.calls() == [("PATCH", path)]


def test_bulk_config_without_yes_asks_the_server_preview_only(cli_run) -> None:
    preview = "/api/v1/agent-cli/social-accounts/publish-config/settings:batch-preview"
    answer = {
        "domain": "social-account",
        "operation": "config-batch-preview",
        "result": {"dry_run": True, "summary": {"would_update": 1}},
    }
    server = Server({("POST", preview): {"success": True, "data": answer}})

    code, result = cli_run(
        server,
        "ai-slideshow",
        "publish",
        "+bulk-update-config",
        "--ids",
        ID,
        "--output-language",
        "ja",
    )

    assert code == cli.EXIT_FAILURE
    assert result["reason"] == "confirmation_required"
    assert result["preview"]["data"]["server_check"]["summary"] == {"would_update": 1}
    assert server.calls() == [("POST", preview)]


@pytest.mark.parametrize(
    "argv",
    [
        ["ai-slideshow", "publish", "+activate-version", "--id", ID, "--version-id", ID],
        [
            "agentic-campaign",
            "plan",
            "+extra-post",
            "--campaign-id",
            ID,
            "--plan-id",
            ID,
            "--account-id",
            ID,
            "--scheduled-at",
            "2030-01-01T10:00:00+00:00",
            "--idempotency-key",
            "makeup-1",
        ],
        [
            "ai-slideshow",
            "publish",
            "+create-schedule",
            "--id",
            ID,
            "--scheduled-at",
            "2030-01-01T10:00:00Z",
            "--format-id",
            ID,
            "--content-topic-id",
            ID,
        ],
    ],
)
def test_commands_that_schedule_posts_refuse_without_yes(cli_run, argv: list[str]) -> None:
    server = Server({})

    code, result = cli_run(server, *argv)

    assert code == cli.EXIT_FAILURE
    assert result["reason"] == "confirmation_required"
    assert server.requests == []
