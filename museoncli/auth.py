from __future__ import annotations

import time
import webbrowser
from dataclasses import asdict
from datetime import datetime
from sys import stderr
from typing import Any

import httpx

from museoncli import __version__
from museoncli.config import (
    AuthState,
    Config,
    OrganizationState,
    PendingAuthState,
    save_config,
)

AGENT_CLI_API_SCOPE = "agent_cli.access"
# The organization a request addresses: the selected one or --organization-id.
# Distinct from X-Museon-Organization-Id, which only attributes agent usage.
ORGANIZATION_HEADER = "X-Organization-Id"


async def run_web_approval_login(
    *,
    config: Config,
    timeout_seconds: int = 300,
    open_browser: bool = True,
    poll_interval_seconds: float = 2.0,
) -> dict[str, Any]:
    _require_user_managed_auth(config)
    start = await begin_web_approval(config=config)
    verification_url = _verification_url(start)
    print(f"Open this URL to authorize Museon CLI:\n{verification_url}", file=stderr, flush=True)
    user_code = start.get("user_code")
    if user_code:
        print(f"Code: {user_code}", file=stderr, flush=True)
    if open_browser:
        webbrowser.open(verification_url)

    return await poll_web_approval_until_terminal(
        config=config,
        device_code=str(start["device_code"]),
        timeout_seconds=timeout_seconds,
        poll_interval_seconds=poll_interval_seconds,
        server_poll_interval_seconds=float(start.get("interval") or 0),
        clear_pending=True,
    )


async def start_web_approval_login(*, config: Config) -> dict[str, Any]:
    _require_user_managed_auth(config)
    start = await begin_web_approval(config=config)
    expires_in = int(start.get("expires_in") or 0)
    expires_at = int(time.time()) + expires_in if expires_in else None
    config.pending_auth = PendingAuthState(
        device_code=str(start["device_code"]),
        user_code=_optional_text(start.get("user_code")),
        verification_uri=_optional_text(start.get("verification_uri")),
        verification_uri_complete=_optional_text(start.get("verification_uri_complete")),
        expires_at=expires_at,
        interval=float(start.get("interval") or 0) or None,
    )
    save_config(config)
    return {
        "authenticated": False,
        "status": "pending",
        "verification_uri": config.pending_auth.verification_uri,
        "verification_uri_complete": config.pending_auth.verification_uri_complete,
        "user_code": config.pending_auth.user_code,
        "expires_at": config.pending_auth.expires_at,
        "expires_in": expires_in,
        "interval": config.pending_auth.interval,
    }


async def finish_pending_web_approval_login(
    *,
    config: Config,
    wait: bool = False,
    timeout_seconds: int = 300,
    poll_interval_seconds: float = 2.0,
) -> dict[str, Any]:
    _require_user_managed_auth(config)
    pending = config.pending_auth
    device_code = pending.device_code
    if not device_code:
        raise RuntimeError("No pending Museon CLI authorization. Run `museoncli auth start` first.")
    if pending.expires_at and pending.expires_at <= int(time.time()):
        config.pending_auth = PendingAuthState()
        save_config(config)
        return {"authenticated": False, "status": "expired"}
    if wait and timeout_seconds > 0:
        return await poll_web_approval_until_terminal(
            config=config,
            device_code=device_code,
            timeout_seconds=timeout_seconds,
            poll_interval_seconds=poll_interval_seconds,
            server_poll_interval_seconds=pending.interval or 0,
            clear_pending=True,
        )
    poll = await poll_web_approval_once(config=config, device_code=device_code)
    status_value = str(poll.get("status") or "")
    if status_value == "pending":
        return {
            "authenticated": False,
            "status": "pending",
            "verification_uri": pending.verification_uri,
            "verification_uri_complete": pending.verification_uri_complete,
            "user_code": pending.user_code,
            "expires_at": pending.expires_at,
        }
    return complete_web_approval_poll(config=config, poll=poll, clear_pending=True)


async def begin_web_approval(*, config: Config) -> dict[str, Any]:
    start = await api_post_public(
        config=config,
        path="/agent-cli/auth/device/start",
        json_body={
            "requested_organization_id": config.organization.id,
            "requested_scopes": [AGENT_CLI_API_SCOPE],
        },
    )
    device_code = str(start.get("device_code") or "")
    if not device_code:
        raise RuntimeError("CLI authorization did not return a device code.")
    if not _verification_url(start):
        raise RuntimeError("CLI authorization did not return a verification URL.")
    return start


async def poll_web_approval_until_terminal(
    *,
    config: Config,
    device_code: str,
    timeout_seconds: int,
    poll_interval_seconds: float,
    server_poll_interval_seconds: float = 0,
    clear_pending: bool = False,
) -> dict[str, Any]:
    deadline = time.monotonic() + timeout_seconds
    effective_poll_interval = server_poll_interval_seconds or poll_interval_seconds
    while True:
        if time.monotonic() >= deadline:
            raise RuntimeError("Timed out waiting for CLI authorization.")
        poll = await poll_web_approval_once(config=config, device_code=device_code)
        status_value = str(poll.get("status") or "")
        if status_value == "pending":
            await _sleep(effective_poll_interval)
            continue
        return complete_web_approval_poll(config=config, poll=poll, clear_pending=clear_pending)


async def poll_web_approval_once(*, config: Config, device_code: str) -> dict[str, Any]:
    return await api_get_public(
        config=config,
        path="/agent-cli/auth/device/poll",
        params={"device_code": device_code},
    )


def complete_web_approval_poll(
    *,
    config: Config,
    poll: dict[str, Any],
    clear_pending: bool,
) -> dict[str, Any]:
    status_value = str(poll.get("status") or "")
    if status_value == "approved":
        api_key = str(poll.get("api_key") or "")
        if not api_key:
            raise RuntimeError("CLI authorization completed without an API key.")
        user = _safe_user(poll.get("user"))
        credential_expires_at = _timestamp(poll.get("credential_expires_at"))
        config.auth = AuthState(
            api_key=api_key,
            expires_at=credential_expires_at,
            user=user,
        )
        organization = approved_organization(poll)
        if organization.id:
            config.organization = organization
        if clear_pending:
            config.pending_auth = PendingAuthState()
        save_config(config)
        return {
            "authenticated": True,
            "status": "approved",
            "auth_method": "api_key",
            "user": user,
            "organization": asdict(organization) if organization.id else None,
            "key_prefix": poll.get("key_prefix"),
            "credential_expires_at": poll.get("credential_expires_at"),
        }
    if clear_pending and status_value in {"consumed", "expired", "denied"}:
        config.pending_auth = PendingAuthState()
        save_config(config)
    if status_value == "consumed":
        raise RuntimeError("This CLI authorization was already used. Run auth start again.")
    if status_value == "expired":
        raise RuntimeError("CLI authorization expired. Run auth start again.")
    if status_value == "denied":
        raise RuntimeError("CLI authorization was denied.")
    raise RuntimeError(f"Unexpected CLI authorization status: {status_value or 'unknown'}")


async def api_get_public(
    *,
    config: Config,
    path: str,
    params: dict[str, Any] | None = None,
) -> dict[str, Any]:
    async with httpx.AsyncClient(timeout=30) as client:
        response = await client.get(
            f"{config.api_base_url.rstrip('/')}{path}",
            params=params,
        )
    if response.status_code >= 400:
        raise RuntimeError(f"API request failed: HTTP {response.status_code} {response.text[:200]}")
    payload = response.json()
    return payload.get("data") if isinstance(payload, dict) and "data" in payload else payload


async def api_post_public(
    *,
    config: Config,
    path: str,
    json_body: dict[str, Any] | None = None,
) -> dict[str, Any]:
    async with httpx.AsyncClient(timeout=30) as client:
        response = await client.post(
            f"{config.api_base_url.rstrip('/')}{path}",
            json=json_body,
        )
    if response.status_code >= 400:
        raise RuntimeError(f"API request failed: HTTP {response.status_code} {response.text[:200]}")
    payload = response.json()
    return payload.get("data") if isinstance(payload, dict) and "data" in payload else payload


def approved_organization(poll: dict[str, Any]) -> OrganizationState:
    """The organization an approved login is for."""
    organization = poll.get("organization")
    if isinstance(organization, dict) and organization.get("id"):
        return OrganizationState(id=organization.get("id"), name=organization.get("name"))
    return OrganizationState()


def auth_headers(config: Config) -> dict[str, str]:
    if not config.auth.api_key or config.auth.is_expired():
        return {}
    headers = {"X-API-KEY": config.auth.api_key}
    headers["X-CLI-Version"] = __version__
    if config.organization.id:
        headers[ORGANIZATION_HEADER] = config.organization.id
    headers.update(_usage_context_headers(config))
    return headers


def _require_user_managed_auth(config: Config) -> None:
    if config.auth.is_host_managed():
        raise RuntimeError("managed_auth")


def _usage_context_headers(config: Config) -> dict[str, str]:
    runtime_context = config.runtime_context if isinstance(config.runtime_context, dict) else {}
    conversation_id = _optional_text(runtime_context.get("conversation_id"))
    sandbox_id = _optional_text(runtime_context.get("sandbox_id"))
    actor_id = _optional_text(runtime_context.get("actor_id"))
    organization_id = _optional_text(runtime_context.get("organization_id"))

    headers: dict[str, str] = {}
    if conversation_id:
        headers["X-Museon-Conversation-Id"] = conversation_id
        headers["X-Museon-Usage-Business-Type"] = "agent_session"
        headers["X-Museon-Usage-Business-Id"] = conversation_id
    if sandbox_id:
        headers["X-Museon-Sandbox-Id"] = sandbox_id
    if actor_id:
        headers["X-Museon-Actor-Id"] = actor_id
    if organization_id:
        headers["X-Museon-Organization-Id"] = organization_id
    return headers


def caller_is_staff(config: Config | None) -> bool:
    """Fail-closed check: True only when an active local credential is verified staff."""
    if config is None or not auth_headers(config):
        return False
    user = config.auth.user
    return isinstance(user, dict) and user.get("is_staff") is True


def caller_is_hosted_agent(config: Config | None) -> bool:
    """Fail-closed check: True only for an active credential a Museon agents host manages."""
    if config is None or not auth_headers(config):
        return False
    return config.auth.is_host_managed()


def _safe_user(user: dict[str, Any] | None) -> dict[str, Any] | None:
    if not isinstance(user, dict):
        return None
    safe: dict[str, Any] = {"id": user.get("id"), "email": user.get("email")}
    if isinstance(user.get("is_staff"), bool):
        safe["is_staff"] = user["is_staff"]
    return safe


def _verification_url(start: dict[str, Any]) -> str:
    return str(start.get("verification_uri_complete") or start.get("verification_uri") or "")


def _optional_text(value: Any) -> str | None:
    text = str(value or "").strip()
    return text or None


def _timestamp(value: Any) -> int | None:
    text = _optional_text(value)
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return int(parsed.timestamp())


async def _sleep(seconds: float) -> None:
    import asyncio

    await asyncio.sleep(seconds)
