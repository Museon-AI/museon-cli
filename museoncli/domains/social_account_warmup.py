"""Multi-tenant cloud-phone account warmup, health checks, and ready-account failover.

All commands are organization-scoped (`--organization-id` or the selected organization):
- ``warmup``: plan today's device-grouped queue, record single or batch warmup runs, read history and summary.
- ``warmup-policy``: read or update per-organization platform/niche readiness thresholds and tag rules.
- ``health``: list or inspect readiness state, record passive/device-probe checks, report publish failures.
- ``ready``: list ready backup accounts, atomically claim a lease, confirm takeover, or release a lease.

Routes: ``/agent-cli/social-accounts/{warmup,health,ready,...}``.
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from museoncli.domains._model import CommandSpec, Domain, RiskLevel
from museoncli.domains._shared import _direct_output_schema, _load_structured_args
from museoncli.domains._social_account_ref import (
    is_uuid,
    normalize_handle,
    normalize_platform,
    parse_account_ref,
    resolve_org_account_id,
    resolve_org_account_ids_batch,
)
from museoncli.envelopes import direct_api_envelope
from museoncli.execution import CommandContext, agent_domain_result

ROOT = "/agent-cli/social-accounts"
PLATFORMS = ("instagram", "youtube", "facebook", "tiktok")
POLICY_PLATFORMS = (*PLATFORMS, "*")
WARMUP_MODES = ("zero-interaction", "authorized-likes", "passive-browse")
WARMUP_STATUSES = (
    "completed",
    "partial",
    "logged-out",
    "safety-blocked",
    "identity-mismatch",
    "identity-unverified",
    "app-broken",
    "env-failed",
    "failed",
)
HEALTH_DEPTHS = ("passive", "device-probe")
HEALTH_VERDICTS = ("healthy", "degraded", "unhealthy", "blocked")
HEALTH_FILTERS = (*HEALTH_VERDICTS, "unknown")
READINESS_STATUSES = (
    "warming",
    "ready",
    "reserved",
    "in-use",
    "degraded",
    "quarantined",
    "retired",
)
READINESS_TIERS = ("nurtured", "warmed")
FAILURE_REASONS = (
    "logged-out",
    "verification-required",
    "banned",
    "identity-mismatch",
    "app-broken",
    "cloud-phone-missing",
    "shadowban",
    "other",
)
MAX_BULK = 200
EXAMPLE_UUID = "00000000-0000-4000-8000-000000000001"
EXAMPLE_TASK = "00000000-0000-4000-8000-000000000042"
EXAMPLE_LEASE = "00000000-0000-4000-8000-000000000099"

EXECUTORS: dict[str, Any] = {}
Run = Callable[[CommandContext, dict[str, Any]], Awaitable[tuple[Any, list[str], list[str]]]]


def _snake(value: str | None) -> str | None:
    if value is None:
        return None
    return value.strip().replace("-", "_")


async def _call(
    ctx: CommandContext,
    method: str,
    path: str,
    *,
    params: dict[str, Any] | None = None,
    body: dict[str, Any] | None = None,
) -> Any:
    return agent_domain_result(
        await ctx.api_data(
            ctx.cfg,
            method,
            ROOT + path,
            params={k: v for k, v in (params or {}).items() if v is not None} or None,
            json_body=body,
        )
    )


def _normalize_run_payload(row: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {
        "pool_account_id": row.get("pool_account_id") or row.get("id") or row.get("account_id"),
        "platform": row["platform"],
        "idempotency_key": row["idempotency_key"],
        "status": _snake(str(row["status"])),
        "mode": _snake(str(row.get("mode", "zero-interaction"))),
        "terminated_reason": row.get("terminated_reason") or "",
        "identity_verified": bool(row.get("identity_verified", False)),
        "search_count": int(row.get("search_count", 0)),
        "browse_count": int(row.get("browse_count", 0)),
        "likes_verified": int(row.get("likes_verified", 0)),
        "duration_seconds": int(row.get("duration_seconds", 0)),
        "keywords_used": list(row.get("keywords_used") or []),
        "niche_tags": list(row.get("niche_tags") or []),
    }
    for optional in (
        "run_date",
        "batch_id",
        "expected_handle",
        "actual_handle",
        "device_id",
        "provider_device_id",
        "artifact_id",
        "evidence_uri",
        "detail_payload",
        "started_at",
        "completed_at",
    ):
        if row.get(optional) not in (None, ""):
            out[optional] = row[optional]
    return out


# -- executors ---------------------------------------------------------------------------


async def _plan_queue(ctx: CommandContext, a: dict[str, Any]) -> tuple[Any, list[str], list[str]]:
    data = await _call(
        ctx,
        "GET",
        "/warmup/plan-queue",
        params={
            "platform": a.get("platform"),
            "niche_tag": a.get("niche_tag"),
            "only_not_ready": "false" if a.get("include_ready") else "true",
            "run_date": a.get("run_date"),
        },
    )
    steps = [
        "Feed data.phones into cloud-phone-account-warmup, then submit results with warmup +bulk-record."
    ]
    return data, [], steps


async def _warmup_record(
    ctx: CommandContext, a: dict[str, Any]
) -> tuple[Any, list[str], list[str]]:
    row = dict(a)
    if not row.get("id") and not row.get("account_id") and not row.get("pool_account_id"):
        if row.get("account"):
            ref = parse_account_ref(str(row["account"]))
            row.setdefault("platform", ref["platform"])
            row["id"] = await resolve_org_account_id(ctx, account=str(row["account"]))
        else:
            row["id"] = await resolve_org_account_id(
                ctx,
                platform=row.get("platform"),
                handle=row.get("handle"),
            )
    run_body = _normalize_run_payload(row)
    data = await _call(
        ctx,
        "POST",
        "/warmup/runs",
        body={"runs": [run_body], "source": _snake(a.get("source", "skill-warmup"))},
    )
    return (
        data,
        [],
        [
            "Inspect updated readiness with social-account health +get --account <platform>:<handle>."
        ],
    )


async def _warmup_bulk_record(
    ctx: CommandContext, a: dict[str, Any]
) -> tuple[Any, list[str], list[str]]:
    raw_rows = [dict(row) for row in a["runs"]]
    pending_refs: list[tuple[str, str]] = []
    parsed_refs: list[tuple[str, str] | None] = []
    for row in raw_rows:
        if row.get("pool_account_id") or row.get("id") or row.get("account_id"):
            parsed_refs.append(None)
            continue
        if row.get("account"):
            ref = parse_account_ref(str(row["account"]))
            row.setdefault("platform", ref["platform"])
            pair = (ref["platform"], ref["handle"].casefold())
            pending_refs.append((ref["platform"], ref["handle"]))
            parsed_refs.append(pair)
        elif row.get("platform") and row.get("handle"):
            plat = normalize_platform(str(row["platform"]))
            handle = normalize_handle(str(row["handle"]))
            row["platform"] = plat
            pair = (plat, handle.casefold())
            pending_refs.append((plat, handle))
            parsed_refs.append(pair)
        else:
            parsed_refs.append(None)

    if pending_refs:
        resolved = await resolve_org_account_ids_batch(ctx, pending_refs)
        for row, pair in zip(raw_rows, parsed_refs):
            if pair is not None:
                row["account_id"] = resolved[pair]

    runs = [_normalize_run_payload(row) for row in raw_rows]
    data = await _call(
        ctx,
        "POST",
        "/warmup/runs",
        body={"runs": runs, "source": _snake(a.get("source", "skill-warmup"))},
    )
    return data, [], ["Check readiness summary with social-account warmup +summary."]


async def _warmup_history(
    ctx: CommandContext, a: dict[str, Any]
) -> tuple[Any, list[str], list[str]]:
    account_id = a.get("id")
    platform = a.get("platform")
    if not account_id and (a.get("account") or a.get("handle")):
        if a.get("account"):
            ref = parse_account_ref(str(a["account"]))
            platform = platform or ref["platform"]
            account_id = await resolve_org_account_id(ctx, account=str(a["account"]))
        else:
            account_id = await resolve_org_account_id(
                ctx, platform=platform, handle=a.get("handle")
            )
    data = await _call(
        ctx,
        "GET",
        "/warmup/runs",
        params={
            "account_id": account_id,
            "platform": platform,
            "status": _snake(a.get("status")),
            "page": a.get("page", 1),
            "page_size": a.get("page_size", 50),
        },
    )
    return data, [], []


async def _warmup_summary(
    ctx: CommandContext, a: dict[str, Any]
) -> tuple[Any, list[str], list[str]]:
    data = await _call(ctx, "GET", "/warmup/summary", params={"platform": a.get("platform")})
    return data, [], []


async def _policy_get(ctx: CommandContext, a: dict[str, Any]) -> tuple[Any, list[str], list[str]]:
    data = await _call(
        ctx,
        "GET",
        "/warmup/policy",
        params={"platform": a.get("platform"), "niche_tag": a.get("niche_tag")},
    )
    return data, [], []


async def _policy_set(ctx: CommandContext, a: dict[str, Any]) -> tuple[Any, list[str], list[str]]:
    body = {k: v for k, v in a.items() if k != "organization_id"}
    data = await _call(ctx, "PUT", "/warmup/policy", body=body)
    return data, [], []


async def _health_list(ctx: CommandContext, a: dict[str, Any]) -> tuple[Any, list[str], list[str]]:
    data = await _call(
        ctx,
        "GET",
        "/health",
        params={
            "platform": a.get("platform"),
            "health_status": _snake(a.get("health_status")),
            "readiness_status": _snake(a.get("readiness_status")),
            "niche_tag": a.get("niche_tag"),
            "page": a.get("page", 1),
            "page_size": a.get("page_size", 50),
        },
    )
    return data, [], []


async def _health_get(ctx: CommandContext, a: dict[str, Any]) -> tuple[Any, list[str], list[str]]:
    account_id = await resolve_org_account_id(
        ctx,
        account_id=a.get("id"),
        account=a.get("account"),
        platform=a.get("platform"),
        handle=a.get("handle"),
    )
    data = await _call(ctx, "GET", f"/{account_id}/health")
    return data, [], []


async def _health_check(ctx: CommandContext, a: dict[str, Any]) -> tuple[Any, list[str], list[str]]:
    account_id = await resolve_org_account_id(
        ctx,
        account_id=a.get("id"),
        account=a.get("account"),
        platform=a.get("platform"),
        handle=a.get("handle"),
    )
    body: dict[str, Any] = {
        "check_depth": _snake(a.get("depth", "passive")),
        "source": _snake(a.get("source", "health-check")),
    }
    if a.get("verdict"):
        body["verdict"] = _snake(a["verdict"])
    if "identity_verified" in a:
        body["identity_verified"] = bool(a["identity_verified"])
    if a.get("actual_handle"):
        body["actual_handle"] = a["actual_handle"]
    if a.get("blocking_reason"):
        body["blocking_reasons"] = list(a["blocking_reason"])
    if a.get("failure_reason"):
        body["failure_reason"] = _snake(a["failure_reason"])
    if a.get("evidence_uri"):
        body["evidence_uri"] = a["evidence_uri"]
    if a.get("artifact_id"):
        body["artifact_id"] = a["artifact_id"]
    data = await _call(ctx, "POST", f"/{account_id}/health/check", body=body)
    return data, [], []


async def _health_report_failure(
    ctx: CommandContext, a: dict[str, Any]
) -> tuple[Any, list[str], list[str]]:
    account_id = await resolve_org_account_id(
        ctx,
        account_id=a.get("id"),
        account=a.get("account"),
        platform=a.get("platform"),
        handle=a.get("handle"),
    )
    body: dict[str, Any] = {
        "reason": _snake(a["reason"]),
        "detail": a.get("detail", ""),
        "source": _snake(a.get("source", "publish-skill")),
    }
    if a.get("for_task_id"):
        body["task_id"] = a["for_task_id"]
    for key in ("artifact_id", "evidence_uri"):
        if a.get(key):
            body[key] = a[key]
    data = await _call(ctx, "POST", f"/{account_id}/health/report-failure", body=body)
    return (
        data,
        [],
        [
            "Pick a ready replacement with social-account ready +claim --platform <platform> --idempotency-key <key>."
        ],
    )


async def _ready_list(ctx: CommandContext, a: dict[str, Any]) -> tuple[Any, list[str], list[str]]:
    data = await _call(
        ctx,
        "GET",
        "/ready",
        params={
            "platform": a["platform"],
            "niche_tag": a.get("niche_tag"),
            "tier": a.get("tier"),
            "min_score": a.get("min_score"),
            "exclude_device_id": a.get("exclude_device_id"),
            "page": a.get("page", 1),
            "page_size": a.get("page_size", 50),
        },
    )
    return data, [], []


async def _ready_claim(ctx: CommandContext, a: dict[str, Any]) -> tuple[Any, list[str], list[str]]:
    body: dict[str, Any] = {
        "platform": a["platform"],
        "idempotency_key": a["idempotency_key"],
        "min_score": a.get("min_score", 0),
        "lease_minutes": a.get("lease_minutes", 30),
        "dry_run": bool(a.get("preview", False)),
    }
    for key in ("for_task_id", "from_account_id", "niche_tag", "tier", "exclude_device_id"):
        if a.get(key):
            body[key] = a[key]
    if not body.get("from_account_id") and a.get("from_account"):
        body["from_account_id"] = await resolve_org_account_id(ctx, account=str(a["from_account"]))
    excluded: list[str] = list(a.get("exclude_account_id") or [])
    if a.get("exclude_account") and not a.get("exclude_account_id"):
        refs = [
            parse_account_ref(str(item), flag="--exclude-account") for item in a["exclude_account"]
        ]
        resolved = await resolve_org_account_ids_batch(
            ctx, [(r["platform"], r["handle"]) for r in refs]
        )
        for ref in refs:
            excluded.append(resolved[(ref["platform"], ref["handle"].casefold())])
    if excluded:
        body["exclude_account_ids"] = excluded
    data = await _call(ctx, "POST", "/ready/claim", body=body)
    steps: list[str] = []
    if data.get("claimed") and data.get("lease_token"):
        steps.append(
            "After publish succeeds, confirm with social-account ready +confirm --lease-token "
            f"{data['lease_token']}; if the backup fails, release with ready +release."
        )
    elif not data.get("claimed"):
        steps.append(
            "Inspect diagnostics in data.diagnostics; probe degraded accounts or warm more accounts."
        )
    return data, [], steps


async def _ready_confirm(
    ctx: CommandContext, a: dict[str, Any]
) -> tuple[Any, list[str], list[str]]:
    body: dict[str, Any] = {"lease_token": a["lease_token"]}
    if a.get("from_account_id"):
        body["from_account_id"] = a["from_account_id"]
    elif a.get("from_account"):
        body["from_account_id"] = await resolve_org_account_id(ctx, account=str(a["from_account"]))
    if a.get("for_task_id"):
        body["task_id"] = a["for_task_id"]
    data = await _call(ctx, "POST", "/ready/confirm", body=body)
    return data, [], []


async def _ready_release(
    ctx: CommandContext, a: dict[str, Any]
) -> tuple[Any, list[str], list[str]]:
    body: dict[str, Any] = {"lease_token": a["lease_token"]}
    if a.get("failure_reason"):
        body["failure_reason"] = _snake(a["failure_reason"])
    if a.get("detail"):
        body["detail"] = a["detail"]
    if a.get("evidence_uri"):
        body["evidence_uri"] = a["evidence_uri"]
    data = await _call(ctx, "POST", "/ready/release", body=body)
    return data, [], []


async def _ready_record_swap(
    ctx: CommandContext, a: dict[str, Any]
) -> tuple[Any, list[str], list[str]]:
    from_account_id = a.get("from_account_id")
    if not from_account_id and a.get("from_account"):
        from_account_id = await resolve_org_account_id(ctx, account=str(a["from_account"]))
    to_account_id = a.get("to_account_id")
    if not to_account_id and a.get("to_account"):
        to_account_id = await resolve_org_account_id(ctx, account=str(a["to_account"]))
    body: dict[str, Any] = {
        "from_account_id": from_account_id,
        "to_account_id": to_account_id,
        "platform": a["platform"],
        "reason": _snake(str(a["reason"])),
        "idempotency_key": a["idempotency_key"],
        "detail": a.get("detail", ""),
        "report_from_failure": bool(a.get("report_from_failure", True)),
        "dry_run": bool(a.get("preview", False)),
    }
    if a.get("for_task_id"):
        body["for_task_id"] = a["for_task_id"]
    if a.get("evidence_uri"):
        body["evidence_uri"] = a["evidence_uri"]
    data = await _call(ctx, "POST", "/ready/record-swap", body=body)
    steps = [
        "Tag the replacement account with standardized persona tags via social-account tag +add, "
        "and inspect supply/demand with social-account ready +supply-summary."
    ]
    return data, [], steps


async def _ready_history(
    ctx: CommandContext, a: dict[str, Any]
) -> tuple[Any, list[str], list[str]]:
    data = await _call(
        ctx,
        "GET",
        "/ready/history",
        params={
            "platform": a.get("platform"),
            "status": a.get("status"),
            "since": a.get("since"),
            "until": a.get("until"),
            "page": a.get("page", 1),
            "page_size": a.get("page_size", 50),
        },
    )
    return data, [], []


async def _ready_supply_summary(
    ctx: CommandContext, a: dict[str, Any]
) -> tuple[Any, list[str], list[str]]:
    data = await _call(
        ctx,
        "GET",
        "/ready/supply-summary",
        params={
            "days": a.get("days", 7),
            "recent_batches": a.get("recent_batches", 2),
            "candidate_limit": a.get("candidate_limit", 10),
            "timezone": a.get("timezone", "Asia/Shanghai"),
        },
    )
    steps = [
        "Pick replacements strictly from data.by_platform[].top_candidates (verified cloud-phone accounts "
        "from the newest registration batches, sorted by warmup_valid_days DESC), then record swaps via "
        "social-account ready +record-swap."
    ]
    return data, [], steps


def _handover_request_body(a: dict[str, Any]) -> dict[str, Any]:
    body: dict[str, Any] = {}
    if a.get("to_organization_id"):
        body["target_organization_id"] = str(a["to_organization_id"])
    elif a.get("to_org"):
        raw_org = str(a["to_org"]).strip()
        if is_uuid(raw_org):
            body["target_organization_id"] = raw_org
        else:
            body["target_organization_name"] = raw_org
    if a.get("account_ids"):
        body["account_ids"] = list(a["account_ids"])
    if a.get("accounts"):
        body["accounts"] = [
            {
                "platform": normalize_platform(str(item["platform"])),
                "handle": normalize_handle(str(item["handle"])),
            }
            for item in a["accounts"]
        ]
    return body


def _handover_target_flags(a: dict[str, Any]) -> tuple[str, str]:
    if a.get("to_org"):
        org_flag = f"--to-org {json.dumps(str(a['to_org']))}"
    else:
        org_flag = f"--to-organization-id {a['to_organization_id']}"
    acct_parts: list[str] = []
    for item in a.get("accounts") or []:
        acct_parts.append(f"--account {item['platform']}:@{item['handle']}")
    for aid in a.get("account_ids") or []:
        acct_parts.append(f"--account-id {aid}")
    return org_flag, " ".join(acct_parts)


async def _handover_preview(
    ctx: CommandContext, a: dict[str, Any]
) -> tuple[Any, list[str], list[str]]:
    body = _handover_request_body(a)
    data = await _call(ctx, "POST", "/handover/preview", body=body)
    steps: list[str] = []
    if data.get("can_commit") and data.get("preview_token"):
        org_flag, acct_flags = _handover_target_flags(a)
        steps.append(
            "Commit with: museoncli social-account handover +commit "
            f"{org_flag} --preview-token {data['preview_token']} {acct_flags} --yes"
        )
    else:
        steps.append("Resolve blockers or live_enrollments in data before committing the handover.")
    return data, [], steps


async def _handover_commit(
    ctx: CommandContext, a: dict[str, Any]
) -> tuple[Any, list[str], list[str]]:
    body: dict[str, Any] = {
        **_handover_request_body(a),
        "preview_token": a["preview_token"],
        "carry_warmup_readiness": bool(a.get("carry_warmup_readiness", True)),
    }
    if a.get("folder"):
        body["folder"] = str(a["folder"]).strip()
    data = await _call(ctx, "POST", "/handover/commit", body=body)
    target_ref = (
        f"--org {json.dumps(str(data['target_organization_name']))}"
        if isinstance(data, dict) and data.get("target_organization_name")
        else f"--organization-id {a.get('to_organization_id') or a.get('to_org')}"
    )
    return (
        data,
        [],
        [
            "Verify transferred accounts in the target organization with "
            f"museoncli social-account ready +list {target_ref} --platform <platform>."
        ],
    )


async def _folder_list(
    ctx: CommandContext, _a: dict[str, Any]
) -> tuple[Any, list[str], list[str]]:
    data = await _call(ctx, "GET", "/folders")
    return (
        data,
        [],
        [
            "Classify accounts into a folder with: museoncli social-account folder +assign "
            "--account ig:@handle --folder 'Business / Project / Group'."
        ],
    )


async def _folder_create(
    ctx: CommandContext, a: dict[str, Any]
) -> tuple[Any, list[str], list[str]]:
    kind = str(a["kind"]).replace("-", "_")
    body: dict[str, Any] = {"name": str(a["name"]).strip(), "kind": kind}
    if a.get("parent_id"):
        body["parent_id"] = str(a["parent_id"]).strip()
    data = await _call(ctx, "POST", "/folders", body=body)
    return data, [], ["Inspect updated folders with: museoncli social-account folder +list."]


async def _folder_assign(
    ctx: CommandContext, a: dict[str, Any]
) -> tuple[Any, list[str], list[str]]:
    body: dict[str, Any] = {
        "account_ids": list(a.get("account_ids") or []),
        "accounts": list(a.get("accounts") or []),
        "clear": bool(a.get("clear", False)),
    }
    if a.get("folder"):
        body["folder"] = str(a["folder"]).strip()
    data = await _call(ctx, "POST", "/folders/assign", body=body)
    return data, [], ["Verify folder counts with: museoncli social-account folder +list."]


# -- loaders & spec builder ----------------------------------------------------------------


def _load_runs_file(path: str) -> list[dict[str, Any]]:
    try:
        text = Path(path).read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise ValueError(f"--file: cannot read {path} ({exc.strerror}).") from None
    suffix = Path(path).suffix.lower()
    try:
        if suffix == ".jsonl":
            rows = [json.loads(line) for line in text.splitlines() if line.strip()]
        else:
            loaded = json.loads(text)
            rows = loaded["runs"] if isinstance(loaded, dict) and "runs" in loaded else loaded
    except ValueError as exc:
        raise ValueError(f"--file: {path} is not valid JSON ({exc}).") from None
    if not isinstance(rows, list) or not rows:
        raise ValueError("Provide at least one warmup run record.")
    if len(rows) > MAX_BULK:
        raise ValueError(f"At most {MAX_BULK} runs per call.")
    return rows


def _check_bulk_runs(payload: dict[str, Any]) -> dict[str, Any]:
    runs = payload.get("runs")
    if not isinstance(runs, list) or not runs:
        raise ValueError("Give at least one run (--file or --args-json runs).")
    if len(runs) > MAX_BULK:
        raise ValueError(f"At most {MAX_BULK} runs per call.")
    for idx, row in enumerate(runs, start=1):
        if not isinstance(row, dict):
            raise ValueError(f"Run {idx} is not an object.")
        has_id = bool(row.get("account_id") or row.get("id") or row.get("pool_account_id"))
        has_account = bool(row.get("account"))
        has_handle = bool(row.get("handle"))
        if not (has_id or has_account or has_handle):
            raise ValueError(
                f"Run {idx} is missing account_id, account ('<platform>:<handle>'), or handle."
            )
        if has_account:
            ref = parse_account_ref(str(row["account"]), flag=f"runs[{idx}].account")
            row.setdefault("platform", ref["platform"])
        if has_handle and not row.get("platform"):
            raise ValueError(f"Run {idx} specifies handle without platform.")
        for field in ("platform", "idempotency_key", "status"):
            if not row.get(field):
                raise ValueError(f"Run {idx} is missing {field}.")
    return payload


def _make_account_target_checker(
    *, require_target: bool = True, require_platform: bool = False
) -> Callable[[dict[str, Any]], dict[str, Any]]:
    def _check(payload: dict[str, Any]) -> dict[str, Any]:
        has_id = bool(str(payload.get("id") or "").strip())
        has_account = bool(str(payload.get("account") or "").strip())
        has_handle = bool(str(payload.get("handle") or "").strip())
        if has_id and (has_account or has_handle):
            raise ValueError("Use only one of --account, (--platform and --handle), or --id.")
        if has_account and has_handle:
            raise ValueError("Use either --account or --handle, not both.")
        if has_account:
            ref = parse_account_ref(str(payload["account"]))
            if payload.get("platform"):
                given_plat = normalize_platform(str(payload["platform"]))
                if given_plat != ref["platform"]:
                    raise ValueError(
                        f"--platform {given_plat!r} does not match --account platform {ref['platform']!r}."
                    )
            if require_platform or "platform" in payload:
                payload["platform"] = ref["platform"]
            payload["account"] = f"{ref['platform']}:@{ref['handle']}"
        elif has_handle:
            if not payload.get("platform"):
                raise ValueError("Both --platform and --handle are required together.")
            payload["platform"] = normalize_platform(str(payload["platform"]))
            payload["handle"] = normalize_handle(str(payload["handle"]))
        elif require_target and not has_id:
            raise ValueError(
                "Specify an account via --account <platform>:<handle>, "
                "(--platform and --handle), or --id <uuid>."
            )
        if require_platform and not payload.get("platform"):
            raise ValueError(
                "Missing required input: --platform (or pass --account <platform>:<handle>)."
            )
        return payload

    return _check


def _check_ready_claim(payload: dict[str, Any]) -> dict[str, Any]:
    if payload.get("from_account_id") and payload.get("from_account"):
        raise ValueError("Use either --from-account or --from-account-id, not both.")
    if payload.get("from_account"):
        ref = parse_account_ref(str(payload["from_account"]), flag="--from-account")
        payload["from_account"] = f"{ref['platform']}:@{ref['handle']}"
    if payload.get("exclude_account"):
        parsed = []
        for raw in payload["exclude_account"]:
            ref = parse_account_ref(str(raw), flag="--exclude-account")
            parsed.append(f"{ref['platform']}:@{ref['handle']}")
        payload["exclude_account"] = parsed
    return payload


def _check_ready_confirm(payload: dict[str, Any]) -> dict[str, Any]:
    if payload.get("from_account_id") and payload.get("from_account"):
        raise ValueError("Use either --from-account or --from-account-id, not both.")
    if payload.get("from_account"):
        ref = parse_account_ref(str(payload["from_account"]), flag="--from-account")
        payload["from_account"] = f"{ref['platform']}:@{ref['handle']}"
    return payload


def _check_ready_record_swap(payload: dict[str, Any]) -> dict[str, Any]:
    has_from_id = bool(payload.get("from_account_id"))
    has_from_ref = bool(payload.get("from_account"))
    if has_from_id and has_from_ref:
        raise ValueError("Use either --from-account or --from-account-id, not both.")
    if not has_from_id and not has_from_ref:
        raise ValueError(
            "Specify the outgoing account via --from-account <platform>:<handle> or --from-account-id <uuid>."
        )

    has_to_id = bool(payload.get("to_account_id"))
    has_to_ref = bool(payload.get("to_account"))
    if has_to_id and has_to_ref:
        raise ValueError("Use either --to-account or --to-account-id, not both.")
    if not has_to_id and not has_to_ref:
        raise ValueError(
            "Specify the replacement account via --to-account <platform>:<handle> or --to-account-id <uuid>."
        )

    inferred_plat: str | None = None
    if has_from_ref:
        ref = parse_account_ref(str(payload["from_account"]), flag="--from-account")
        payload["from_account"] = f"{ref['platform']}:@{ref['handle']}"
        inferred_plat = ref["platform"]
    if has_to_ref:
        ref = parse_account_ref(str(payload["to_account"]), flag="--to-account")
        payload["to_account"] = f"{ref['platform']}:@{ref['handle']}"
        if inferred_plat and inferred_plat != ref["platform"]:
            raise ValueError(
                f"--from-account platform {inferred_plat!r} does not match --to-account platform {ref['platform']!r}."
            )
        inferred_plat = ref["platform"]

    if payload.get("platform"):
        given_plat = normalize_platform(str(payload["platform"]))
        if inferred_plat and given_plat != inferred_plat:
            raise ValueError(
                f"--platform {given_plat!r} does not match account platform {inferred_plat!r}."
            )
        payload["platform"] = given_plat
    elif inferred_plat:
        payload["platform"] = inferred_plat
    else:
        raise ValueError(
            "Missing required input: --platform (or pass --from-account / --to-account as '<platform>:<handle>')."
        )
    return payload


def _add_handover_handle_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--account",
        action="append",
        dest="handover_accounts",
        help="Social account as '<platform>:<handle>' (e.g. 'ig:@wren.designer'); repeatable.",
    )
    parser.add_argument(
        "--platform",
        dest="handover_platform",
        help="Shared platform for repeated --handle values (e.g. instagram, tiktok, or ig/tk/yt/fb).",
    )
    parser.add_argument(
        "--handle",
        action="append",
        dest="handover_handles",
        help="Account handle (requires --platform); repeatable.",
    )


def _merge_handover_handle_args(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    accounts: list[dict[str, str]] = []
    for existing in payload.get("accounts") or []:
        if not isinstance(existing, dict):
            raise ValueError("Each accounts entry must be an object with platform and handle.")
        plat = str(existing.get("platform") or "").strip()
        handle = str(existing.get("handle") or existing.get("username") or "").strip()
        if not plat or not handle:
            raise ValueError("Each accounts entry requires both platform and handle.")
        accounts.append({"platform": normalize_platform(plat), "handle": normalize_handle(handle)})

    for raw in getattr(args, "handover_accounts", None) or []:
        accounts.append(parse_account_ref(str(raw), flag="--account"))

    handles = getattr(args, "handover_handles", None) or []
    platform = getattr(args, "handover_platform", None)
    if handles:
        if not platform:
            raise ValueError("handover requires --platform when using --handle.")
        norm_plat = normalize_platform(str(platform))
        for raw_handle in handles:
            accounts.append({"platform": norm_plat, "handle": normalize_handle(str(raw_handle))})
    elif platform:
        raise ValueError("handover received --platform without any --handle.")

    if accounts:
        payload["accounts"] = accounts


def _check_handover(payload: dict[str, Any]) -> dict[str, Any]:
    has_org_id = bool(str(payload.get("to_organization_id") or "").strip())
    has_org_name = bool(str(payload.get("to_org") or "").strip())
    if has_org_id and has_org_name:
        raise ValueError("Use either --to-org or --to-organization-id, not both.")
    if not has_org_id and not has_org_name:
        raise ValueError(
            "Missing required target organization: pass --to-org <name-or-uuid> or --to-organization-id <uuid>."
        )
    if has_org_id and not is_uuid(str(payload["to_organization_id"])):
        raise ValueError(
            f"to_organization_id must be a canonical UUID, got {payload['to_organization_id']!r}; "
            "pass --to-org <name> to look up by organization name."
        )
    total = len(payload.get("account_ids") or []) + len(payload.get("accounts") or [])
    if total < 1:
        raise ValueError(
            "Specify at least one account via --account <platform>:<handle>, "
            "(--platform and --handle), or --account-id <uuid>."
        )
    if total > 100:
        raise ValueError("At most 100 accounts per handover.")
    return payload


def _check_folder_assign(payload: dict[str, Any]) -> dict[str, Any]:
    total = len(payload.get("account_ids") or []) + len(payload.get("accounts") or [])
    if total < 1:
        raise ValueError(
            "Specify at least one account via --account <platform>:<handle>, "
            "(--platform and --handle), or --account-id <uuid>."
        )
    if total > 100:
        raise ValueError("At most 100 accounts per folder assignment.")
    has_folder = bool(str(payload.get("folder") or "").strip())
    is_clear = bool(payload.get("clear", False))
    if is_clear and has_folder:
        raise ValueError("Use either --folder or --clear, not both.")
    if not is_clear and not has_folder:
        raise ValueError("Specify --folder <path-or-id> or --clear.")
    return payload


def _spec(
    resource: str,
    action: str,
    *,
    summary: str,
    properties: dict[str, Any],
    run: Run,
    example: str,
    output: str,
    required: tuple[str, ...] = (),
    one_of: list[dict[str, Any]] | None = None,
    risk: RiskLevel = "read",
    requires_confirmation: bool = False,
    required_roles: tuple[str, ...] = ("organization_member",),
    check: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
    extra_args: Callable[[argparse.ArgumentParser], None] | None = None,
    pre_build: Callable[[argparse.Namespace, dict[str, Any]], None] | None = None,
) -> CommandSpec:
    props = dict(properties)
    if risk != "read":
        props["dry_run"] = {
            "type": "boolean",
            "description": "Validate the input locally without calling the server.",
        }
    schema: dict[str, Any] = {
        "type": "object",
        "properties": props,
        "required": list(required),
        "additionalProperties": False,
    }
    if one_of:
        schema["oneOf"] = one_of
    name = f"{Domain.SOCIAL_ACCOUNT.value}.{resource}-{action}"

    def add_arguments(parser: argparse.ArgumentParser) -> None:
        parser.add_argument("--args-json")
        parser.add_argument("--args-file")
        if requires_confirmation:
            parser.add_argument(
                "--yes",
                action="store_true",
                help="Confirm and execute this write.",
            )
        for key, prop in props.items():
            if key == "dry_run":
                parser.add_argument("--dry-run", action="store_true", help=prop["description"])
                continue
            if prop["type"] == "array" and prop["items"].get("type") == "object":
                continue
            kwargs: dict[str, Any] = {"dest": key, "default": argparse.SUPPRESS}
            item = prop["items"] if prop["type"] == "array" else prop
            if prop["type"] == "boolean":
                kwargs["action"] = argparse.BooleanOptionalAction
            elif prop["type"] == "array":
                kwargs["action"] = "append"
            elif prop["type"] == "integer":
                kwargs["type"] = int
            if "enum" in item:
                kwargs["choices"] = item["enum"]
            kwargs["help"] = prop.get("description")
            flag_key = key[:-1] if prop["type"] == "array" and key.endswith("_ids") else key
            parser.add_argument("--" + flag_key.replace("_", "-"), **kwargs)
        if "runs" in props:
            parser.add_argument("--file", dest="runs_file", help="Warmup runs as .jsonl or .json.")
        if extra_args is not None:
            extra_args(parser)

    def build(args: argparse.Namespace) -> dict[str, Any]:
        if getattr(args, "args_json", None) and getattr(args, "args_file", None):
            raise ValueError("Use only one of --args-json and --args-file.")
        payload = _load_structured_args(args)
        if payload.pop("dry_run", False) is True and risk != "read":
            args.dry_run = True
        for key in props:
            if key != "dry_run" and hasattr(args, key):
                if key in payload:
                    raise ValueError(f"{key} is given both as a flag and in --args-json.")
                payload[key] = getattr(args, key)
        if getattr(args, "runs_file", None):
            if "runs" in payload:
                raise ValueError("Give runs with --file or in --args-json, not both.")
            payload["runs"] = _load_runs_file(args.runs_file)
        if pre_build is not None:
            pre_build(args, payload)
        unknown = sorted(set(payload) - set(props) - {"organization_id", "org"})
        if unknown:
            raise ValueError(f"Unknown input field(s): {', '.join(unknown)}.")
        missing = [k for k in required if payload.get(k) in (None, "", [])]
        if missing:
            flag_labels = [
                "--"
                + (
                    m[:-1] if props.get(m, {}).get("type") == "array" and m.endswith("_ids") else m
                ).replace("_", "-")
                for m in missing
            ]
            raise ValueError("Missing required input: " + ", ".join(flag_labels))
        return check(payload) if check else payload

    async def execute(ctx: CommandContext) -> dict[str, Any]:
        arguments = {k: v for k, v in ctx.arguments.items() if k != "dry_run"}
        data, warnings, next_steps = await run(ctx, arguments)
        envelope = direct_api_envelope(name, data, site_url=ctx.cfg.site_url)
        envelope["warnings"] = [*envelope["warnings"], *warnings]
        envelope["next_steps"] = [*envelope["next_steps"], *next_steps]
        return envelope

    EXECUTORS[name] = execute
    return CommandSpec(
        domain=Domain.SOCIAL_ACCOUNT,
        resource=resource,
        shortcut="+" + action,
        summary=summary,
        risk_level=risk,
        execution="direct",
        adapter_tool_name=f"social_account_{resource}_{action}".replace("-", "_"),
        input_schema=schema,
        output_schema=_direct_output_schema(output),
        examples=[example],
        add_arguments=add_arguments,
        build_arguments=build,
        supports_dry_run=risk != "read",
        requires_confirmation=requires_confirmation,
        required_roles=required_roles,
    )


_UUID = {"type": "string", "format": "uuid"}
_ACCOUNT_REF = {
    "type": "string",
    "description": "Social account as '<platform>:<handle>' (e.g. 'ig:@wren.designer', 'tk:@demo').",
}
_HANDLE = {
    "type": "string",
    "description": "Social account handle (leading @ optional; requires --platform).",
}
_HANDOVER_ACCOUNT_OBJ = {
    "type": "object",
    "properties": {
        "platform": {
            "type": "string",
            "description": "Account platform (e.g. instagram, tiktok, youtube, facebook).",
        },
        "handle": {"type": "string", "description": "Account handle (leading @ optional)."},
    },
    "required": ["platform", "handle"],
}
_PLATFORM = {"type": "string", "enum": list(PLATFORMS), "description": "Social platform."}
_PAGE = {"type": "integer", "minimum": 1, "description": "Page number (default 1)."}
_PAGE_SIZE = {
    "type": "integer",
    "minimum": 1,
    "maximum": 200,
    "description": "Items per page (default 50).",
}

SPECS: list[CommandSpec] = [
    _spec(
        "warmup",
        "plan-queue",
        summary=(
            "Build today's organization-scoped cloud-phone warmup queue grouped by physical "
            "cloud phone, excluding accounts completed today or blocked by open issues."
        ),
        properties={
            "platform": {
                "type": "array",
                "items": _PLATFORM,
                "description": "Filter to one or more platforms (repeatable).",
            },
            "niche_tag": {"type": "string", "description": "Filter by workspace or niche tag."},
            "include_ready": {
                "type": "boolean",
                "description": "Also include accounts already in ready/reserved/in-use states.",
            },
            "run_date": {
                "type": "string",
                "description": "Target local date YYYY-MM-DD (defaults to policy timezone today).",
            },
        },
        run=_plan_queue,
        example="museoncli social-account warmup +plan-queue --platform instagram --niche-tag meshy",
        output="Device-grouped warmup queue with skipped counts.",
    ),
    _spec(
        "warmup",
        "record",
        summary=(
            "Record one cloud-phone warmup execution for an account in the selected organization, "
            "syncing logged-out/safety issues and recomputing its readiness state."
        ),
        properties={
            "id": {**_UUID, "description": "Social account UUID (or pass --account / --handle)."},
            "account": _ACCOUNT_REF,
            "handle": _HANDLE,
            "platform": _PLATFORM,
            "idempotency_key": {
                "type": "string",
                "description": "Stable idempotency key per run (prevents duplicate recording on retry).",
            },
            "status": {
                "type": "string",
                "enum": list(WARMUP_STATUSES),
                "description": "Warmup run outcome.",
            },
            "mode": {
                "type": "string",
                "enum": list(WARMUP_MODES),
                "description": "Warmup interaction mode (default zero-interaction).",
            },
            "run_date": {"type": "string", "description": "Local run date YYYY-MM-DD."},
            "batch_id": {"type": "string", "description": "Optional batch identifier."},
            "terminated_reason": {"type": "string", "description": "Failure or stop reason."},
            "expected_handle": {"type": "string", "description": "Expected account handle."},
            "actual_handle": {"type": "string", "description": "Handle observed live in the app."},
            "identity_verified": {
                "type": "boolean",
                "description": "Whether live in-app profile identity matched expected_handle.",
            },
            "search_count": {
                "type": "integer",
                "minimum": 0,
                "description": "Niche search views completed.",
            },
            "browse_count": {
                "type": "integer",
                "minimum": 0,
                "description": "Natural feed views completed.",
            },
            "likes_verified": {
                "type": "integer",
                "minimum": 0,
                "description": "Verified likes completed.",
            },
            "duration_seconds": {
                "type": "integer",
                "minimum": 0,
                "description": "Run duration in seconds.",
            },
            "keywords_used": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Keywords searched during the run (repeatable).",
            },
            "niche_tags": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Niche tags trained by this run (repeatable).",
            },
            "evidence_uri": {
                "type": "string",
                "description": "Redacted GCS/artifact evidence URI.",
            },
            "source": {
                "type": "string",
                "enum": ["skill-warmup", "staff", "scheduler"],
                "description": "Caller source (default skill-warmup).",
            },
        },
        required=("idempotency_key", "status"),
        one_of=[
            {"required": ["id", "platform", "idempotency_key", "status"]},
            {"required": ["account", "idempotency_key", "status"]},
            {"required": ["platform", "handle", "idempotency_key", "status"]},
        ],
        risk="write",
        check=_make_account_target_checker(require_target=True, require_platform=True),
        run=_warmup_record,
        example=(
            "museoncli social-account warmup +record --account ig:@wren.designer "
            "--idempotency-key ig-2026-11-30-01 --status completed --identity-verified "
            "--search-count 3 --browse-count 5 --niche-tags meshy"
        ),
        output="Recorded run id and recomputed account readiness projection.",
    ),
    _spec(
        "warmup",
        "bulk-record",
        summary=(
            "Record up to 200 cloud-phone warmup runs in one idempotent batch from --file "
            "(.jsonl or .json) or --args-json (rows accept account/handle or account_id), "
            "updating issues and readiness projections."
        ),
        properties={
            "runs": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "account_id": {
                            **_UUID,
                            "description": "Social account UUID (optional if account or handle given).",
                        },
                        "account": _ACCOUNT_REF,
                        "handle": _HANDLE,
                        "platform": _PLATFORM,
                        "idempotency_key": {"type": "string", "description": "Stable run key."},
                        "status": {
                            "type": "string",
                            "enum": list(WARMUP_STATUSES),
                            "description": "Run outcome.",
                        },
                        "mode": {
                            "type": "string",
                            "enum": list(WARMUP_MODES),
                            "description": "Warmup mode.",
                        },
                        "identity_verified": {
                            "type": "boolean",
                            "description": "Whether live handle matched.",
                        },
                        "search_count": {
                            "type": "integer",
                            "minimum": 0,
                            "description": "Niche searches.",
                        },
                        "browse_count": {
                            "type": "integer",
                            "minimum": 0,
                            "description": "Feed views.",
                        },
                    },
                    "required": ["account_id", "platform", "idempotency_key", "status"],
                },
                "description": "Warmup run objects (or load from --file).",
            },
            "source": {
                "type": "string",
                "enum": ["skill-warmup", "staff", "scheduler"],
                "description": "Caller source (default skill-warmup).",
            },
        },
        required=("runs",),
        risk="write",
        check=_check_bulk_runs,
        run=_warmup_bulk_record,
        example="museoncli social-account warmup +bulk-record --file warmup-results.jsonl",
        output="Recorded/deduplicated counts and updated readiness projections.",
    ),
    _spec(
        "warmup",
        "history",
        summary="List recorded cloud-phone warmup runs in the selected organization.",
        properties={
            "id": {**_UUID, "description": "Filter to one social account UUID."},
            "account": _ACCOUNT_REF,
            "handle": _HANDLE,
            "platform": _PLATFORM,
            "status": {
                "type": "string",
                "enum": list(WARMUP_STATUSES),
                "description": "Filter by outcome.",
            },
            "page": _PAGE,
            "page_size": _PAGE_SIZE,
        },
        check=_make_account_target_checker(require_target=False, require_platform=False),
        run=_warmup_history,
        example="museoncli social-account warmup +history --account ig:@wren.designer",
        output="Paginated warmup run history.",
    ),
    _spec(
        "warmup",
        "summary",
        summary="Summarize readiness status, health status, and 7-day warmup run counts for the selected organization.",
        properties={"platform": _PLATFORM},
        run=_warmup_summary,
        example="museoncli social-account warmup +summary --platform instagram",
        output="Organization readiness and 7-day warmup counts.",
    ),
    _spec(
        "warmup-policy",
        "get",
        summary="Read the selected organization's warmup and readiness policy rules (and resolved effective policy).",
        properties={
            "platform": {
                "type": "string",
                "enum": list(POLICY_PLATFORMS),
                "description": "Resolve effective policy for this platform.",
            },
            "niche_tag": {
                "type": "string",
                "description": "Resolve effective policy for this niche tag.",
            },
        },
        run=_policy_get,
        example="museoncli social-account warmup-policy +get --platform instagram --niche-tag meshy",
        output="Effective policy and all configured organization policies.",
    ),
    _spec(
        "warmup-policy",
        "set",
        summary="Create or update a warmup and readiness policy for the selected organization (platform + optional niche tag).",
        properties={
            "platform": {
                "type": "string",
                "enum": list(POLICY_PLATFORMS),
                "description": "Platform or '*' for organization default.",
            },
            "niche_tag": {
                "type": "string",
                "description": "Optional niche tag override (empty for platform default).",
            },
            "min_warmup_days": {
                "type": "integer",
                "minimum": 0,
                "maximum": 90,
                "description": "Minimum distinct valid warmup days.",
            },
            "min_valid_runs": {
                "type": "integer",
                "minimum": 0,
                "maximum": 180,
                "description": "Minimum valid warmup runs.",
            },
            "min_search_count": {
                "type": "integer",
                "minimum": 0,
                "maximum": 50,
                "description": "Minimum niche searches per valid run.",
            },
            "min_browse_count": {
                "type": "integer",
                "minimum": 0,
                "maximum": 100,
                "description": "Minimum feed views per valid run.",
            },
            "require_identity_verified": {
                "type": "boolean",
                "description": "Require live in-app identity verification.",
            },
            "require_proxy_healthy": {
                "type": "boolean",
                "description": "Require healthy cloud-phone proxy.",
            },
            "health_ttl_hours": {
                "type": "integer",
                "minimum": 1,
                "maximum": 720,
                "description": "Hours a device probe remains fresh.",
            },
            "max_consecutive_failures": {
                "type": "integer",
                "minimum": 1,
                "maximum": 20,
                "description": "Consecutive failures before quarantine.",
            },
            "cooldown_hours_after_recovery": {
                "type": "integer",
                "minimum": 0,
                "maximum": 720,
                "description": "Cooldown hours after an issue resolves.",
            },
            "timezone": {
                "type": "string",
                "description": "IANA timezone for daily deduplication (default Asia/Shanghai).",
            },
            "required_tags": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Workspace/niche tags required for readiness (repeatable).",
            },
            "excluded_tags": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Workspace/niche tags that disqualify readiness (repeatable).",
            },
        },
        required=("platform",),
        risk="write",
        run=_policy_set,
        example="museoncli social-account warmup-policy +set --platform instagram --min-warmup-days 3 --health-ttl-hours 24",
        output="Saved warmup readiness policy.",
    ),
    _spec(
        "health",
        "list",
        summary="List materialized account health and readiness projections in the selected organization.",
        properties={
            "platform": _PLATFORM,
            "health_status": {
                "type": "string",
                "enum": list(HEALTH_FILTERS),
                "description": "Filter by health status.",
            },
            "readiness_status": {
                "type": "string",
                "enum": list(READINESS_STATUSES),
                "description": "Filter by readiness status.",
            },
            "niche_tag": {"type": "string", "description": "Filter by workspace or niche tag."},
            "page": _PAGE,
            "page_size": _PAGE_SIZE,
        },
        run=_health_list,
        example="museoncli social-account health +list --platform instagram --readiness-status degraded",
        output="Paginated account readiness and health projections.",
    ),
    _spec(
        "health",
        "get",
        summary="Recompute and inspect one account's readiness projection, recent health checks, and recent warmup runs.",
        properties={
            "id": {**_UUID, "description": "Social account UUID (or pass --account / --handle)."},
            "account": _ACCOUNT_REF,
            "platform": _PLATFORM,
            "handle": _HANDLE,
        },
        one_of=[
            {"required": ["id"]},
            {"required": ["account"]},
            {"required": ["platform", "handle"]},
        ],
        check=_make_account_target_checker(require_target=True, require_platform=False),
        run=_health_get,
        example="museoncli social-account health +get --account ig:@wren.designer",
        output="Account readiness projection with recent checks and warmup runs.",
    ),
    _spec(
        "health",
        "check",
        summary="Run a passive DB health recompute or record a live device-probe health check for one account.",
        properties={
            "id": {**_UUID, "description": "Social account UUID (or pass --account / --handle)."},
            "account": _ACCOUNT_REF,
            "platform": _PLATFORM,
            "handle": _HANDLE,
            "depth": {
                "type": "string",
                "enum": list(HEALTH_DEPTHS),
                "description": "Check depth: passive (DB facts) or device-probe (live ADB check).",
            },
            "verdict": {
                "type": "string",
                "enum": list(HEALTH_VERDICTS),
                "description": "Required for device-probe: live probe verdict.",
            },
            "identity_verified": {
                "type": "boolean",
                "description": "Whether live handle matched expected handle.",
            },
            "actual_handle": {
                "type": "string",
                "description": "Handle observed during live probe.",
            },
            "blocking_reason": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Blocking reasons found during probe (repeatable).",
            },
            "failure_reason": {
                "type": "string",
                "enum": list(FAILURE_REASONS),
                "description": "Failure category when probe failed.",
            },
            "evidence_uri": {
                "type": "string",
                "description": "Redacted GCS/artifact evidence URI.",
            },
            "artifact_id": {**_UUID, "description": "Optional Museon artifact UUID."},
            "source": {
                "type": "string",
                "enum": ["warmup-runner", "publish-skill", "health-check", "health-cron", "staff"],
                "description": "Caller source (default health-check).",
            },
        },
        one_of=[
            {"required": ["id"]},
            {"required": ["account"]},
            {"required": ["platform", "handle"]},
        ],
        risk="write",
        check=_make_account_target_checker(require_target=True, require_platform=False),
        run=_health_check,
        example=(
            "museoncli social-account health +check --account ig:@wren.designer "
            "--depth device-probe --verdict healthy --identity-verified"
        ),
        output="Recorded health check id and recomputed readiness projection.",
    ),
    _spec(
        "health",
        "report-failure",
        summary=(
            "Report that a publishing account is unusable (logged out, verification wall, banned, etc.): "
            "opens the matching account issue and immediately quarantines or retires the account."
        ),
        properties={
            "id": {**_UUID, "description": "Social account UUID (or pass --account / --handle)."},
            "account": _ACCOUNT_REF,
            "platform": _PLATFORM,
            "handle": _HANDLE,
            "reason": {
                "type": "string",
                "enum": list(FAILURE_REASONS),
                "description": "Account failure reason.",
            },
            "detail": {
                "type": "string",
                "description": "Diagnostic note (never include credentials).",
            },
            "for_task_id": {
                "type": "string",
                "description": "Publish task id or task key that hit this failure.",
            },
            "artifact_id": {**_UUID, "description": "Optional trace artifact UUID."},
            "evidence_uri": {
                "type": "string",
                "description": "Redacted GCS/artifact evidence URI.",
            },
            "source": {
                "type": "string",
                "enum": ["publish-skill", "warmup-runner", "health-check", "health-cron", "staff"],
                "description": "Caller source (default publish-skill).",
            },
        },
        required=("reason",),
        one_of=[
            {"required": ["id", "reason"]},
            {"required": ["account", "reason"]},
            {"required": ["platform", "handle", "reason"]},
        ],
        risk="write",
        check=_make_account_target_checker(require_target=True, require_platform=False),
        run=_health_report_failure,
        example=(
            "museoncli social-account health +report-failure --account ig:@wren.designer "
            f"--reason logged-out --for-task-id {EXAMPLE_TASK} --detail 'Join Instagram screen'"
        ),
        output="Recorded failure check, opened issue type, and updated readiness projection.",
    ),
    _spec(
        "ready",
        "list",
        summary=(
            "List ready backup accounts in the selected organization for a platform, ranked by niche match, "
            "health score, and probe freshness, with pool diagnostics."
        ),
        properties={
            "platform": _PLATFORM,
            "niche_tag": {
                "type": "string",
                "description": "Prefer accounts matching this workspace/niche tag.",
            },
            "tier": {
                "type": "string",
                "enum": list(READINESS_TIERS),
                "description": "Filter by readiness tier.",
            },
            "min_score": {
                "type": "integer",
                "minimum": 0,
                "maximum": 100,
                "description": "Minimum health score.",
            },
            "exclude_device_id": {
                **_UUID,
                "description": "Exclude accounts on this cloud phone device UUID.",
            },
            "page": _PAGE,
            "page_size": _PAGE_SIZE,
        },
        required=("platform",),
        run=_ready_list,
        example="museoncli social-account ready +list --platform instagram --niche-tag meshy --min-score 70",
        output="Ranked ready backup accounts and pool diagnostics.",
    ),
    _spec(
        "ready",
        "claim",
        summary=(
            "Atomically claim one ready backup account in the selected organization under a timed lease "
            "(FOR UPDATE SKIP LOCKED + idempotency key) for cloud-phone publish failover."
        ),
        properties={
            "platform": _PLATFORM,
            "idempotency_key": {
                "type": "string",
                "description": "Stable idempotency key per failover attempt.",
            },
            "for_task_id": {
                "type": "string",
                "description": "Publish task id requesting a replacement account.",
            },
            "from_account_id": {
                **_UUID,
                "description": "Broken social account UUID being replaced (or pass --from-account).",
            },
            "from_account": {
                "type": "string",
                "description": "Broken social account as '<platform>:<handle>' being replaced.",
            },
            "niche_tag": {
                "type": "string",
                "description": "Prefer backup accounts matching this tag.",
            },
            "tier": {
                "type": "string",
                "enum": list(READINESS_TIERS),
                "description": "Require this readiness tier.",
            },
            "min_score": {
                "type": "integer",
                "minimum": 0,
                "maximum": 100,
                "description": "Minimum health score.",
            },
            "exclude_device_id": {
                **_UUID,
                "description": "Exclude accounts sharing this device UUID.",
            },
            "exclude_account_id": {
                "type": "array",
                "items": _UUID,
                "description": "Exclude specific account UUIDs already tried (repeatable).",
            },
            "exclude_account": {
                "type": "array",
                "items": _ACCOUNT_REF,
                "description": "Exclude specific accounts as '<platform>:<handle>' already tried (repeatable).",
            },
            "lease_minutes": {
                "type": "integer",
                "minimum": 1,
                "maximum": 240,
                "description": "Reservation TTL in minutes (default 30).",
            },
            "preview": {
                "type": "boolean",
                "description": "Server-side preview of the top candidate without reserving a lease.",
            },
        },
        required=("platform", "idempotency_key"),
        risk="write",
        check=_check_ready_claim,
        run=_ready_claim,
        example=(
            "museoncli social-account ready +claim --platform instagram "
            f"--idempotency-key failover-pub-123 --for-task-id {EXAMPLE_TASK} --niche-tag meshy"
        ),
        output="Claimed backup account, lease_token, and reserved_until (or diagnostics if pool is empty).",
    ),
    _spec(
        "ready",
        "confirm",
        summary="Confirm a claimed failover lease after the backup account takes over publishing (moves to in-use).",
        properties={
            "lease_token": {**_UUID, "description": "Lease token returned by ready +claim."},
            "from_account_id": {
                **_UUID,
                "description": "Original broken social account UUID (or pass --from-account).",
            },
            "from_account": {
                "type": "string",
                "description": "Original broken social account as '<platform>:<handle>'.",
            },
            "for_task_id": {"type": "string", "description": "Publish task id or task key."},
        },
        required=("lease_token",),
        risk="write",
        check=_check_ready_confirm,
        run=_ready_confirm,
        example=f"museoncli social-account ready +confirm --lease-token {EXAMPLE_LEASE} --for-task-id {EXAMPLE_TASK}",
        output="Confirmed failover result and in_use status.",
    ),
    _spec(
        "ready",
        "release",
        summary=(
            "Release a claimed failover lease back to ready, or quarantine the backup account when "
            "--failure-reason is passed."
        ),
        properties={
            "lease_token": {**_UUID, "description": "Lease token returned by ready +claim."},
            "failure_reason": {
                "type": "string",
                "enum": list(FAILURE_REASONS),
                "description": "Optional failure reason if pre-publish probe failed.",
            },
            "detail": {
                "type": "string",
                "description": "Diagnostic note (never include credentials).",
            },
            "evidence_uri": {
                "type": "string",
                "description": "Redacted GCS/artifact evidence URI.",
            },
        },
        required=("lease_token",),
        risk="write",
        run=_ready_release,
        example=f"museoncli social-account ready +release --lease-token {EXAMPLE_LEASE} --failure-reason logged-out",
        output="Released lease result and updated account readiness status.",
    ),
    _spec(
        "ready",
        "record-swap",
        summary=(
            "Record a completed cloud-phone account swap in MuseOn's failover ledger, "
            "verifying the replacement is bound to an active cloud phone and isolating the outgoing account."
        ),
        properties={
            "from_account_id": {
                **_UUID,
                "description": "Outgoing broken/throttled social account UUID (or pass --from-account).",
            },
            "from_account": {
                "type": "string",
                "description": "Outgoing broken/throttled social account as '<platform>:<handle>'.",
            },
            "to_account_id": {
                **_UUID,
                "description": "Replacement cloud-phone social account UUID (or pass --to-account).",
            },
            "to_account": {
                "type": "string",
                "description": "Replacement cloud-phone social account as '<platform>:<handle>'.",
            },
            "platform": {
                "type": "string",
                "enum": list(PLATFORMS),
                "description": "Platform (inferred automatically when --from-account or --to-account is given).",
            },
            "reason": {
                "type": "string",
                "enum": list(FAILURE_REASONS),
                "description": "Why the outgoing account was replaced (e.g. shadowban, logged-out, banned).",
            },
            "idempotency_key": {
                "type": "string",
                "minLength": 1,
                "maxLength": 200,
                "description": "Caller idempotency key so retries never duplicate a swap record.",
            },
            "detail": {
                "type": "string",
                "maxLength": 1000,
                "description": "Diagnostic detail (e.g. slot, consecutive low-view dates; never include credentials).",
            },
            "for_task_id": {
                "type": "string",
                "maxLength": 120,
                "description": "Optional publish task id or matrix slot key (e.g. EN-01).",
            },
            "evidence_uri": {
                "type": "string",
                "maxLength": 1000,
                "description": "Optional redacted screenshot/artifact URI.",
            },
            "report_from_failure": {
                "type": "boolean",
                "description": "Also quarantine/report failure on the outgoing account (default true; pass --no-report-from-failure to skip).",
            },
            "preview": {
                "type": "boolean",
                "description": "Server-side validation of cloud-phone eligibility without writing the swap.",
            },
        },
        required=("reason", "idempotency_key"),
        risk="write",
        check=_check_ready_record_swap,
        run=_ready_record_swap,
        example=(
            "museoncli social-account ready +record-swap --from-account ig:@old_handle "
            "--to-account ig:@new_cloud_handle --reason shadowban --idempotency-key swap-en01-20261201 "
            "--for-task-id EN-01 --detail '2 consecutive days views < 10'"
        ),
        output="Recorded swap event id, outgoing failure status, and verified cloud-phone replacement.",
    ),
    _spec(
        "ready",
        "history",
        summary="List account swap and failover audit history for the selected organization.",
        properties={
            "platform": {"type": "string", "enum": list(PLATFORMS)},
            "status": {
                "type": "string",
                "enum": ["claimed", "confirmed", "released", "expired"],
                "description": "Filter by failover/swap status.",
            },
            "since": {
                "type": "string",
                "description": "ISO-8601 start timestamp with timezone (e.g. 2026-11-24T00:00:00Z).",
            },
            "until": {
                "type": "string",
                "description": "ISO-8601 end timestamp with timezone.",
            },
            "page": {"type": "integer", "minimum": 1, "default": 1},
            "page_size": {"type": "integer", "minimum": 1, "maximum": 200, "default": 50},
        },
        run=_ready_history,
        example="museoncli social-account ready +history --platform instagram --status confirmed",
        output="Paginated account swap/failover events with usernames, reasons, details, and timestamps.",
    ),
    _spec(
        "ready",
        "supply-summary",
        summary=(
            "Daily account supply/demand consumption, 7-day forecast, and available cloud-phone stock "
            "within the newest registration batches (ranked by warmup_valid_days DESC)."
        ),
        properties={
            "days": {
                "type": "integer",
                "minimum": 1,
                "maximum": 30,
                "default": 7,
                "description": "Trailing consumption window in days for the 7-day demand forecast (default 7).",
            },
            "recent_batches": {
                "type": "integer",
                "minimum": 1,
                "maximum": 10,
                "default": 2,
                "description": "Number of newest registration batches to include as replacement stock (default 2).",
            },
            "candidate_limit": {
                "type": "integer",
                "minimum": 0,
                "maximum": 50,
                "default": 10,
                "description": "Max top replacement candidates to return per platform (default 10).",
            },
            "timezone": {
                "type": "string",
                "maxLength": 64,
                "default": "Asia/Shanghai",
                "description": "IANA timezone for today's added/consumed date boundaries (default Asia/Shanghai).",
            },
        },
        run=_ready_supply_summary,
        example="museoncli social-account ready +supply-summary --days 7 --recent-batches 2",
        output="Daily added/consumed/net totals, 7-day demand forecast, recent-batch cloud-phone stock, gap, and ranked candidates.",
    ),
    _spec(
        "handover",
        "preview",
        summary=(
            "Staff only: preview transferring one or more social accounts to a target organization "
            "(by --to-org name/UUID and --account <platform>:<handle> or --account-id), "
            "returning blockers, live enrollments, stop impact, and a preview token."
        ),
        properties={
            "to_org": {
                "type": "string",
                "minLength": 1,
                "maxLength": 200,
                "description": "Target organization name or UUID to receive the social accounts (e.g. 'Fureverdock').",
            },
            "to_organization_id": {
                **_UUID,
                "description": "Target organization UUID (mutually exclusive with --to-org).",
            },
            "account_ids": {
                "type": "array",
                "items": _UUID,
                "minItems": 1,
                "maxItems": 100,
                "description": "Social account UUID to transfer (repeatable via --account-id, up to 100).",
            },
            "accounts": {
                "type": "array",
                "items": _HANDOVER_ACCOUNT_OBJ,
                "minItems": 1,
                "maxItems": 100,
                "description": "Social account handle targets ({platform, handle}; pass via repeatable --account <platform>:<handle> or --platform + --handle).",
            },
        },
        one_of=[
            {"required": ["to_organization_id", "account_ids"]},
            {"required": ["to_org", "accounts"]},
            {"required": ["to_org", "account_ids"]},
            {"required": ["to_organization_id", "accounts"]},
        ],
        required_roles=("staff",),
        check=_check_handover,
        extra_args=_add_handover_handle_args,
        pre_build=_merge_handover_handle_args,
        run=_handover_preview,
        example=(
            "museoncli social-account handover +preview --to-org Fureverdock "
            "--account ig:@wren.designer"
        ),
        output="Organization handover preview, blockers, impact counts, and preview_token.",
    ),
    _spec(
        "handover",
        "commit",
        summary=(
            "Staff only: commit transferring social accounts to a target organization (by --to-org "
            "name/UUID and --account <platform>:<handle> or --account-id) using a fresh preview token, "
            "releasing prior failover leases and carrying over warmup readiness."
        ),
        properties={
            "to_org": {
                "type": "string",
                "minLength": 1,
                "maxLength": 200,
                "description": "Target organization name or UUID to receive the social accounts (e.g. 'Fureverdock').",
            },
            "to_organization_id": {
                **_UUID,
                "description": "Target organization UUID (mutually exclusive with --to-org).",
            },
            "account_ids": {
                "type": "array",
                "items": _UUID,
                "minItems": 1,
                "maxItems": 100,
                "description": "Social account UUID to transfer (repeatable via --account-id, up to 100).",
            },
            "accounts": {
                "type": "array",
                "items": _HANDOVER_ACCOUNT_OBJ,
                "minItems": 1,
                "maxItems": 100,
                "description": "Social account handle targets ({platform, handle}; pass via repeatable --account <platform>:<handle> or --platform + --handle).",
            },
            "preview_token": {
                "type": "string",
                "minLength": 1,
                "maxLength": 256,
                "description": "Preview token returned by social-account handover +preview.",
            },
            "carry_warmup_readiness": {
                "type": "boolean",
                "description": (
                    "Carry warmup runs and health checks to the target organization and recompute "
                    "readiness immediately (default true)."
                ),
            },
            "folder": {
                "type": "string",
                "minLength": 1,
                "maxLength": 200,
                "description": (
                    "Optional classification folder path (e.g. 'Sales / Fureverdock / Batch 1') or "
                    "group id to file the transferred accounts into after commit."
                ),
            },
        },
        required=("preview_token",),
        one_of=[
            {"required": ["to_organization_id", "account_ids", "preview_token"]},
            {"required": ["to_org", "accounts", "preview_token"]},
            {"required": ["to_org", "account_ids", "preview_token"]},
            {"required": ["to_organization_id", "accounts", "preview_token"]},
        ],
        risk="write",
        requires_confirmation=True,
        required_roles=("staff",),
        check=_check_handover,
        extra_args=_add_handover_handle_args,
        pre_build=_merge_handover_handle_args,
        run=_handover_commit,
        example=(
            "museoncli social-account handover +commit --to-org Fureverdock "
            "--preview-token pool-account-handover-preview:example "
            "--account ig:@wren.designer --yes"
        ),
        output="Committed organization handover counts and recomputed target-organization readiness.",
    ),
    _spec(
        "folder",
        "list",
        summary=(
            "Staff only: list live ownership/occupancy directory counts alongside editable "
            "classification folders."
        ),
        properties={},
        required_roles=("staff",),
        run=_folder_list,
        example="museoncli social-account folder +list",
        output="Live ownership/occupancy tree, classification folder tree, and live pool totals.",
    ),
    _spec(
        "folder",
        "create",
        summary="Staff only: create a classification folder node (business-type, project, or group).",
        properties={
            "name": {
                "type": "string",
                "minLength": 1,
                "maxLength": 200,
                "description": "Display name of the classification folder.",
            },
            "kind": {
                "type": "string",
                "enum": ["business-type", "project", "group"],
                "description": "Hierarchy level: business-type (root), project, or group (leaf).",
            },
            "parent_id": {
                "type": "string",
                "minLength": 1,
                "maxLength": 200,
                "description": "Parent folder id (required for project and group).",
            },
        },
        required=("name", "kind"),
        risk="write",
        required_roles=("staff",),
        run=_folder_create,
        example="museoncli social-account folder +create --kind business-type --name 'Inhouse'",
        output="Created classification folder node metadata.",
    ),
    _spec(
        "folder",
        "assign",
        summary=(
            "Staff only: file social accounts into a classification folder (or clear their folder) "
            "by --account <platform>:<handle> or --account-id without affecting occupancy or tasks."
        ),
        properties={
            "account_ids": {
                "type": "array",
                "items": _UUID,
                "minItems": 1,
                "maxItems": 100,
                "description": "Social account UUID to classify (repeatable via --account-id).",
            },
            "accounts": {
                "type": "array",
                "items": _HANDOVER_ACCOUNT_OBJ,
                "minItems": 1,
                "maxItems": 100,
                "description": "Social account handle targets (pass via repeatable --account <platform>:<handle> or --platform + --handle).",
            },
            "folder": {
                "type": "string",
                "minLength": 1,
                "maxLength": 200,
                "description": "Target classification folder path ('Business / Project / Group') or leaf group id.",
            },
            "clear": {
                "type": "boolean",
                "description": "Remove accounts from their classification folder instead of filing them.",
            },
        },
        one_of=[
            {"required": ["accounts", "folder"]},
            {"required": ["account_ids", "folder"]},
            {"required": ["accounts", "clear"]},
            {"required": ["account_ids", "clear"]},
        ],
        risk="write",
        required_roles=("staff",),
        check=_check_folder_assign,
        extra_args=_add_handover_handle_args,
        pre_build=_merge_handover_handle_args,
        run=_folder_assign,
        example=(
            "museoncli social-account folder +assign --account ig:@wren.designer "
            "--folder 'Sales / Fureverdock / Batch 1'"
        ),
        output="Updated classification count and resolved target folder metadata.",
    ),
]


def specs() -> list[CommandSpec]:
    return list(SPECS)


def executors() -> dict[str, Any]:
    return dict(EXECUTORS)
