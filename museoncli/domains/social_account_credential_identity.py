"""The credential vault by login identity, staff only (the admin 凭据库 page).

``credential-identity +list`` is the vault at a glance: each Gmail / email identity with which
secrets it holds, its login status, the accounts that sign in with it, their phone and who last
looked; filters find what needs fixing (no 2FA, needs verification, no account yet).
``+get --gmail`` is one identity without secrets; the secrets themselves come from
``credentials +get --gmail`` (audited). ``+update`` changes the login status or rotates
secrets, read from files so they never sit in shell history.
Routes: ``/agent-cli/pool-accounts/credential-identities/*``.
"""

from __future__ import annotations

from typing import Any

from museoncli.domains._model import CommandSpec
from museoncli.domains.social_account_registration import _read, _spec
from museoncli.execution import CommandContext, agent_domain_result

ROOT = "/agent-cli/pool-accounts/credential-identities"
STATUSES = ("ok", "needs-verification", "recaptcha-blocked", "locked", "unknown")
EXECUTORS: dict[str, Any] = {}
GMAIL = {
    "type": "string",
    "minLength": 3,
    "maxLength": 320,
    "description": "The login identity's Gmail / email address (case does not matter).",
}
SECRET_FILES = {
    "password_file": ("email_password", "File holding the new mailbox password."),
    "totp_secret_file": ("totp_secret", "File holding the new 2FA seed (or the raw 2FA text)."),
    "backup_password_file": ("backup_password", "File holding the backup mailbox's password."),
}


async def _call(ctx: CommandContext, method: str, path: str, **kwargs: Any) -> Any:
    return agent_domain_result(await ctx.api_data(ctx.cfg, method, ROOT + path, **kwargs))


async def _lookup(ctx: CommandContext, gmail: str) -> dict[str, Any]:
    return await _call(ctx, "GET", "/lookup", params={"email": gmail})


def _row(r: dict[str, Any]) -> dict[str, Any]:
    return {
        "gmail": r["email"],
        "has_password": r["has_password"],
        "has_2fa": r["has_totp"],
        "login_status": r["login_status"].replace("_", "-"),
        "accounts": [f"{a['platform']}:@{a['username']}" for a in r["accounts"]],
        "phone": r.get("device_name"),
        "last_viewed": (
            {"by": r.get("last_viewed_by"), "at": r["last_viewed_at"]}
            if r.get("last_viewed_at")
            else None
        ),
    }


async def _list(ctx: CommandContext, a: dict[str, Any]) -> tuple[Any, list[str], list[str]]:
    page = await _call(
        ctx,
        "GET",
        "",
        params={
            k: v
            for k, v in {
                "search": a.get("search"),
                "login_status": [s.replace("-", "_") for s in a.get("login_status", [])] or None,
                "missing": a.get("missing") or None,
                "unlinked": "true" if a.get("unlinked") else None,
                "batch_id": a.get("batch_id"),
                "page": a.get("page", 1),
                "page_size": a.get("page_size", 50),
            }.items()
            if v is not None
        },
    )
    data = {
        "summary": page["summary"],
        "items": [_row(r) for r in page["items"]],
        "pagination": {
            "page": page["page"],
            "page_size": page["page_size"],
            "total": page["total"],
            "has_more": page["page"] * page["page_size"] < page["total"],
        },
    }
    return data, [], ["credentials +get --gmail <gmail> --reason <why> reveals one identity."]


async def _get(ctx: CommandContext, a: dict[str, Any]) -> tuple[Any, list[str], list[str]]:
    d = await _lookup(ctx, a["gmail"])
    data = {
        "gmail": d["email"],
        "backup_email": d.get("backup_email"),
        "has_password": d["has_password"],
        "has_2fa": d["has_totp"],
        "login_status": d["login_status"].replace("_", "-"),
        "registration": d.get("registration"),
        "accounts": d["accounts"],
        "history": d["history"],
    }
    return data, [], []


async def _update(ctx: CommandContext, a: dict[str, Any]) -> tuple[Any, list[str], list[str]]:
    d = await _lookup(ctx, a["gmail"])
    body: dict[str, Any] = {}
    for flag, (field, _) in SECRET_FILES.items():
        if a.get(flag):
            body[field] = _read(a[flag], flag="--" + flag.replace("_", "-")).strip()
    if "backup_email" in a:
        body["backup_email"] = a["backup_email"]
    if a.get("login_status"):
        body["login_status"] = a["login_status"].replace("-", "_")
    if a.get("reason"):
        body["reason"] = a["reason"]
    if not set(body) - {"reason"}:
        raise ValueError(
            "Nothing to change: give --login-status, --backup-email or a --*-file with a new secret."
        )
    saved = await _call(ctx, "PATCH", f"/{d['id']}", json_body=body)
    changed = sorted(set(body) - {"reason"})
    return (
        {
            "gmail": saved["email"],
            "login_status": saved["login_status"].replace("_", "-"),
            "changed": changed,
        },
        [],
        [],
    )


def specs() -> list[CommandSpec]:
    return [
        _spec(
            "credential-identity",
            "list",
            summary=(
                "The credential vault by login identity: each Gmail with whether it has a "
                "password and 2FA, its login status, the accounts that sign in with it, their "
                "phone and who last viewed it. Never returns secrets. Filters find what needs "
                "fixing: --missing totp, --login-status needs-verification, --unlinked."
            ),
            properties={
                "search": {
                    "type": "string",
                    "maxLength": 200,
                    "description": "Gmail, account username or phone name contains this.",
                },
                "login_status": {
                    "type": "array",
                    "items": {"type": "string", "enum": list(STATUSES)},
                    "description": "Only these login statuses (repeat).",
                },
                "missing": {
                    "type": "array",
                    "items": {"type": "string", "enum": ["password", "totp"]},
                    "description": "Only identities missing this secret (repeat).",
                },
                "unlinked": {
                    "type": "boolean",
                    "description": "Only identities no account uses yet.",
                },
                "batch_id": {
                    "type": "string",
                    "format": "uuid",
                    "description": "Only Gmails of this registration batch.",
                },
                "page": {"type": "integer", "minimum": 1, "description": "Page number, from 1."},
                "page_size": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 200,
                    "description": "Identities per page (1-200, default 50).",
                },
            },
            run=_list,
            executors=EXECUTORS,
            example="museoncli social-account credential-identity +list --missing totp",
            output="data.summary, data.items (gmail, has_password, has_2fa, login_status, accounts, phone, last_viewed), page_info.",
        ),
        _spec(
            "credential-identity",
            "get",
            summary=(
                "One login identity without secrets: backup email, which secrets "
                "exist, login status, registration batch, the accounts that sign in with it "
                "and who viewed or changed it. Secrets: credentials +get --gmail."
            ),
            properties={"gmail": GMAIL},
            required=("gmail",),
            run=_get,
            executors=EXECUTORS,
            example="museoncli social-account credential-identity +get --gmail someone@gmail.com",
            output="data: gmail, backup_email, has_password, has_2fa, login_status, registration, accounts, history.",
        ),
        _spec(
            "credential-identity",
            "update",
            summary=(
                "Set a login identity's login status, or rotate its mailbox password, 2FA "
                "seed or backup mailbox. New secrets are read from files (never flags); the "
                "old values stay in encrypted history and the change is audited."
            ),
            properties={
                "gmail": GMAIL,
                "login_status": {
                    "type": "string",
                    "enum": list(STATUSES),
                    "description": "The identity's login status.",
                },
                "backup_email": {
                    "type": "string",
                    "maxLength": 320,
                    "description": "New backup email.",
                },
                **{
                    flag: {"type": "string", "description": text}
                    for flag, (_, text) in SECRET_FILES.items()
                },
                "reason": {
                    "type": "string",
                    "maxLength": 200,
                    "description": "Why; recorded in the audit log.",
                },
            },
            required=("gmail",),
            run=_update,
            risk="write",
            executors=EXECUTORS,
            example=(
                "museoncli social-account credential-identity +update --gmail someone@gmail.com "
                "--login-status locked --reason 'checkpoint on login'"
            ),
            output="data: gmail, login_status, changed.",
        ),
    ]
