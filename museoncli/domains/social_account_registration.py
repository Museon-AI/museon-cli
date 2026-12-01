"""Registration sets, staff only: one Gmail and the platform accounts registered from it.

The commands follow the work, not the tables. ``registration +list`` is the to-do list (what
is stuck, what is next, on which phone and IP), ``registration +get --gmail`` is one set in
full, and ``+mark-done`` / ``+mark-stuck`` / ``+give-up`` / ``+bulk-record`` record what
happened. ``registration-batch +get`` answers "how far is this batch", and
``registration-reason`` keeps the list of reasons a step gets stuck (the admin page's 失败分组).

Everything addresses a set by its Gmail address and a reason by its name; the CLI looks the
ids up. A step's state is its latest record, so a newer record replaces an earlier success.
Routes: ``/agent-cli/pool-accounts/registration/*`` (the admin page's staff routes).
"""

from __future__ import annotations

import argparse
import csv
import io
import json
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from museoncli.domains._model import CommandSpec, Domain, RiskLevel
from museoncli.domains._shared import _direct_output_schema, _load_structured_args
from museoncli.envelopes import direct_api_envelope
from museoncli.execution import CommandContext, agent_domain_result

ROOT = "/agent-cli/pool-accounts/registration"
STEPS = ("gmail", "youtube", "instagram", "facebook", "tiktok")
PLATFORMS = STEPS[1:]
STATUSES = ("blocked", "in-progress", "not-started", "complete")
TO_DO = ("blocked", "in-progress", "not-started")
COLORS = {"red": "danger", "yellow": "warning", "grey": "neutral"}
MAX_BULK = 500
UNGROUPED = "ungrouped"

GMAIL = {
    "type": "string",
    "minLength": 3,
    "maxLength": 320,
    "description": "The set's Gmail address (case does not matter).",
}
STEP = {"type": "string", "enum": list(STEPS), "description": "Which step: gmail or a platform."}
NOTE = {
    "type": "string",
    "maxLength": 2000,
    "description": "Where it stopped and what the page said. Never a password or code.",
}
REASON = {
    "type": "string",
    "minLength": 1,
    "maxLength": 60,
    "description": "A reason name from registration-reason +list (e.g. 要求绑定手机号).",
}
BATCH_ID = {
    "type": "string",
    "format": "uuid",
    "description": "Batch id from registration-batch +list; default the newest batch.",
}
EXAMPLE_GMAIL = "someone@gmail.com"

EXECUTORS: dict[str, Any] = {}
Run = Callable[[CommandContext, dict[str, Any]], Awaitable[tuple[Any, list[str], list[str]]]]


# -- server calls ------------------------------------------------------------------------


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


async def _reasons(ctx: CommandContext, *, archived: bool = True) -> list[dict[str, Any]]:
    return await _call(
        ctx, "GET", "/failure-groups", params={"include_archived": "true" if archived else None}
    )


def _reason_named(reasons: list[dict[str, Any]], name: str, *, active: bool) -> dict[str, Any]:
    wanted = name.strip().casefold()
    for reason in reasons:
        if reason["name"].strip().casefold() == wanted and not (active and reason["archived"]):
            return reason
    names = ", ".join(r["name"] for r in reasons if not (active and r["archived"]))
    raise LookupError(
        f"not_found: no {'active ' if active else ''}reason named {name!r}. Known: {names}."
    )


async def _batch(ctx: CommandContext, batch_id: str | None) -> dict[str, Any]:
    batches = await _call(ctx, "GET", "/batches")
    if not batches:
        raise ValueError("There is no batch yet; create one with registration-batch +create.")
    if batch_id is None:
        return batches[0]
    for batch in batches:
        if batch["id"] == batch_id:
            return batch
    raise LookupError(f"not_found: no batch {batch_id}; see registration-batch +list.")


# -- shaping: what a person acting on the set needs ----------------------------------------


def _step_state(cell: dict[str, Any] | None, names: dict[str, str]) -> dict[str, Any]:
    if cell is None:
        return {"state": "not-started"}
    state = {"success": "done", "failed": "stuck", "abandoned": "given-up"}[cell["outcome"]]
    out: dict[str, Any] = {"state": state, "at": cell.get("attempted_at")}
    if state == "stuck":
        out["reason"] = names.get(cell.get("failure_group_id") or "", UNGROUPED)
    if cell.get("detail"):
        out["note"] = cell["detail"]
    if cell.get("account"):
        out["account"] = {"id": cell["account"]["id"], "username": cell["account"]["username"]}
    return out


def _next(row: dict[str, Any], names: dict[str, str]) -> str:
    status = row["status"]
    if status == "blocked" and row.get("blocked_step"):
        reason = names.get(row.get("blocked_group_id") or "", UNGROUPED)
        return f"{row['blocked_step']}: {reason}"
    if status == "complete":
        return "nothing left"
    if status == "not_started":
        return "start registering" if row.get("device") else "assign a cloud phone"
    left = [p for p in PLATFORMS if p not in row["cells"]]
    return "register " + " / ".join(left)


def _phone(device: dict[str, Any] | None) -> dict[str, Any] | None:
    if not device:
        return None
    return {
        "name": device.get("name"),
        "status": device.get("status"),
        "ip": device.get("proxy_server"),
        "ip_health": device.get("proxy_health"),
    }


def _set(row: dict[str, Any], names: dict[str, str]) -> dict[str, Any]:
    return {
        "gmail": row["email"],
        "set": row["position"],
        "status": row["status"].replace("_", "-"),
        "next": _next(row, names),
        "phone": _phone(row.get("device")),
        "steps": {step: _step_state(row["cells"].get(step), names) for step in STEPS},
    }


# -- executors ---------------------------------------------------------------------------


async def _list(ctx: CommandContext, a: dict[str, Any]) -> tuple[Any, list[str], list[str]]:
    batch = await _batch(ctx, a.get("batch_id"))
    reasons = await _reasons(ctx)
    names = {r["id"]: r["name"] for r in reasons}
    group = None
    if a.get("stuck_on"):
        group = (
            "none"
            if a["stuck_on"].strip().casefold() == UNGROUPED
            else _reason_named(reasons, a["stuck_on"], active=False)["id"]
        )
    statuses = a.get("status") or ([] if a.get("include_finished") else list(TO_DO))
    page = await _call(
        ctx,
        "GET",
        f"/batches/{batch['id']}/sets",
        params={
            "status": [s.replace("-", "_") for s in statuses] or None,
            "failure_group_id": group,
            "search": a.get("search"),
            "page": a.get("page", 1),
            "page_size": a.get("page_size", 50),
        },
    )
    data = {
        "batch": {"id": batch["id"], "name": batch["name"]},
        "items": [_set(row, names) for row in page["items"]],
        "pagination": {
            "page": page["page"],
            "page_size": page["page_size"],
            "total": page["total"],
            "has_more": page["page"] * page["page_size"] < page["total"],
        },
    }
    steps = ["registration +get --gmail <gmail> shows one set with its history."]
    if not a.get("include_finished") and not a.get("status"):
        steps.append("This lists what still needs doing; --include-finished adds finished sets.")
    return data, [], steps


async def _get(ctx: CommandContext, a: dict[str, Any]) -> tuple[Any, list[str], list[str]]:
    detail = await _call(ctx, "GET", "/sets/lookup", params={"email": a["gmail"]})
    names = {r["id"]: r["name"] for r in await _reasons(ctx)}
    data = _set(detail["set"], names)
    for step, count in (detail.get("attempt_counts") or {}).items():
        data["steps"][step]["tries"] = count
    data["batch"] = detail.get("batch_name")
    data["history"] = [
        {
            "at": h["attempted_at"],
            "step": h["step"],
            "result": {"success": "done", "failed": "stuck", "abandoned": "given-up"}[h["outcome"]],
            **(
                {"reason": names.get(h.get("failure_group_id") or "", UNGROUPED)}
                if h["outcome"] == "failed"
                else {}
            ),
            **({"note": h["detail"]} if h.get("detail") else {}),
            **({"phone": h["device_name"]} if h.get("device_name") else {}),
            "by": h["source"],
        }
        for h in detail.get("history", [])
    ]
    return data, [], []


async def _record(
    ctx: CommandContext, rows: list[dict[str, Any]], source: str
) -> tuple[Any, list[str], list[str]]:
    reasons = await _reasons(ctx)
    attempts = []
    for row in rows:
        attempt: dict[str, Any] = {
            "email": row["gmail"],
            "step": row["step"],
            "outcome": {"done": "success", "stuck": "failed", "given-up": "abandoned"}[
                row["result"]
            ],
            "detail": row.get("note") or "",
        }
        if row["result"] == "stuck" and row.get("reason"):
            if row["reason"].strip().casefold() != UNGROUPED:
                attempt["failure_group_id"] = _reason_named(reasons, row["reason"], active=True)[
                    "id"
                ]
        if row.get("at"):
            attempt["attempted_at"] = row["at"]
        attempts.append(attempt)
    result = await _call(ctx, "POST", "/attempts", body={"attempts": attempts, "source": source})
    data = {"recorded": result["recorded"]}
    if len(rows) == 1:
        data.update(gmail=rows[0]["gmail"], step=rows[0]["step"], result=rows[0]["result"])
    return data, [], ["registration +get --gmail <gmail> shows the set as it is now."]


def _one(result: str) -> Run:
    async def run(ctx: CommandContext, a: dict[str, Any]) -> tuple[Any, list[str], list[str]]:
        return await _record(ctx, [{**a, "result": result}], "staff")

    return run


async def _bulk(ctx: CommandContext, a: dict[str, Any]) -> tuple[Any, list[str], list[str]]:
    return await _record(ctx, a["records"], a.get("source", "script"))


async def _batches(ctx: CommandContext, a: dict[str, Any]) -> tuple[Any, list[str], list[str]]:
    return await _call(ctx, "GET", "/batches"), [], []


async def _batch_get(ctx: CommandContext, a: dict[str, Any]) -> tuple[Any, list[str], list[str]]:
    batch = await _batch(ctx, a.get("id"))
    overview = await _call(ctx, "GET", f"/batches/{batch['id']}/overview")
    reasons = {r["id"]: r for r in await _reasons(ctx)}
    total = overview["total"]
    data = {
        "batch": {"id": batch["id"], "name": batch["name"], "source": batch.get("source")},
        "sets": total,
        "progress": {s["step"]: f"{s['done']}/{total}" for s in overview["funnel"]},
        "status": {k.replace("_", "-"): v for k, v in overview["status_counts"].items()},
        "to_handle": sorted(
            (
                {
                    "reason": reasons[q["failure_group_id"]]["name"]
                    if q["failure_group_id"] in reasons
                    else UNGROUPED,
                    "what_to_do": reasons.get(q["failure_group_id"] or "", {}).get("description"),
                    "sets": q["count"],
                }
                for q in overview["queue"]
            ),
            key=lambda q: -q["sets"],
        ),
    }
    return data, [], ["registration +list --stuck-on <reason> lists the sets behind one reason."]


async def _batch_create(ctx: CommandContext, a: dict[str, Any]) -> tuple[Any, list[str], list[str]]:
    result = await _call(
        ctx,
        "POST",
        "/batches",
        body={"name": a["name"], "emails": a["gmails"], "source": a.get("source", "")},
    )
    warnings = []
    if result["missing_emails"]:
        warnings.append(
            f"{len(result['missing_emails'])} Gmail(s) are not in the credential vault and were "
            "left out; import them first (credentials +bulk-upsert or the Feishu sync)."
        )
    return result, warnings, []


async def _reason_list(ctx: CommandContext, a: dict[str, Any]) -> tuple[Any, list[str], list[str]]:
    rows = await _reasons(ctx, archived=bool(a.get("include_archived")))
    color = {v: k for k, v in COLORS.items()}
    return (
        [
            {
                "id": r["id"],
                "name": r["name"],
                "what_to_do": r["description"],
                "color": color[r["tone"]],
                "archived": r["archived"],
            }
            for r in rows
        ],
        [],
        [],
    )


async def _reason_create(
    ctx: CommandContext, a: dict[str, Any]
) -> tuple[Any, list[str], list[str]]:
    body = {"name": a["name"], "description": a.get("what_to_do", "")}
    if a.get("color"):
        body["tone"] = COLORS[a["color"]]
    return await _call(ctx, "POST", "/failure-groups", body=body), [], []


async def _reason_update(
    ctx: CommandContext, a: dict[str, Any]
) -> tuple[Any, list[str], list[str]]:
    reasons = await _reasons(ctx)
    reason = _reason_named(reasons, a["name"], active=False)
    body: dict[str, Any] = {}
    if "rename" in a:
        if not str(a["rename"]).strip():
            raise ValueError("--rename needs a non-empty name.")
        body["name"] = a["rename"]
    if "what_to_do" in a:
        body["description"] = a["what_to_do"]
    if a.get("color"):
        body["tone"] = COLORS[a["color"]]
    if "archived" in a:
        body["archived"] = a["archived"]
    if not body:
        raise ValueError("Nothing to change: give --rename, --what-to-do, --color or --archived.")
    return await _call(ctx, "PATCH", f"/failure-groups/{reason['id']}", body=body), [], []


# -- spec builder --------------------------------------------------------------------------


def _read(path: str, *, flag: str) -> str:
    try:
        return Path(path).read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise ValueError(f"{flag}: cannot read {path} ({exc.strerror}).") from None


def _load_records(path: str) -> list[dict[str, Any]]:
    text = _read(path, flag="--file")
    suffix = Path(path).suffix.lower()
    if suffix == ".csv":
        return [
            {(k or "").strip(): (v or "").strip() for k, v in row.items()}
            for row in csv.DictReader(io.StringIO(text))
        ]
    try:
        if suffix == ".jsonl":
            return [json.loads(line) for line in text.splitlines() if line.strip()]
        loaded = json.loads(text)
    except ValueError as exc:
        raise ValueError(f"--file: {path} is not valid JSON ({exc}).") from None
    if isinstance(loaded, dict):
        if "records" not in loaded:
            raise ValueError("--file: a JSON object needs a records list.")
        loaded = loaded["records"]
    return loaded


RECORD_KEYS = ("gmail", "step", "result", "reason", "note", "at")


def _check_records(records: Any) -> list[dict[str, Any]]:
    if not isinstance(records, list) or not records:
        raise ValueError("Give at least one record (--file or --args-json records).")
    if len(records) > MAX_BULK:
        raise ValueError(f"At most {MAX_BULK} records per call.")
    out = []
    for n, row in enumerate(records, start=1):
        if not isinstance(row, dict):
            raise ValueError(f"Record {n} is not an object.")
        unknown = sorted(set(row) - set(RECORD_KEYS))
        if unknown:
            raise ValueError(
                f"Record {n} has unknown field(s) {', '.join(unknown)}; "
                f"allowed: {', '.join(RECORD_KEYS)}."
            )
        row = {k: v for k, v in row.items() if v not in (None, "")}
        missing = [k for k in ("gmail", "step", "result") if k not in row]
        if missing:
            raise ValueError(f"Record {n} is missing {', '.join(missing)}.")
        if row["step"] not in STEPS:
            raise ValueError(f"Record {n}: step must be one of {', '.join(STEPS)}.")
        if row["result"] not in ("done", "stuck", "given-up"):
            raise ValueError(f"Record {n}: result must be done, stuck or given-up.")
        if row["result"] != "stuck" and row.get("reason"):
            raise ValueError(f"Record {n}: only a stuck record has a reason.")
        out.append(row)
    return out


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
    risk: RiskLevel = "read",
    check: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
    executors: dict[str, Any] | None = None,
) -> CommandSpec:
    """One staff social-account command; other modules pass their own ``executors``."""
    props = dict(properties)
    if risk != "read":
        props["dry_run"] = {
            "type": "boolean",
            "description": "Check the input and show it; send nothing.",
        }
    schema = {
        "type": "object",
        "properties": props,
        "required": list(required),
        "additionalProperties": False,
    }
    name = f"{Domain.SOCIAL_ACCOUNT.value}.{resource}-{action}"

    def add_arguments(parser: argparse.ArgumentParser) -> None:
        parser.add_argument("--args-json")
        parser.add_argument("--args-file")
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
            parser.add_argument("--" + key.replace("_", "-"), **kwargs)
        if "records" in props:
            parser.add_argument(
                "--file", dest="records_file", help="Records as .jsonl, .json or .csv."
            )

    def build(args: argparse.Namespace) -> dict[str, Any]:
        if getattr(args, "args_json", None) and getattr(args, "args_file", None):
            raise ValueError("Use only one of --args-json and --args-file.")
        payload = _load_structured_args(args)
        # --dry-run is decided by dispatch from the flag; a structured dry_run must not be
        # dropped on the way and turn a preview into a write.
        if payload.pop("dry_run", False) is True and risk != "read":
            args.dry_run = True
        for key in props:
            if key != "dry_run" and hasattr(args, key):
                if key in payload:
                    raise ValueError(f"{key} is given both as a flag and in --args-json.")
                payload[key] = getattr(args, key)
        if getattr(args, "records_file", None):
            if "records" in payload:
                raise ValueError("Give records with --file or in --args-json, not both.")
            payload["records"] = _load_records(args.records_file)
        unknown = sorted(set(payload) - set(props) - {"organization_id"})
        if unknown:
            raise ValueError(f"Unknown input field(s): {', '.join(unknown)}.")
        missing = [k for k in required if payload.get(k) in (None, "", [])]
        if missing:
            raise ValueError(
                "Missing required input: " + ", ".join("--" + m.replace("_", "-") for m in missing)
            )
        return check(payload) if check else payload

    async def execute(ctx: CommandContext) -> dict[str, Any]:
        arguments = {k: v for k, v in ctx.arguments.items() if k != "dry_run"}
        data, warnings, next_steps = await run(ctx, arguments)
        envelope = direct_api_envelope(name, data, site_url=ctx.cfg.site_url)
        envelope["warnings"] = [*envelope["warnings"], *warnings]
        envelope["next_steps"] = [*envelope["next_steps"], *next_steps]
        return envelope

    (EXECUTORS if executors is None else executors)[name] = execute
    return CommandSpec(
        domain=Domain.SOCIAL_ACCOUNT,
        resource=resource,
        shortcut="+" + action,
        summary="Staff only: " + summary,
        risk_level=risk,
        execution="direct",
        adapter_tool_name=f"social_account_{resource}_{action}".replace("-", "_"),
        input_schema=schema,
        output_schema=_direct_output_schema(output),
        examples=[example],
        add_arguments=add_arguments,
        build_arguments=build,
        supports_dry_run=risk != "read",
        required_roles=("staff",),
    )


def _check_gmails(payload: dict[str, Any]) -> dict[str, Any]:
    gmails = [g.strip() for g in payload.get("gmails", []) if g.strip()]
    if payload.get("gmails_file"):
        text = _read(payload.pop("gmails_file"), flag="--gmails-file")
        gmails += [g.strip() for g in text.replace(",", "\n").splitlines() if g.strip()]
    if not gmails:
        raise ValueError("Give the batch's Gmails with --gmails (repeat) or --gmails-file.")
    unique = list({g.lower(): g for g in reversed(gmails)}.values())[::-1]
    return {**payload, "gmails": unique}


def specs() -> list[CommandSpec]:
    page = {
        "page": {"type": "integer", "minimum": 1, "description": "Page number, starting at 1."},
        "page_size": {
            "type": "integer",
            "minimum": 1,
            "maximum": 200,
            "description": "Sets per page (1-200, default 50).",
        },
    }
    mark = {"gmail": GMAIL, "step": STEP, "note": NOTE}
    return [
        _spec(
            "registration",
            "list",
            summary=(
                "The to-do list of a registration batch: each set (one Gmail and its accounts) "
                "with its status, the next thing to do, its cloud phone and IP, and every step "
                "(done / stuck + reason / given-up / not-started). By default it lists what "
                "still needs doing in the newest batch; --stuck-on narrows to one reason, "
                "--include-finished adds finished sets."
            ),
            properties={
                "batch_id": BATCH_ID,
                "stuck_on": {
                    **REASON,
                    "description": "Only sets stuck on this reason (or 'ungrouped').",
                },
                "status": {
                    "type": "array",
                    "items": {"type": "string", "enum": list(STATUSES)},
                    "description": "Only these statuses (repeat); default blocked, in-progress, "
                    "not-started.",
                },
                "include_finished": {"type": "boolean", "description": "Finished sets too."},
                "search": {
                    "type": "string",
                    "maxLength": 200,
                    "description": "Gmail, account username or phone name contains this.",
                },
                **page,
            },
            run=_list,
            example="museoncli social-account registration +list --stuck-on 要求绑定手机号",
            output="data.batch, data.items (gmail, set, status, next, phone, steps), page_info.",
        ),
        _spec(
            "registration",
            "get",
            summary=(
                "One set in full, named by its Gmail: status, next thing to do, cloud phone and "
                "IP, each step's state with its account, reason, note and number of tries, and "
                "its history, newest first (up to 200 records)."
            ),
            properties={"gmail": GMAIL},
            required=("gmail",),
            run=_get,
            example=f"museoncli social-account registration +get --gmail {EXAMPLE_GMAIL}",
            output="data: gmail, batch, set, status, next, phone, steps, history.",
        ),
        _spec(
            "registration",
            "mark-done",
            summary=(
                "Record that a step succeeded for a set (Gmail signed in, or the platform "
                "account registered). It replaces the step's earlier state. The account itself "
                "shows up once it is imported (CSV or Feishu sync)."
            ),
            properties=mark,
            required=("gmail", "step"),
            run=_one("done"),
            risk="write",
            example=(
                f"museoncli social-account registration +mark-done --gmail {EXAMPLE_GMAIL} "
                "--step youtube"
            ),
            output="data: recorded, gmail, step, result.",
        ),
        _spec(
            "registration",
            "mark-stuck",
            summary=(
                "Record that a step is stuck, with the reason (a name from registration-reason "
                "+list, which decides the to-do group) and a note on where it stopped. It "
                "replaces the step's earlier state, a success included."
            ),
            properties={**mark, "reason": REASON},
            required=("gmail", "step", "reason"),
            run=_one("stuck"),
            risk="write",
            example=(
                f"museoncli social-account registration +mark-stuck --gmail {EXAMPLE_GMAIL} "
                "--step tiktok --reason 要求绑定手机号 --note 'asked for a phone after birthday'"
            ),
            output="data: recorded, gmail, step, result.",
        ),
        _spec(
            "registration",
            "give-up",
            summary=(
                "Record that a step will not be done for this set (for example TikTok that "
                "insists on a phone number). The set leaves the to-do list once every platform "
                "is done or given up."
            ),
            properties=mark,
            required=("gmail", "step"),
            run=_one("given-up"),
            risk="write",
            example=(
                f"museoncli social-account registration +give-up --gmail {EXAMPLE_GMAIL} "
                "--step tiktok --note 'no phone numbers available'"
            ),
            output="data: recorded, gmail, step, result.",
        ),
        _spec(
            "registration",
            "bulk-record",
            summary=(
                f"Record up to {MAX_BULK} results at once, for a registration script: --file "
                "(.jsonl, .json or .csv) with gmail, step, result (done / stuck / given-up), "
                "reason (stuck only), note and at (ISO time with timezone, default now). "
                "All-or-nothing: one bad row records nothing."
            ),
            properties={
                "records": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "gmail": GMAIL,
                            "step": STEP,
                            "result": {"type": "string", "enum": ["done", "stuck", "given-up"]},
                            "reason": REASON,
                            "note": NOTE,
                            "at": {"type": "string", "format": "date-time"},
                        },
                        "required": ["gmail", "step", "result"],
                        "additionalProperties": False,
                    },
                    "maxItems": MAX_BULK,
                },
                "source": {
                    "type": "string",
                    "enum": ["script", "staff"],
                    "description": "Who produced the results (default script).",
                },
            },
            required=("records",),
            run=_bulk,
            risk="write",
            check=lambda p: {**p, "records": _check_records(p.get("records"))},
            example=(
                "museoncli social-account registration +bulk-record --file results.jsonl --dry-run"
            ),
            output="data.recorded: how many results were recorded.",
        ),
        _spec(
            "registration-batch",
            "list",
            summary="The registration batches, newest first, with how many sets each holds.",
            properties={},
            run=_batches,
            example="museoncli social-account registration-batch +list",
            output="data: id, name, source, created_at, member_count per batch.",
        ),
        _spec(
            "registration-batch",
            "get",
            summary=(
                "How far a batch is (default the newest): sets with Gmail signed in and with "
                "each platform done, sets per status, and what is stuck grouped by reason with "
                "what to do about it."
            ),
            properties={"id": BATCH_ID},
            run=_batch_get,
            example="museoncli social-account registration-batch +get",
            output="data: batch, sets, progress, status, to_handle.",
        ),
        _spec(
            "registration-batch",
            "create",
            summary=(
                "Start a batch from Gmails already in the credential vault (they keep the order "
                "given, which becomes their set number). Gmails not in the vault are reported "
                "and left out."
            ),
            properties={
                "name": {
                    "type": "string",
                    "minLength": 1,
                    "maxLength": 200,
                    "description": "Batch name, e.g. '2026-12-01 账号登录小分队'.",
                },
                "gmails": {
                    "type": "array",
                    "items": {"type": "string", "minLength": 3, "maxLength": 320},
                    "maxItems": 1000,
                    "description": "Gmail addresses (repeat).",
                },
                "gmails_file": {"type": "string", "description": "A file with one Gmail per line."},
                "source": {
                    "type": "string",
                    "maxLength": 200,
                    "description": "Where the batch came from (a Feishu group, an order).",
                },
            },
            required=("name",),
            run=_batch_create,
            risk="write",
            check=_check_gmails,
            example=(
                "museoncli social-account registration-batch +create --name '2026-12-01 批次' "
                "--gmails-file gmails.txt --dry-run"
            ),
            output="data: id, added, missing_emails.",
        ),
        _spec(
            "registration-reason",
            "list",
            summary=(
                "The reasons a registration step gets stuck, which group the to-do list, with "
                "what to do about each. --include-archived also shows retired ones."
            ),
            properties={
                "include_archived": {
                    "type": "boolean",
                    "description": "Also list archived reasons.",
                }
            },
            run=_reason_list,
            example="museoncli social-account registration-reason +list",
            output="data: id, name, what_to_do, color, archived per reason.",
        ),
        _spec(
            "registration-reason",
            "create",
            summary="Add a reason a step can get stuck on, with what to do about it.",
            properties={
                "name": {**REASON, "description": "The reason's name."},
                "what_to_do": {
                    "type": "string",
                    "maxLength": 300,
                    "description": "What happened and what to do.",
                },
                "color": {
                    "type": "string",
                    "enum": list(COLORS),
                    "description": "red (default), yellow or grey.",
                },
            },
            required=("name",),
            run=_reason_create,
            risk="write",
            example=(
                "museoncli social-account registration-reason +create --name 账号被封 "
                "--what-to-do '换一个 Gmail 重来' --color yellow"
            ),
            output="data: the reason as saved.",
        ),
        _spec(
            "registration-reason",
            "update",
            summary=(
                "Rename a reason, change what to do or its color, or archive it (--archived): "
                "an archived reason can't be picked any more, and history keeps it."
            ),
            properties={
                "name": {**REASON, "description": "The reason to change, by its current name."},
                "rename": {**REASON, "description": "Its new name."},
                "what_to_do": {
                    "type": "string",
                    "maxLength": 300,
                    "description": "What happened and what to do.",
                },
                "color": {
                    "type": "string",
                    "enum": list(COLORS),
                    "description": "red, yellow or grey.",
                },
                "archived": {"type": "boolean", "description": "Archive or restore it."},
            },
            required=("name",),
            run=_reason_update,
            risk="write",
            example=(
                "museoncli social-account registration-reason +update --name 其他待人工 "
                "--rename 页面报错"
            ),
            output="data: the reason as saved.",
        ),
    ]
