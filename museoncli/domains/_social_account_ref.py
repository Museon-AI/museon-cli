"""Shared handle-first social account reference parsing and organization-scoped resolution.

Allows CLI commands to address social accounts by human/LLM-friendly handles
(``--account ig:@wren.designer`` or ``--platform instagram --handle @wren.designer``)
while staying 100% backward-compatible with canonical UUIDs (``--id`` / ``--account-id``).
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any
from uuid import UUID

from museoncli.execution import CommandContext, agent_domain_result

PLATFORM_ALIASES: dict[str, str] = {
    "tk": "tiktok",
    "tt": "tiktok",
    "tiktok": "tiktok",
    "ig": "instagram",
    "insta": "instagram",
    "instagram": "instagram",
    "yt": "youtube",
    "youtube": "youtube",
    "fb": "facebook",
    "facebook": "facebook",
    "x": "x",
    "twitter": "x",
    "li": "linkedin",
    "linkedin": "linkedin",
    "th": "threads",
    "threads": "threads",
}


def normalize_platform(raw: str) -> str:
    text = raw.strip().lower()
    if not text:
        raise ValueError("Platform cannot be empty.")
    return PLATFORM_ALIASES.get(text, text)


def normalize_handle(raw: str) -> str:
    text = raw.strip().lstrip("@").strip()
    if not text:
        raise ValueError("Handle cannot be empty.")
    return text


def is_uuid(raw: str | None) -> bool:
    if not raw or not isinstance(raw, str):
        return False
    try:
        UUID(raw.strip())
    except ValueError:
        return False
    return True


def parse_account_ref(raw: str, *, flag: str = "--account") -> dict[str, str]:
    """Parse ``<platform>:<handle>`` (e.g. ``ig:@wren.designer``) into normalized parts."""
    text = raw.strip()
    if ":" not in text:
        raise ValueError(
            f"Invalid {flag} value {raw!r}; expected '<platform>:<handle>' "
            "(e.g. 'ig:@wren.designer' or 'tiktok:@demo')."
        )
    raw_platform, raw_handle = text.split(":", 1)
    if not raw_platform.strip() or not raw_handle.strip().lstrip("@").strip():
        raise ValueError(
            f"Invalid {flag} value {raw!r}; expected '<platform>:<handle>' "
            "(e.g. 'ig:@wren.designer' or 'tiktok:@demo')."
        )
    return {
        "platform": normalize_platform(raw_platform),
        "handle": normalize_handle(raw_handle),
    }


def _match_exact_org_accounts(
    items: list[dict[str, Any]], *, platform: str, handle: str
) -> list[dict[str, Any]]:
    want_plat = normalize_platform(platform)
    want_handle = normalize_handle(handle).casefold()
    matched: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in items:
        if not isinstance(item, dict):
            continue
        item_id = str(item.get("id") or "").strip()
        if not item_id or item_id in seen:
            continue
        item_plat = normalize_platform(str(item.get("platform") or ""))
        raw_user = str(item.get("username") or item.get("handle") or "").strip().lstrip("@")
        if item_plat == want_plat and raw_user.casefold() == want_handle:
            seen.add(item_id)
            matched.append(item)
    return matched


async def resolve_org_account_ids_batch(
    ctx: CommandContext,
    refs: Iterable[tuple[str, str]],
) -> dict[tuple[str, str], str]:
    """Resolve `(platform, handle)` pairs inside the selected organization via batch lookup."""
    by_platform: dict[str, list[str]] = {}
    ordered_keys: list[tuple[str, str]] = []
    seen_keys: set[tuple[str, str]] = set()
    for raw_plat, raw_handle in refs:
        plat = normalize_platform(raw_plat)
        handle = normalize_handle(raw_handle)
        key = (plat, handle.casefold())
        if key not in seen_keys:
            seen_keys.add(key)
            ordered_keys.append(key)
            by_platform.setdefault(plat, []).append(handle.casefold())

    if not ordered_keys:
        return {}

    fetched_by_platform: dict[str, list[dict[str, Any]]] = {}
    for plat, handles in by_platform.items():
        plat_items: list[dict[str, Any]] = []
        for idx in range(0, len(handles), 100):
            chunk = handles[idx : idx + 100]
            data = agent_domain_result(
                await ctx.api_data(
                    ctx.cfg,
                    "GET",
                    "/agent-cli/social-accounts",
                    params={
                        "platform": plat,
                        "search_terms": chunk,
                        "page_size": min(200, max(20, len(chunk) * 3)),
                    },
                )
            )
            items = data.get("items") if isinstance(data, dict) else []
            if isinstance(items, list):
                plat_items.extend(item for item in items if isinstance(item, dict))
        fetched_by_platform[plat] = plat_items

    resolved: dict[tuple[str, str], str] = {}
    for plat, norm_handle in ordered_keys:
        matches = _match_exact_org_accounts(
            fetched_by_platform.get(plat, []), platform=plat, handle=norm_handle
        )
        if not matches:
            raise ValueError(
                f"Social account not found in the selected organization: {plat}:@{norm_handle}. "
                "Verify the handle/platform or select the right org with --org."
            )
        if len(matches) > 1:
            candidates = ", ".join(f"{m.get('username')} ({m.get('id')})" for m in matches[:5])
            raise ValueError(
                f"Multiple social accounts match {plat}:@{norm_handle} ({candidates}); "
                "pass --id <uuid> to disambiguate."
            )
        resolved[(plat, norm_handle)] = str(matches[0]["id"])
    return resolved


async def resolve_org_account_id(
    ctx: CommandContext,
    *,
    account_id: str | None = None,
    account: str | None = None,
    platform: str | None = None,
    handle: str | None = None,
) -> str:
    """Resolve one organization-scoped social account target to its canonical UUID."""
    if account_id:
        return str(account_id).strip()
    if account:
        ref = parse_account_ref(account)
        resolved = await resolve_org_account_ids_batch(ctx, [(ref["platform"], ref["handle"])])
        return resolved[(ref["platform"], ref["handle"].casefold())]
    if platform and handle:
        plat = normalize_platform(platform)
        clean_handle = normalize_handle(handle)
        resolved = await resolve_org_account_ids_batch(ctx, [(plat, clean_handle)])
        return resolved[(plat, clean_handle.casefold())]
    raise ValueError(
        "Specify an account via --account <platform>:<handle>, "
        "(--platform <platform> --handle <handle>), or --id <uuid>."
    )
