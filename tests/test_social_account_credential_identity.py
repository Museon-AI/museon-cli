"""Credentials by Gmail and the credential-identity commands, through dispatch and HTTP."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from tests.test_org_housekeeping_commands import Server, run

ROOT = "/api/v1/agent-cli/pool-accounts/credential-identities"
IDENTITY = "6f0fbee6-50f7-49ba-96c0-e71e8f902c58"
DETAIL = {
    "id": IDENTITY, "email": "someone@gmail.com", "provider": "google", "backup_email": None,
    "has_password": True, "has_totp": True, "second_factor_kind": "totp",
    "login_status": "needs_verification", "source": "feishu_google",
    "created_at": "2026-11-26T00:00:00Z", "updated_at": "2026-11-26T00:00:00Z",
    "registration": None, "accounts": [], "history": [],
}  # fmt: skip


def _server(extra: dict | None = None) -> Server:
    return Server({("GET", f"{ROOT}/lookup"): DETAIL, **(extra or {})})


def _sent(server: Server, method: str, path: str) -> httpx.Request:
    return next(r for r in server.requests if r.method == method and r.url.path == path)


def test_credentials_get_by_gmail_reveals_the_identity_with_a_reason(monkeypatch) -> None:
    revealed = {"identity_id": IDENTITY, "email": "someone@gmail.com", "email_password": "pw",
                "totp_code": "123456"}  # fmt: skip
    server = _server({("POST", f"{ROOT}/{IDENTITY}/reveal"): revealed})
    result = run(
        monkeypatch,
        server,
        [
            "social-account",
            "credentials",
            "+get",
            "--gmail",
            "Someone@gmail.com",
            "--reason",
            "relogin",
        ],
    )
    assert result["data"]["totp_code"] == "123456"
    assert _sent(server, "GET", f"{ROOT}/lookup").url.params["email"] == "Someone@gmail.com"
    body = json.loads(_sent(server, "POST", f"{ROOT}/{IDENTITY}/reveal").content)
    assert body == {"reason": "relogin", "include_totp_secret": False}


def test_totp_code_by_gmail(monkeypatch) -> None:
    server = _server({("POST", f"{ROOT}/{IDENTITY}/totp-code"): {"code": "654321"}})
    result = run(
        monkeypatch,
        server,
        ["social-account", "credentials", "+totp-code", "--gmail", "someone@gmail.com"],
    )
    assert result["data"]["code"] == "654321"


def test_gmail_and_an_account_together_are_refused(monkeypatch) -> None:
    with pytest.raises(ValueError, match="--gmail or an account"):
        run(
            monkeypatch,
            _server(),
            [
                "social-account",
                "credentials",
                "+get",
                "--gmail",
                "a@gmail.com",
                "--platform",
                "yt",
                "--handle",
                "x",
            ],
        )


def test_identity_list_filters_and_never_shows_secrets(monkeypatch) -> None:
    page = {
        "items": [{"id": IDENTITY, "email": "someone@gmail.com", "provider": "google", "has_password": True,
                   "has_totp": False, "has_backup_email": False, "second_factor_kind": "none",
                   "login_status": "needs_verification", "source": "x",
                   "accounts": [{"account_id": "a", "platform": "youtube", "username": "Casey"}],
                   "device_name": "4192 ins", "last_viewed_at": None, "last_viewed_by": None}],
        "total": 1, "page": 1, "page_size": 50,
        "summary": {"identities": 1, "missing_totp": 1, "missing_password": 0, "attention": 1, "unlinked": 0},
    }  # fmt: skip
    server = Server({("GET", ROOT): page})
    result = run(
        monkeypatch,
        server,
        [
            "social-account",
            "credential-identity",
            "+list",
            "--missing",
            "totp",
            "--login-status",
            "needs-verification",
        ],
    )
    params = server.requests[0].url.params
    assert params.get_list("missing") == ["totp"] and params.get_list("login_status") == [
        "needs_verification"
    ]
    row = result["data"]["items"][0]
    assert row == {"gmail": "someone@gmail.com", "has_password": True, "has_2fa": False,
                   "login_status": "needs-verification", "accounts": ["youtube:@Casey"],
                   "phone": "4192 ins", "last_viewed": None}  # fmt: skip
    assert result["page_info"]["total"] == 1


def test_update_reads_secrets_from_files_only(monkeypatch, tmp_path: Path) -> None:
    secret = tmp_path / "pw.txt"
    secret.write_text("new-password\n", encoding="utf-8")
    server = _server({("PATCH", f"{ROOT}/{IDENTITY}"): {**DETAIL, "login_status": "ok"}})
    result = run(
        monkeypatch,
        server,
        ["social-account", "credential-identity", "+update", "--gmail", "someone@gmail.com",
         "--password-file", str(secret), "--login-status", "ok", "--reason", "rotated"],
    )  # fmt: skip
    assert result["data"] == {"gmail": "someone@gmail.com", "login_status": "ok",
                              "changed": ["email_password", "login_status"]}  # fmt: skip
    body = json.loads(_sent(server, "PATCH", f"{ROOT}/{IDENTITY}").content)
    assert body == {"email_password": "new-password", "login_status": "ok", "reason": "rotated"}
    with pytest.raises(ValueError, match="Nothing to change"):
        run(
            monkeypatch,
            _server(),
            ["social-account", "credential-identity", "+update", "--gmail", "someone@gmail.com"],
        )
