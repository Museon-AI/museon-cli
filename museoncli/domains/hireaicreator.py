"""HireAICreator resource commands: existing APIs and explicit inputs."""

from __future__ import annotations

import argparse
import json
import re
from dataclasses import replace
from datetime import date, datetime
from pathlib import Path
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from museoncli.domains._legacy_workspace import keeps_workspace
from museoncli.domains._model import STAFF_OR_HOSTED_AGENT_POLICY, CommandSpec, Domain
from museoncli.domains._shared import _direct_output_schema
from museoncli.envelopes import direct_api_envelope
from museoncli.execution import CommandContext

# Schemas describe the supported API subset. No server defaults are filled in:
# omitted, null, false and zero retain their distinct meanings.
S = {"type": "string", "minLength": 1}
U = {"type": "string", "format": "uuid"}
POSITIVE_INT = {"type": "integer", "minimum": 1}
B = {"type": "boolean"}
D = {"type": "string", "format": "date"}
DT = {"type": "string", "format": "date-time"}
TZ = {"type": "string", "format": "timezone"}


def obj(properties: dict[str, Any], required: tuple[str, ...] = ()) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": properties,
        "required": list(required),
        "additionalProperties": False,
    }


def arr(items: dict[str, Any], minimum: int = 0, maximum: int = 300) -> dict[str, Any]:
    return {"type": "array", "items": items, "minItems": minimum, "maxItems": maximum}


def nullable(schema: dict[str, Any]) -> dict[str, Any]:
    return {
        **schema,
        "type": [schema["type"], "null"],
        **({"enum": [*schema["enum"], None]} if "enum" in schema else {}),
    }


def enum(*values: str) -> dict[str, Any]:
    # CLI flags and structured input both use kebab-case; wire uses API enum values.
    return {"type": "string", "enum": list(values)}


def model_id(*values: str) -> dict[str, Any]:
    # Provider model IDs retain hyphens on the wire, unlike API business enums.
    return {**enum(*values), "x-preserve-wire-value": True}


PAGE = {"page": POSITIVE_INT, "page_size": {"type": "integer", "minimum": 1, "maximum": 100}}
SEARCH_PAGE = {**PAGE, "search": S}
ACTOR_GENDER = enum("female", "male", "androgynous")
ACTOR_AGE = enum("18-24", "25-34", "35-44", "45-54", "55-64", "65-plus")
ACTOR_GENERATION_ITEM = obj(
    {
        "persona_id": U,
        "presentation_gender": ACTOR_GENDER,
        "apparent_age_group": ACTOR_AGE,
        "name": nullable({"type": "string", "minLength": 1, "maxLength": 200}),
        "bio": nullable({"type": "string", "minLength": 1, "maxLength": 2000}),
        "prompt": nullable({"type": "string", "minLength": 1, "maxLength": 4000}),
        "actor_count": {"type": "integer", "minimum": 1, "maximum": 100},
    },
    ("persona_id", "presentation_gender", "apparent_age_group"),
)
DIRECTIONS = obj({"pov": nullable(S), "text_overlay": nullable(S), "caption": nullable(S)})
GENERATION_OPTIONS = obj(
    {
        "image_model": model_id(
            "auto",
            "gpt-image-2.5-flare",
            "gpt-image-2.5-sunburst",
            "gpt-image-2",
            "nano-banana-2",
            "nano-banana-pro",
        ),
        "video_model": model_id(
            "auto",
            "kling-3-standard",
            "minimax-h3-max",
            "minimax-h3-max-turbo",
            "compshare-h3",
        ),
        "duration_policy": enum("match_source_nearest_supported"),
        "duration_seconds": nullable({"type": "integer", "minimum": 3, "maximum": 15}),
        "reference_image_media_ids": {
            "type": "object",
            "propertyNames": {"format": "uuid"},
            "additionalProperties": U,
            "maxProperties": 100,
        },
        "generate_audio": B,
        "image_resolution": enum("1K", "2K", "4K"),
    }
)

CLIP_RULE = obj(
    {
        "position": POSITIVE_INT,
        "tag_ids": arr(U, maximum=50),
        "selection_mode": enum("random", "manual"),
        "clip_id": nullable(U),
    },
    ("position",),
)
CREATIVE = obj(
    {
        "format_id": nullable(U),
        "reference_hook_id": nullable(U),
        "ai_hook_item_id": nullable(U),
        "hook_resolution": enum("original", "480p"),
        "demo_id": nullable(U),
        "clip_rules": nullable(arr(CLIP_RULE, 1, 50)),
        "pov_id": nullable(U),
        "pov_text": nullable(S),
        "composition_bgm_id": nullable(U),
    }
)
QUANTITY = obj(
    {
        "mode": enum("schedule", "fixed-count"),
        "start_date": nullable(D),
        "publishing_day_count": nullable(POSITIVE_INT),
        "posts_per_account_per_day": nullable(POSITIVE_INT),
        "content_count": nullable(POSITIVE_INT),
    },
    ("mode",),
)
SLOT = obj(
    {"publishing_account_id": S, "scheduled_at": DT}, ("publishing_account_id", "scheduled_at")
)
PLAN = {
    "campaign_id": nullable(U),
    "name": S,
    "quantity": QUANTITY,
    "publishing_account_ids": arr(S, 1),
    "creative_inputs": arr(CREATIVE, 1),
    "composition_source": enum("demo", "clips", "hook-only", "demo-only"),
    "category_selections": arr(obj({"key_id": U, "tag_ids": arr(U)}, ("key_id",))),
    "include_bgm": B,
    "schedule_timezone": nullable(TZ),
    "schedule_slots": nullable(arr(SLOT, 1)),
}
PLAN_REQUIRED = ("name", "quantity", "publishing_account_ids", "creative_inputs")
CLIP_ITEM = obj(
    {
        "client_key": S,
        "name": S,
        "source_video_media_id": U,
        "reusable": B,
        "usage_limit": {"type": "integer"},
        "description": {"type": "string"},
        "text_overlay_enabled": B,
        "text_overlay_input_mode": enum("direction", "draft-copy"),
        "duration_ms": nullable(POSITIVE_INT),
        "target_duration_ms": nullable({"type": "integer", "minimum": 100}),
        "width": nullable(POSITIVE_INT),
        "height": nullable(POSITIVE_INT),
        "tags": arr(obj({"key": S, "value": S}, ("key", "value")), 1, 50),
        "mapping_version": POSITIVE_INT,
        "relative_path": S,
    },
    (
        "client_key",
        "name",
        "source_video_media_id",
        "reusable",
        "usage_limit",
        "tags",
        "mapping_version",
        "relative_path",
    ),
)
ASSIGN_ITEM = obj(
    {"clip_id": U, "expected_version": POSITIVE_INT, "publishing_account_id": nullable(U)},
    ("clip_id", "expected_version"),
)
BULK_SLOT = obj(
    {
        "video_id": U,
        "expected_version": POSITIVE_INT,
        "publishing_account_id": S,
        "scheduled_at": DT,
        "schedule_timezone": TZ,
    },
    ("video_id", "expected_version", "publishing_account_id", "scheduled_at"),
)
UNSCHEDULED_UPLOAD_NOTE = (
    "Future publish time with a timezone offset. Omit or null leaves the video unscheduled: "
    "it stays approved and never publishes until hireaicreator video +bulk-schedule gives it a "
    "time. There is no publish-now value; to publish soon, pass a time a few minutes ahead."
)
UPLOADED_VIDEO_ITEM = obj(
    {
        "media_id": U,
        "publishing_account_ids": arr(S, 1, 100),
        "caption": {"type": "string", "minLength": 1, "maxLength": 2200},
        "scheduled_at": {
            **nullable(DT),
            "description": UNSCHEDULED_UPLOAD_NOTE,
        },
        "schedule_timezone": TZ,
    },
    ("media_id", "publishing_account_ids", "caption"),
)
FILTER = obj(
    {
        "time_zone": nullable(TZ),
        "publishing_account_ids": arr(S, maximum=5000),
        "device_kind": nullable(enum("cloud-phone", "real-device")),
        "scheduled_from": nullable(DT),
        "scheduled_to": nullable(DT),
        "video_ids": arr(U, maximum=5000),
    }
)
SHARE = {
    "collection_kind": enum("test-group", "warmup-plan", "video-filter"),
    "collection_id": nullable(U),
    "rotate": B,
    "video_filter": nullable(FILTER),
}
BATCH_STATUSES = (
    "queued",
    "running",
    "awaiting-review",
    "partially-completed",
    "completed",
    "failed",
    "cancelled",
)
ITEM_STATUSES = (
    "queued",
    "image-prompt-generating",
    "awaiting-image-prompt",
    "first-frame-generating",
    "awaiting-first-frame",
    "video-ready",
    "awaiting-video-submit",
    "video-generating",
    "completed",
    "failed",
    "cancelled",
)


def _validate(value: Any, schema: dict[str, Any], field: str = "input") -> None:
    kinds = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
    if value is None and "null" in kinds:
        return
    kind = next(k for k in kinds if k != "null")
    valid = {
        "object": isinstance(value, dict),
        "array": isinstance(value, list),
        "string": isinstance(value, str),
        "integer": type(value) is int,
        "number": type(value) in (int, float),
        "boolean": type(value) is bool,
    }[kind]
    if not valid:
        raise ValueError(f"{field} must be {kind}")
    if "enum" in schema and value not in schema["enum"]:
        raise ValueError(f"{field} must be one of {schema['enum']}")
    if kind == "object":
        properties = schema.get("properties", {})
        additional = schema.get("additionalProperties", False)
        unknown = set(value) - set(properties) if additional is False else set()
        missing = set(schema.get("required", ())) - set(value)
        if len(value) > schema.get("maxProperties", len(value)):
            raise ValueError(f"{field} has too many properties")
        if unknown or missing:
            raise ValueError(
                f"{field}: unknown fields {sorted(unknown)}; missing fields {sorted(missing)}"
            )
        for key, child in value.items():
            if "propertyNames" in schema:
                _validate(key, {"type": "string", **schema["propertyNames"]}, field)
            child_schema = properties.get(key, additional)
            if isinstance(child_schema, dict):
                _validate(child, child_schema, f"{field}.{key}")
    elif kind == "array":
        if not schema.get("minItems", 0) <= len(value) <= schema.get("maxItems", len(value)):
            raise ValueError(f"{field} has an invalid item count")
        if schema.get("uniqueItems") and len(
            {json.dumps(item, sort_keys=True) for item in value}
        ) != len(value):
            raise ValueError(f"{field} must contain unique items")
        for child in value:
            _validate(child, schema["items"], f"{field}[]")
    elif kind in ("integer", "number") and not schema.get("minimum", value) <= value <= schema.get(
        "maximum", value
    ):
        raise ValueError(f"{field} is outside its allowed range")
    elif kind in ("integer", "number") and "multipleOf" in schema:
        if value % schema["multipleOf"] != 0:
            raise ValueError(f"{field} must be a multiple of {schema['multipleOf']}")
    elif kind == "string":
        if "pattern" in schema and re.search(schema["pattern"], value) is None:
            raise ValueError(f"{field} does not match the required pattern")
        if len(value) < schema.get("minLength", 0) or len(value) > schema.get(
            "maxLength", len(value)
        ):
            raise ValueError(f"{field} has invalid length")
        fmt = schema.get("format")
        try:
            if fmt == "uuid":
                UUID(value)
            elif fmt == "date":
                date.fromisoformat(value)
            elif fmt == "date-time":
                if datetime.fromisoformat(value.replace("Z", "+00:00")).utcoffset() is None:
                    raise ValueError("timezone offset required")
            elif fmt == "timezone":
                ZoneInfo(value)
        except (ValueError, ZoneInfoNotFoundError) as exc:
            raise ValueError(f"{field}: invalid {fmt}") from exc


def _wire(value: Any, schema: dict[str, Any]) -> Any:
    if value is None:
        return None
    if isinstance(value, dict):
        return {
            key: _wire(
                child, schema.get("properties", {}).get(key, schema.get("additionalProperties", {}))
            )
            for key, child in value.items()
        }
    if isinstance(value, list):
        return [_wire(child, schema["items"]) for child in value]
    return (
        value.replace("-", "_")
        if "enum" in schema and not schema.get("x-preserve-wire-value")
        else value
    )


def _load(
    args: argparse.Namespace, properties: dict[str, Any], required: tuple[str, ...]
) -> dict[str, Any]:
    if (
        getattr(args, "args_json", None) is not None
        and getattr(args, "args_file", None) is not None
    ):
        raise ValueError("Use exactly one of --args-json and --args-file")
    value = getattr(args, "args_json", None)
    if getattr(args, "args_file", None) is not None:
        value = Path(args.args_file).read_text(encoding="utf-8")
    payload = json.loads(value) if value is not None else {}
    if not isinstance(payload, dict):
        raise ValueError("Structured input must be an object")
    for key in properties:
        if hasattr(args, key):
            if key in payload:
                raise ValueError(f"{key} is supplied both as JSON and a flag")
            payload[key] = getattr(args, key)
            if key.endswith("_ids") and properties[key].get("items", {}).get("type") == "string":
                # Flags accept CSV and repetition; structured arrays stay literal.
                # Split before validation so maxItems still counts individual IDs.
                payload[key] = [item.strip() for value in payload[key] for item in value.split(",")]
    _validate(payload, obj(properties, required))
    return payload


EXECUTORS: dict[str, Any] = {}


# Actions are a verb or a verb with its object (docs/cli-surface-conventions.md).
# Commands renamed to that shape keep answering to their old names, hidden from
# help and with a deprecation warning, until those names are retired.
LEGACY_ACTIONS: dict[tuple[str, str], tuple[str, ...]] = {
    ("account", "get-assets"): ("assets-get",),
    ("account", "set-actor"): ("actor-set",),
    ("account", "set-persona"): ("persona-set",),
    ("account", "check-eligibility"): ("eligibility",),
    ("actor", "get-access"): ("access",),
    ("actor", "preview-assign"): ("assign-preview",),
    ("actor", "create-from-persona"): ("from-persona",),
    ("actor", "create-batch"): ("batch-create",),
    ("actor", "get-batch"): ("batch-get",),
    ("actor", "list-batch-items"): ("batch-items",),
    ("actor", "select-batch-items"): ("batch-select",),
    ("format", "list-tags"): ("tags",),
    ("format", "get-warmup-readiness"): ("warmup-readiness",),
    ("format", "update"): ("patch",),
    ("batch", "list-items"): ("items",),
    ("clip", "bulk-create"): ("batch-create",),
    ("video", "get-readiness"): ("readiness",),
    ("video", "create-from-upload"): ("from-upload",),
    ("video", "get-render"): ("render-get",),
    ("video", "commit-candidates"): ("candidates-commit",),
    ("video", "regenerate-ai-hook"): ("ai-hook-regenerate",),
    ("video", "regenerate-pov"): ("pov-regenerate",),
    ("video", "regenerate-text-overlay"): ("text-overlay-regenerate",),
    ("video", "regenerate-caption"): ("caption-regenerate",),
    ("video", "generate-ai-hook-candidate"): ("ai-hook-candidate",),
    ("video", "generate-pov-candidate"): ("pov-candidate",),
    ("plan", "get-capacity"): ("capacity",),
    ("warmup", "list-journeys"): ("journeys",),
    ("warmup", "list-accounts"): ("accounts",),
    ("warmup", "get-account-stats"): ("account-stats",),
    ("warmup", "get-readiness"): ("readiness",),
    ("warmup", "get-journey"): ("journey-get",),
    ("warmup", "preview-deletion"): ("deletion-preview",),
    ("delivery", "get-export"): ("export-get",),
    ("delivery", "bulk-export"): ("export-batch",),
    ("test-group", "get-overview"): ("overview",),
    ("test-group", "get-category-requirements"): ("category-requirements",),
    ("test-group", "list-category-options"): ("category-options",),
    ("test-group", "set-category"): ("category-set",),
    ("test-group", "get-hook-target"): ("hook-target",),
    ("test-group", "set-content"): ("content-set",),
    ("test-group", "set-content-group"): ("content-group-set",),
    ("test-group", "list-accounts"): ("accounts",),
    ("test-group", "set-accounts"): ("accounts-set",),
    ("test-group", "transfer-accounts"): ("accounts-transfer",),
    ("test-group", "assign-accounts"): ("accounts-assign",),
    ("test-group", "set-schedule"): ("schedule-set",),
    ("test-group", "get-publishing"): ("publishing",),
    ("test-group", "list-publishing-accounts"): ("publishing-accounts",),
    ("calendar", "get-month"): ("month",),
    ("calendar", "get-day"): ("day",),
}


def _warn_unscheduled_uploads(result: dict[str, Any]) -> None:
    data = result.get("data")
    items = data.get("items") if isinstance(data, dict) else None
    unscheduled = [
        str(item.get("id"))
        for item in items or []
        if isinstance(item, dict)
        and item.get("status") == "approved"
        and not item.get("scheduled_at")
    ]
    if not unscheduled:
        return
    result["warnings"].append(
        f"{len(unscheduled)} uploaded video(s) have no scheduled_at and will not publish: "
        + ", ".join(unscheduled)
    )
    result["next_steps"].append(
        "Schedule them with hireaicreator video +bulk-schedule (video id, version, account, future time)."
    )


def _command(
    resource: str,
    action: str,
    method: str,
    path: str,
    properties: dict[str, Any],
    *,
    required: tuple[str, ...] = (),
    workspace: str = "query",
    version: int = 2,
    write: bool = False,
    idempotent: bool = False,
    summary: str,
    readback: str = "",
    path_key: str = "id",
    flags: dict[str, str] | None = None,
    query_fields: tuple[str, ...] = (),
    requires_confirmation: bool = False,
    destructive: bool = False,
    domain: Domain = Domain.HIRE_AI_CREATOR,
) -> CommandSpec:
    props = dict(properties)
    path_keys = tuple(re.findall(r"\{([^}]+)\}", path))
    for key in path_keys:
        props.setdefault(
            key, {"type": "string", "minLength": 6, "maxLength": 100} if key == "token" else U
        )
        required = (key, *required)
    # Only hireaicreator keeps a workspace input (see _legacy_workspace); every other
    # domain built here (publish, cloud-phone) addresses the organization alone.
    takes_workspace = workspace != "resource" and keeps_workspace(domain)
    if takes_workspace:
        props["workspace_id"] = U
    if idempotent:
        props["idempotency_key"] = {"type": "string", "minLength": 8, "maxLength": 200}
        required = (*required, "idempotency_key")
    schema = obj(props, required)
    name = f"{domain.value}.{resource}-{action}"
    aliases = flags or {}

    def add_arguments(parser: argparse.ArgumentParser) -> None:
        parser.add_argument("--args-json")
        parser.add_argument("--args-file")
        for key, field in props.items():
            kind = field["type"]
            base = next((x for x in kind if x != "null"), None) if isinstance(kind, list) else kind
            if base == "object" or (base == "array" and field["items"]["type"] == "object"):
                continue
            option = aliases.get(key, "--" + key.replace("_", "-"))
            kwargs: dict[str, Any] = {"dest": key, "default": argparse.SUPPRESS}
            item = field["items"] if base == "array" else field
            if base == "boolean":
                kwargs["action"] = argparse.BooleanOptionalAction
            elif base == "array":
                kwargs["action"] = "append"
            elif base == "integer":
                kwargs["type"] = int
            elif base == "number":
                kwargs["type"] = float
            if "enum" in item:
                kwargs["choices"] = [value for value in item["enum"] if value is not None]
            parser.add_argument(option, **kwargs)
        if write:
            parser.add_argument("--dry-run", action="store_true")
        if requires_confirmation or destructive:
            parser.add_argument("--yes", action="store_true")

    def build(args: argparse.Namespace) -> dict[str, Any]:
        payload = _load(args, props, required)
        if path_key == "token" and not re.fullmatch(r"[A-Za-z0-9-]{6,100}", payload["token"]):
            raise ValueError("token must contain only letters, numbers and hyphens")
        if idempotent and any(c in payload["idempotency_key"] for c in "\r\n"):
            raise ValueError("idempotency key must not contain newlines")
        if resource == "account" and action == "list":
            if ("test_group_id" in payload) != ("test_group_assignment_state" in payload):
                raise ValueError(
                    "test_group_id and test_group_assignment_state must be supplied together"
                )
            if any("," in tag for tag in payload.get("tags", ())):
                raise ValueError("tags must not contain commas")
        if resource == "video" and action == "create":
            account, actor = (
                bool(payload.get("publishing_account_id")),
                bool(payload.get("actor_id")),
            )
            if account == actor:
                raise ValueError("Provide exactly one of publishing_account_id or actor_id")
            if account and payload.get("persona_id"):
                raise ValueError("Account mode derives persona_id from its binding")
            if actor and (not payload.get("persona_id") or payload.get("scheduled_at")):
                raise ValueError("Actor mode requires persona_id and does not accept scheduled_at")
            source = payload["composition_source"]
            if (
                source != "demo-only"
                and not payload.get("format_id")
                and not payload.get("reference_hook_id")
            ):
                raise ValueError("video create requires format_id or reference_hook_id")
            if source == "clips" and (
                not account
                or not payload.get("campaign_id")
                or not payload.get("clip_rules")
                or payload.get("demo_id")
            ):
                raise ValueError(
                    "Clip composition requires an account, campaign and clip_rules without demo_id"
                )
            if source == "hook-only" and (payload.get("demo_id") or payload.get("clip_rules")):
                raise ValueError("Hook-only composition does not accept demo_id or clip_rules")
            if source in ("demo", "demo-only") and (
                not payload.get("demo_id") or payload.get("clip_rules")
            ):
                raise ValueError("Demo composition requires demo_id without clip_rules")
            if source == "demo-only" and any(
                payload.get(key)
                for key in (
                    "format_id",
                    "reference_hook_id",
                    "ai_hook_item_id",
                    "pov_id",
                    "pov_text",
                )
            ):
                raise ValueError("Demo-only composition does not accept Hook or POV inputs")
            if payload.get("format_id") and payload.get("ai_hook_item_id"):
                raise ValueError("Format composition generates a new AI Hook")
        return payload

    async def execute(ctx: CommandContext) -> dict[str, Any]:
        arguments = dict(ctx.arguments)
        actual_path = path.format(**arguments)
        for field in path_keys:
            arguments.pop(field)
        key = arguments.pop("idempotency_key", None)
        if takes_workspace and not arguments.get("workspace_id"):
            arguments.pop("workspace_id", None)
        wire = _wire(arguments, schema)
        if resource == "account" and action == "list" and "tags" in wire:
            # The API takes workspace tags as one comma-separated value (any match).
            wire["tags"] = ",".join(wire["tags"])
        call = ctx.api_data_v2 if version == 2 else ctx.api_data
        kwargs: dict[str, Any] = {"unwrap_success": True}
        if method == "GET":
            kwargs["params"] = wire
        else:
            query_keys = (
                *query_fields,
                *(("workspace_id",) if takes_workspace and workspace == "query" else ()),
            )
            params = {field: wire.pop(field) for field in query_keys if field in wire}
            if params:
                kwargs["params"] = params
            if wire or method != "DELETE":
                kwargs["json_body"] = wire
        if key is not None:
            kwargs["idempotency_key"] = key
        raw = await call(ctx.cfg, method, actual_path, **kwargs)
        result = direct_api_envelope(name, raw, site_url=ctx.cfg.site_url)
        if write:
            result["warnings"].append(
                "Receipt only; verify persisted state before dependent writes."
            )
            result["next_steps"].append(readback)
        if name == "hireaicreator.video-create-from-upload":
            _warn_unscheduled_uploads(result)
        return result

    EXECUTORS[name] = execute
    tool_prefix = "ai_hook_" if domain is Domain.HIRE_AI_CREATOR else f"{domain.value}_"
    return CommandSpec(
        domain=domain,
        resource=resource,
        shortcut="+" + action,
        summary=summary,
        risk_level="destructive" if destructive else ("write" if write else "read"),
        execution="direct",
        adapter_tool_name=tool_prefix + resource.replace("-", "_") + "_" + action.replace("-", "_"),
        input_schema=schema,
        output_schema=_direct_output_schema("Unmodified API resource or receipt. " + readback),
        examples=[f"museoncli schema {name}"],
        legacy_shortcuts=(
            tuple("+" + old for old in LEGACY_ACTIONS.get((resource, action), ()))
            if domain is Domain.HIRE_AI_CREATOR
            else ()
        ),
        add_arguments=add_arguments,
        build_arguments=build,
        supports_dry_run=write,
        requires_confirmation=requires_confirmation or destructive,
    )


def specs() -> list[CommandSpec]:
    commands = [
        _command(
            "account",
            "get-publish-settings",
            "POST",
            "/pool-accounts/publication-settings:read",
            {"account_ids": arr(U, 1, 200)},
            required=("account_ids",),
            workspace="body",
            summary="Read publication methods, global authorization, readiness and pending schedule counts for up to 200 of the organization's accounts in one request.",
        ),
        _command(
            "account",
            "set-publish-settings",
            "POST",
            "/pool-accounts/publication-settings:batch-update",
            {
                "changes": arr(
                    obj(
                        {
                            "account_id": U,
                            "method": enum("api", "rpa", "tiktok_draft", "disabled"),
                            "expected_updated_at": DT,
                        },
                        ("account_id", "method", "expected_updated_at"),
                    ),
                    1,
                    200,
                ),
                "preview": B,
            },
            required=("changes", "preview"),
            workspace="body",
            write=True,
            summary="Batch configure account publication. First read settings, send preview=true with exact updated_at values, then apply the same changes with preview=false. The server rejects stale settings and changes during active delivery. Supports different methods per account.",
            readback="Read returned account methods; all changes are atomic. No publication is triggered by this command.",
        ),
        _command(
            "account",
            "list",
            "GET",
            "/pool-accounts/workspace-accounts",
            {
                **SEARCH_PAGE,
                "search_terms": arr(S, maximum=100),
                "search_match": enum("exact", "fuzzy"),
                "operation_stage": arr(enum("warmup", "promotable", "unavailable", "unset")),
                "device_kind": arr(enum("cloud-phone", "real-device")),
                "platform": arr(S),
                "is_active": B,
                "has_actor": B,
                "has_persona": B,
                "actor_id": U,
                "persona_id": U,
                "test_group_id": U,
                "test_group_assignment_state": enum("assignable", "assigned"),
                "tags": arr(S, maximum=50),
            },
            flags={"search_terms": "--search-term"},
            summary="Find exact account identities, organization tags, and current stage/assignment state; --tags matches any listed organization tag; complete pagination before fixing a selection.",
        ),
        _command(
            "account",
            "get-assets",
            "GET",
            "/pool-accounts/{id}/publish-assets",
            {},
            summary="Read an account's Actor, Persona and other publish asset bindings.",
        ),
        _command(
            "account",
            "set-actor",
            "PUT",
            "/pool-accounts/{id}/publish-assets/actor",
            {"actor_id": U},
            required=("actor_id",),
            workspace="body",
            write=True,
            summary="Bind an existing Actor to an account; use its exact ID to resolve duplicate names.",
            readback="Read hireaicreator account +get-assets for the same account and organization.",
        ),
        _command(
            "account",
            "set-persona",
            "PUT",
            "/pool-accounts/{id}/publish-assets/persona",
            {
                "persona_id": U,
                "managed_operation_approved": B,
                "approval_note": nullable({"type": "string", "maxLength": 500}),
            },
            required=("persona_id",),
            workspace="body",
            write=True,
            summary="Bind an existing Persona to an account. Managed-operation approval must be explicit.",
            readback="Read hireaicreator account +get-assets for the same account and organization.",
        ),
        _command(
            "account",
            "check-eligibility",
            "POST",
            "/ai-hook-test-groups/account-eligibility",
            {
                "publishing_account_ids": arr(S, 1),
                "test_group_id": nullable(U),
            },
            workspace="body",
            required=("publishing_account_ids",),
            summary="Read eligibility and blockers for an explicit account set.",
        ),
        _command(
            "actor",
            "get-access",
            "POST",
            "/actors/access",
            {"actor_ids": arr(U, 1, 100)},
            required=("actor_ids",),
            workspace="body",
            summary="Inspect Actor access across organizations, binding locks and supported resolutions in one batch. A shared Actor can be copied; there is no force-unlock operation.",
        ),
        _command(
            "actor",
            "preview-assign",
            "POST",
            "/actors/assign-preview",
            {
                "actor_ids": arr(U, 1, 100),
                "target_workspace_id": U,
                "mode": enum("copy", "move"),
            },
            required=("actor_ids", "target_workspace_id", "mode"),
            workspace="body",
            summary="Live-preview an atomic Actor copy or move across organizations. Returns blockers and an opaque preview token. Move rejects bound Actors; copy preserves the face and leaves the source intact. This reads server state, unlike local --dry-run.",
        ),
        _command(
            "actor",
            "assign",
            "POST",
            "/actors/assign",
            {
                "actor_ids": arr(U, 1, 100),
                "target_workspace_id": U,
                "mode": enum("copy", "move"),
                "preview_token": S,
            },
            required=("actor_ids", "target_workspace_id", "mode", "preview_token"),
            workspace="body",
            write=True,
            idempotent=True,
            requires_confirmation=True,
            summary="Atomically copy or move the exact previewed Actor batch. Requires matching preview token, explicit confirmation and a stable idempotency key. State drift fails the entire batch; never automatically refresh a conflicting preview or retry an unknown outcome with a new key.",
            readback="Read actor +get-access in the target organization using the returned Actor IDs. Copy creates independent identities; move retains the existing IDs. Account bindings and publication are separate operations.",
        ),
        _command(
            "actor",
            "list",
            "GET",
            "/actors",
            {**SEARCH_PAGE, "source_persona_id": U},
            summary="List Actors (independent identities), optionally by source Persona.",
        ),
        _command(
            "actor",
            "get",
            "GET",
            "/actors/{id}",
            {},
            summary="Read one Actor; its ID is not a Persona ID.",
        ),
        _command(
            "actor",
            "resolve",
            "POST",
            "/actors/batch-resolve",
            {"actor_ids": arr(U, 1, 200)},
            required=("actor_ids",),
            workspace="body",
            summary="Read up to 200 Actors with their reference and profile image URLs in one call. Take actor_id from account +list instead of reading accounts one by one.",
        ),
        _command(
            "actor",
            "create-from-persona",
            "POST",
            "/actors/from-persona",
            {
                "persona_id": U,
                "name": nullable({"type": "string", "minLength": 1, "maxLength": 200}),
                "bio": nullable({"type": "string", "minLength": 1, "maxLength": 2000}),
                "presentation_gender": ACTOR_GENDER,
                "apparent_age_group": ACTOR_AGE,
                "image_media_ids": arr(U, 1, 1),
            },
            required=(
                "persona_id",
                "presentation_gender",
                "apparent_age_group",
                "image_media_ids",
            ),
            workspace="body",
            write=True,
            summary="Create one Actor from an existing Persona and one organization image.",
            readback="Read the returned Actor ID with actor +get. On an unknown outcome, reconcile before retrying because this endpoint has no idempotency key.",
        ),
        _command(
            "actor",
            "create-batch",
            "POST",
            "/actors/generation-batches",
            {"items": arr(ACTOR_GENERATION_ITEM, 1, 100)},
            required=("items",),
            workspace="body",
            write=True,
            idempotent=True,
            summary="Start Persona-based Actor generation. Generated images remain candidates until selected.",
            readback="Use actor +get-batch and actor +list-batch-items until candidates settle; select approved item IDs with actor +select-batch-items.",
        ),
        _command(
            "actor",
            "get-batch",
            "GET",
            "/actors/generation-batches/{batch_id}",
            {},
            workspace="resource",
            path_key="batch_id",
            summary="Read the status and counts of one Actor generation batch.",
        ),
        _command(
            "actor",
            "list-batch-items",
            "GET",
            "/actors/generation-batches/{batch_id}/items",
            {**PAGE, "status": enum("queued", "processing", "succeeded", "failed")},
            workspace="resource",
            path_key="batch_id",
            summary="Page through generated Actor candidates and their image/status details.",
        ),
        _command(
            "actor",
            "select-batch-items",
            "POST",
            "/actors/generation-batches/{batch_id}/select",
            {"item_ids": arr(U, 1, 100)},
            required=("item_ids",),
            workspace="resource",
            path_key="batch_id",
            write=True,
            summary="Turn explicitly chosen successful candidates into Actors.",
            readback="Read every returned Actor ID with actor +get. Reconcile an unknown outcome before retrying selection.",
        ),
        _command(
            "persona",
            "list",
            "GET",
            "/personas",
            {**SEARCH_PAGE, "tag": S},
            version=1,
            summary="List Personas and their actual identities.",
        ),
        _command(
            "persona",
            "get",
            "GET",
            "/personas/{id}",
            {},
            version=1,
            workspace="resource",
            summary="Read a Persona through resource access control; no organization override.",
        ),
        _command(
            "product",
            "list",
            "GET",
            "/products",
            {**SEARCH_PAGE, "tag": S},
            version=1,
            summary="List the organization's products with description, selling points, target audiences and every image asset (logo, product image, website and app screenshots); complete pagination.",
        ),
        _command(
            "format",
            "list",
            "GET",
            "/ai-hook-formats",
            {
                **SEARCH_PAGE,
                "status": enum("pending", "ingesting", "extracting", "ready", "failed"),
                "tag": S,
            },
            summary="List HireAICreator Formats, distinct from slideshow Formats.",
        ),
        _command(
            "format",
            "get",
            "GET",
            "/ai-hook-formats/{id}",
            {},
            summary="Read Format processing state and source resources.",
        ),
        _command(
            "format",
            "import-urls",
            "POST",
            "/ai-hook-formats/from-urls",
            {
                "urls": arr(S, 1, 50),
                "tags": arr(S, maximum=20),
                "extract_bgm": B,
            },
            required=("urls",),
            workspace="body",
            write=True,
            summary="Import Format source URLs asynchronously; acceptance is not ready content.",
            readback="Read each returned items[].id with hireaicreator format +get; require ready or report failed/pending.",
        ),
        _command(
            "hook",
            "list",
            "GET",
            "/ai-hooks",
            {
                **SEARCH_PAGE,
                "status": enum("pending", "preprocessing", "analyzing", "ready", "failed"),
                "source": enum("official", "custom"),
                "tag": S,
            },
            version=1,
            summary="List reference Hooks; distinguish Hook IDs from generated item IDs.",
        ),
        _command(
            "recipe",
            "list",
            "GET",
            "/ai-hook-recipes",
            {**SEARCH_PAGE, "category_tag_id": U},
            summary="List reusable Clip recipes.",
        ),
        _command(
            "recipe",
            "get",
            "GET",
            "/ai-hook-recipes/{id}",
            {},
            summary="Read one Recipe and its steps.",
        ),
        _command(
            "pov",
            "list",
            "GET",
            "/ai-hook-povs",
            {**SEARCH_PAGE, "tag": S},
            summary="List reusable POV text.",
        ),
        _command(
            "bgm",
            "list",
            "GET",
            "/bgm-assets",
            {**SEARCH_PAGE, "tag": S, "mood": S, "publishable_only": B},
            summary="List BGM media and publishability facts.",
        ),
        _command(
            "item",
            "list",
            "GET",
            "/ai-hook-items",
            {
                **PAGE,
                "status": enum(*ITEM_STATUSES),
                "hook_id": U,
                "actor_id": U,
                "persona_id": U,
            },
            version=1,
            summary="List generated Hook items with result media URLs and status; filter by reference Hook ID and paginate the matching results.",
        ),
        _command(
            "item",
            "get",
            "GET",
            "/ai-hook-items/{id}",
            {},
            version=1,
            workspace="resource",
            summary="Read one generated Hook item; resolve result_video_media_id with media +get --id.",
        ),
        _command(
            "batch",
            "list",
            "GET",
            "/ai-hook-batches",
            {**PAGE, "status": enum(*BATCH_STATUSES)},
            version=1,
            summary="List generation batches by status and counters; batches have IDs, not names.",
        ),
        _command(
            "batch",
            "get",
            "GET",
            "/ai-hook-batches/{id}",
            {},
            version=1,
            workspace="resource",
            summary="Read one generation batch status and counters by ID.",
        ),
        _command(
            "batch",
            "list-items",
            "GET",
            "/ai-hook-batches/{id}/items",
            {
                **PAGE,
                "status": enum(*ITEM_STATUSES),
                "hook_id": U,
                "actor_id": U,
                "persona_id": U,
            },
            version=1,
            workspace="resource",
            summary="List one batch's generated items; resolve each result_video_media_id with media +get --id.",
        ),
        _command(
            "clip",
            "list",
            "GET",
            "/content-clips",
            {
                **SEARCH_PAGE,
                "folder_id": U,
                "publishing_account_id": U,
                "reusable": B,
                "clip_status": enum(
                    "all", "available", "reserved", "used", "needs-account", "unused"
                ),
            },
            summary="Read Clip inventory and assignment state.",
        ),
        _command(
            "clip",
            "get",
            "GET",
            "/content-clips/{id}",
            {},
            workspace="resource",
            summary="Read one Clip including version, media and publishing account.",
        ),
        _command(
            "clip",
            "bulk-create",
            "POST",
            "/content-clips/batch",
            {"items": arr(CLIP_ITEM, 1, 50)},
            required=("items",),
            workspace="body",
            write=True,
            summary="Register Clips with client_key/mapping_version identity; initial needs_account is not usable assigned stock.",
            readback="Read each Clip ID with hireaicreator clip +get, then assign-account and read again before claiming available inventory.",
        ),
        _command(
            "clip",
            "assign-account",
            "POST",
            "/content-clips/batch-assign-account",
            {"publishing_account_id": nullable(U), "items": arr(ASSIGN_ITEM, 1, 100)},
            required=("items",),
            workspace="resource",
            write=True,
            summary="Assign Clips with explicit expected versions and account IDs.",
            readback="hireaicreator clip +get each ID; verify publishing_account_id and the returned version; preserve conflicts.",
        ),
        _command(
            "video",
            "create",
            "POST",
            "/ai-hook-videos",
            {
                "actor_id": nullable(U),
                "persona_id": nullable(U),
                "campaign_id": nullable(U),
                "format_id": nullable(U),
                "reference_hook_id": nullable(U),
                "ai_hook_item_id": nullable(U),
                "composition_source": enum("demo", "clips", "hook-only", "demo-only"),
                "include_bgm": B,
                "composition_bgm_id": nullable(U),
                "hook_resolution": enum("original", "480p"),
                "demo_id": nullable(U),
                "clip_rules": nullable(arr(CLIP_RULE, 1, 50)),
                "publishing_account_id": nullable({**S, "maxLength": 200}),
                "scheduled_at": nullable(DT),
                "schedule_timezone": TZ,
                "pov_id": nullable(U),
                "pov_text": nullable(S),
                "caption": nullable({**S, "maxLength": 2200}),
            },
            required=("composition_source",),
            workspace="body",
            write=True,
            idempotent=True,
            summary="Create an Actor/Persona video or an account-bound video with optional scheduling. Creation does not start generation.",
            readback="Read returned ID with video +get; verify identity, composition and schedule, then generate with its current version and stable idempotency key. Export and verify before sharing.",
        ),
        _command(
            "video",
            "list",
            "GET",
            "/ai-hook-videos",
            {
                **PAGE,
                "plan_id": U,
                "status": enum(
                    "pending",
                    "planned",
                    "generating",
                    "pending-review",
                    "approved",
                    "scheduled",
                    "publishing",
                    "published",
                    "cancelled",
                    "missed",
                ),
                "include_preview": B,
                "publishing_account_id": S,
                "publishing_account_ids": arr(S),
                "device_kind": enum("cloud-phone", "real-device"),
                "persona_id": U,
                "reference_hook_id": U,
                "test_group_id": U,
                "scheduled_from": DT,
                "scheduled_to": DT,
            },
            summary="List videos and their version/state; paginate explicitly.",
        ),
        _command(
            "video",
            "get",
            "GET",
            "/ai-hook-videos/{id}",
            {"include_preview": B, "include_resource_snapshot": B},
            workspace="resource",
            summary="Read persisted video configuration, version, component/render/publish facts.",
        ),
        _command(
            "video",
            "get-readiness",
            "GET",
            "/ai-hook-videos/{id}/readiness",
            {},
            workspace="resource",
            summary="Read blockers and stage eligibility; readiness does not prove generation completion.",
        ),
        _command(
            "video",
            "update",
            "PATCH",
            "/ai-hook-videos/{id}",
            {
                "expected_version": POSITIVE_INT,
                "composition_bgm_id": nullable(U),
                "reference_hook_id": nullable(U),
                "ai_hook_item_id": nullable(U),
                "hook_resolution": nullable(enum("original", "480p")),
                "demo_id": nullable(U),
                "publishing_account_id": nullable(S),
                "scheduled_at": nullable(DT),
                "schedule_timezone": nullable(TZ),
                "pov_text": nullable(S),
                "caption": nullable({**S, "maxLength": 2200}),
                "composition_kind": nullable(enum("legacy-demo", "hook-only")),
                "hook_timing": nullable(
                    obj(
                        {
                            "mode": enum("speed", "trim"),
                            "target_duration_ms": {
                                "type": "integer",
                                "minimum": 100,
                                "maximum": 3600000,
                                "multipleOf": 10,
                            },
                        },
                        ("mode", "target_duration_ms"),
                    )
                ),
                "demo_clip_overlays": nullable(
                    arr(
                        obj(
                            {
                                "clip_id": U,
                                "source_video_media_id": U,
                                "position": {"type": "integer", "minimum": 0},
                                "description": {**S, "maxLength": 240},
                                "overlay_text": {"type": "string", "maxLength": 120},
                                "duration_ms": nullable(POSITIVE_INT),
                                "text_overlay_enabled": B,
                                "text_overlay_input_mode": enum("direction", "draft-copy"),
                            },
                            (
                                "clip_id",
                                "source_video_media_id",
                                "position",
                                "description",
                                "overlay_text",
                            ),
                        ),
                        maximum=50,
                    )
                ),
            },
            required=("expected_version",),
            workspace="resource",
            write=True,
            summary="Patch only supplied video fields using the observed expected_version; do not auto-retry conflicts.",
            readback="hireaicreator video +get the same ID; compare desired fields/version. Export and verify video_version/render_revision for a new finished output.",
        ),
        _command(
            "video",
            "generate",
            "POST",
            "/ai-hook-videos/{id}/generate",
            {"expected_version": POSITIVE_INT, "generation_directions": DIRECTIONS},
            required=("expected_version",),
            workspace="resource",
            write=True,
            idempotent=True,
            summary="Request video generation with a stable idempotency key; response is acceptance only.",
            readback="hireaicreator video +get the ID; inspect component errors and statuses. Use delivery export for finished output facts.",
        ),
        _command(
            "video",
            "bulk-schedule",
            "POST",
            "/ai-hook-videos/bulk-schedule",
            {"items": arr(BULK_SLOT, 1)},
            required=("items",),
            workspace="resource",
            write=True,
            summary="Schedule explicit video/version/account/time tuples; retain succeeded/conflicted/failures.",
            readback="hireaicreator video +get each succeeded ID and compare account/scheduled_at; never treat top-level success as whole-batch completion.",
        ),
        _command(
            "video",
            "create-from-upload",
            "POST",
            "/ai-hook-videos/from-upload",
            {
                "campaign_id": U,
                "items": arr(UPLOADED_VIDEO_ITEM, 1, 50),
                "required_hashtags": arr(S, maximum=5),
                "required_mentions": arr(S, maximum=5),
            },
            required=("campaign_id", "items"),
            workspace="body",
            write=True,
            idempotent=True,
            summary="Register finished videos uploaded with media +upload as publishing tasks in a campaign, one per account: TikTok, Instagram or YouTube; up to 100 accounts per video. Requires campaign_id. They need no POV, overlay or render. Only items with a future scheduled_at are scheduled to publish; items without one stay approved and unpublished until video +bulk-schedule. Keep the idempotency key on retries.",
            readback="Read each returned video ID with hireaicreator video +get; change caption or time with video +update or video +bulk-schedule.",
        ),
        _command(
            "plan",
            "preview",
            "POST",
            "/ai-hook-video-plans/preview",
            PLAN,
            required=PLAN_REQUIRED,
            workspace="body",
            summary="Read server allocation and blockers for a proposed plan; does not create the plan.",
        ),
        _command(
            "plan",
            "get-capacity",
            "POST",
            "/ai-hook-video-plans/capacity",
            {
                "publishing_account_ids": arr(S, 1),
                "date_from": D,
                "date_to": D,
                "timezone": TZ,
                "exclude_video_id": nullable(U),
            },
            required=("publishing_account_ids", "date_from", "date_to", "timezone"),
            workspace="body",
            summary="Read account capacity for a bounded date range.",
        ),
        _command(
            "plan",
            "create",
            "POST",
            "/ai-hook-video-plans",
            {
                **PLAN,
                "confirm_demo_reuse": B,
                "start_generation": B,
                "generation_directions": DIRECTIONS,
                "generation_options": GENERATION_OPTIONS,
            },
            required=PLAN_REQUIRED,
            workspace="body",
            write=True,
            idempotent=True,
            summary="Create a plan with a stable idempotency key. Server defaults start_generation to false; creation is not a finished video.",
            readback="hireaicreator plan +get returned ID, then hireaicreator video +list --plan-id; verify generation separately.",
        ),
        _command(
            "plan",
            "get",
            "GET",
            "/ai-hook-video-plans/{id}",
            {},
            workspace="resource",
            summary="Read a persistent video plan and its state.",
        ),
        _command(
            "warmup",
            "list",
            "GET",
            "/pool-account-warmup/strategies",
            {**SEARCH_PAGE, "status": enum("draft", "active", "paused")},
            summary="Read warmup strategies; does not change account stage.",
        ),
        _command(
            "warmup",
            "list-journeys",
            "GET",
            "/pool-account-warmup/journeys",
            {
                **PAGE,
                "strategy_id": U,
                "status": enum("warming", "onboarded", "terminated"),
                "current_only": B,
            },
            summary="Read warmup journey state and current participation.",
        ),
        _command(
            "dashboard",
            "get",
            "GET",
            "/ai-hook-dashboard",
            {
                "campaign_id": U,
                "date_from": D,
                "date_to": D,
                "timezone": TZ,
                "account_id": S,
                "test_group_id": U,
                "warmup_strategy_id": U,
                "section": enum(
                    "all",
                    "identity",
                    "analytics",
                    "analytics-overview",
                    "analytics-trends",
                    "analytics-tiers",
                    "analytics-rankings",
                    "accounts",
                    "posts",
                    "hooks",
                ),
                "account_page": POSITIVE_INT,
                "account_page_size": POSITIVE_INT,
                "post_page": POSITIVE_INT,
                "post_page_size": POSITIVE_INT,
                "hook_page": POSITIVE_INT,
                "hook_page_size": POSITIVE_INT,
            },
            required=("campaign_id", "date_from", "date_to"),
            summary="Read campaign performance with explicit dates; preserve freshness and missing-data distinctions.",
        ),
        _command(
            "delivery",
            "preview",
            "POST",
            "/ai-hook-public-video-collections/preview",
            {
                "collection_kind": enum("video-filter"),
                "video_filter": obj(
                    {
                        key: (DT if key in {"scheduled_from", "scheduled_to"} else value)
                        for key, value in FILTER["properties"].items()
                        if key != "video_ids"
                    },
                    ("scheduled_from", "scheduled_to"),
                ),
            },
            required=("collection_kind", "video_filter"),
            workspace="body",
            summary="Read share selection counts only; counts are not an exact video-ID manifest.",
        ),
        _command(
            "delivery",
            "share",
            "POST",
            "/ai-hook-public-video-collections/share",
            SHARE,
            required=("collection_kind",),
            workspace="body",
            write=True,
            summary="Create or rotate public collection access, possibly prewarming exports. No generic idempotency: do not blindly retry unknown outcomes.",
            readback="hireaicreator delivery +get --token returned public_token; enumerate total/items and compare explicit video IDs for snapshots. Dynamic filters may change.",
        ),
        _command(
            "delivery",
            "get",
            "GET",
            "/public/ai-hook-test-groups/{token}",
            PAGE,
            workspace="resource",
            path_key="token",
            summary="Read a public collection by its opaque token. Paginate with total/items; no has_more is promised.",
        ),
        _command(
            "delivery",
            "export",
            "POST",
            "/ai-hook-videos/{id}/exports",
            {"expected_version": POSITIVE_INT, "hook_resolution": enum("original", "480p")},
            required=("expected_version",),
            workspace="resource",
            write=True,
            idempotent=True,
            summary="Request an export bound to video version; preserve the idempotency key on retry.",
            readback="hireaicreator delivery +get-export returned export ID; require completed, matching video_id/video_version/render_revision and usable download_url.",
        ),
        _command(
            "delivery",
            "get-export",
            "GET",
            "/ai-hook-video-exports/{id}",
            {},
            workspace="resource",
            summary="Read actual export status, version/revision, error and download URL.",
        ),
    ]

    from .hireaicreator_test_groups import specs as test_group_specs
    from .hireaicreator_warmup import specs as warmup_specs

    from .hireaicreator_video_ops import specs as video_specs

    from .hireaicreator_formats import specs as format_specs

    from .hireaicreator_local_publish import specs as local_publish_specs

    # HireAICreator is Museon staff's (D-018): the server answers staff, and a
    # Museon-hosted agent acting for its customer on an agent capability.
    return [
        replace(spec, required_roles=("staff",), resource_policy=STAFF_OR_HOSTED_AGENT_POLICY)
        for spec in (
            commands
            + local_publish_specs()
            + test_group_specs()
            + warmup_specs()
            + video_specs()
            + format_specs()
        )
    ]
