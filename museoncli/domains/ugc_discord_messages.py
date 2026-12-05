"""UGC Discord private-channel messaging and Concierge inbox commands.

Covers two workflows without needing a separate custom Discord bot token:

* ``ugc discord-message +list / +search / +send``: read and search collected
  messages from creators' bound Discord private channels
  (``/api/v2/monitor-collections/{campaign_id}/discord/messages``) and post a
  plain-text 1:1 message through MuseOn Bot into one enrollment's private
  channel (``POST /api/v2/ugc/enrollments/{enrollment_id}/discord/messages``).
* ``ugc concierge +inbox / +counts / +reply / +dismiss``: inspect unanswered
  creator inquiries collected by the Discord Concierge and send a plain reply
  (or dismiss) through MuseOn Bot.
"""

from __future__ import annotations

import argparse
import re
from typing import Any

from museoncli.domains._model import CommandSpec, Domain
from museoncli.domains._shared import _direct_output_schema, dekebab, kebab_choices
from museoncli.domains._ugc_writes import (
    CAMPAIGN_ID,
    DRY_RUN,
    OUTBOUND,
    OUTBOUND_NOTE,
    _ask_next_step,
    _dicts,
    _get,
    _schema,
    _uuid,
    _uuid_property,
    _with_notes,
    add_dry_run,
    add_yes,
    call,
    idempotency_key,
    new_key,
    pick,
    same_key_next_step,
    text,
)
from museoncli.execution import CommandContext, compact_params, direct_enveloped

_SNOWFLAKE_RE = re.compile(r"^[0-9]{17,22}$")
_DISCORD_MAX_CHARS = 2000
_MESSAGE_LIMIT_MAX = 100
INQUIRY_STATUSES = ["drafted", "escalated", "replied", "auto_answered", "dismissed"]
OPEN_INQUIRY_STATUSES = ["drafted", "escalated"]

_ENROLLMENT_ID = _uuid_property("Enrollment ID (from ugc enrollment +list).")
_INQUIRY_ID = _uuid_property("Concierge inquiry ID (from ugc concierge +inbox).")
_SNOWFLAKE_SCHEMA: dict[str, Any] = {
    "type": "string",
    "pattern": r"^[0-9]{17,22}$",
}
_ISO_DATETIME_SCHEMA: dict[str, Any] = {
    "type": "string",
    "format": "date-time",
}
_STAFF_ONLY = " MuseOn staff only (is_staff)."
_STAFF_ROLES = ("staff",)


def _snowflake(value: Any, *, flag: str) -> str:
    cleaned = str(value).strip()
    if not _SNOWFLAKE_RE.match(cleaned):
        raise ValueError(
            f"{flag} must be a Discord snowflake ID (17-22 digits), got {value!r}."
        )
    return cleaned


def _optional_snowflake(value: Any, *, flag: str) -> str | None:
    if value is None:
        return None
    return _snowflake(value, flag=flag)


def _page_size(value: Any, *, flag: str = "--page-size", default: int = 50) -> int:
    if value is None:
        return default
    parsed = int(value)
    if parsed < 1 or parsed > _MESSAGE_LIMIT_MAX:
        raise ValueError(f"{flag} must be between 1 and {_MESSAGE_LIMIT_MAX}, got {parsed}.")
    return parsed


def _page(value: Any, *, flag: str = "--page") -> int:
    parsed = int(value)
    if parsed < 1:
        raise ValueError(f"{flag} must be >= 1, got {parsed}.")
    return parsed


def _optional_uuid(value: Any, *, flag: str) -> str | None:
    if value is None:
        return None
    return _uuid(value, flag=flag)


# -- discord-message reads & send ----------------------------------------------


async def _execute_discord_list(ctx: CommandContext) -> Any:
    args = ctx.arguments
    params = compact_params(
        {
            "channel_id": args.get("channel_id"),
            "enrollment_id": args.get("enrollment_id"),
            "author_id": args.get("author_id"),
            "since": args.get("since"),
            "until": args.get("until"),
            "include_deleted": True if args.get("include_deleted") else None,
            "cursor": args.get("cursor"),
            "limit": args.get("page_size"),
        }
    )
    return await ctx.api_data_v2(
        ctx.cfg,
        "GET",
        f"/monitor-collections/{args['campaign_id']}/discord/messages",
        params=params,
    )


async def _execute_discord_search(ctx: CommandContext) -> Any:
    args = ctx.arguments
    page_size = args.get("page_size")
    page = args.get("page")
    offset = (page - 1) * (page_size or 20) if page is not None else None
    params = compact_params(
        {
            "search": args["search"],
            "channel_id": args.get("channel_id"),
            "enrollment_id": args.get("enrollment_id"),
            "since": args.get("since"),
            "until": args.get("until"),
            "include_deleted": True if args.get("include_deleted") else None,
            "offset": offset,
            "limit": page_size,
        }
    )
    return await ctx.api_data_v2(
        ctx.cfg,
        "GET",
        f"/monitor-collections/{args['campaign_id']}/discord/messages/search",
        params=params,
    )


async def _execute_discord_send(ctx: CommandContext) -> Any:
    args = ctx.arguments
    key = args.get("idempotency_key") or new_key("discord-msg")
    enrollment_id = args["enrollment_id"]
    discord = await _get(ctx, f"/enrollments/{enrollment_id}/discord")
    discord_info = (
        pick(discord, "enabled", "identity_linked", "discord_user_id", "discord_channel_id", "membership")
        if isinstance(discord, dict)
        else {}
    )
    data: dict[str, Any] = {
        "dry_run": args["dry_run"],
        "enrollment_id": enrollment_id,
        "discord": discord_info,
        "body": args["body"],
        "mention_creator": bool(args.get("mention_creator", False)),
        "idempotency_key": key,
        **compact_params({"reply_to_message_id": args.get("reply_to_message_id")}),
    }
    warnings: list[str] = []
    if not discord_info.get("discord_channel_id"):
        warnings.append(
            "This enrollment has no bound private Discord channel; sending will be refused "
            "(channel_binding_not_found)."
        )
    else:
        warnings.append(
            "MuseOn Bot will post this plain-text message directly into the creator's "
            f"private Discord channel ({discord_info['discord_channel_id']})."
        )
    if args["dry_run"]:
        return data, warnings, [_ask_next_step("the Discord message and target channel")]
    payload = {
        "body": args["body"],
        "mention_creator": bool(args.get("mention_creator", False)),
        "idempotency_key": key,
        **compact_params({"reply_to_message_id": args.get("reply_to_message_id")}),
    }
    data["message"] = await call(
        ctx, "POST", f"/enrollments/{enrollment_id}/discord/messages", payload
    )
    return data, [], [same_key_next_step(key)]


# -- concierge inbox, counts, reply & dismiss ----------------------------------


async def _execute_concierge_inbox(ctx: CommandContext) -> Any:
    args = ctx.arguments
    params: dict[str, Any] = compact_params(
        {
            "before": args.get("before"),
            "limit": args.get("page_size"),
            "awaiting_only": True if args.get("awaiting_only") else None,
        }
    )
    statuses = args.get("status")
    if statuses:
        params["status"] = list(statuses)
    return await _get(ctx, f"/campaigns/{args['campaign_id']}/concierge/inquiries", params=params)


async def _execute_concierge_counts(ctx: CommandContext) -> Any:
    args = ctx.arguments
    return await _get(ctx, f"/campaigns/{args['campaign_id']}/concierge/inquiries/counts")


async def _find_inquiry(ctx: CommandContext, campaign_id: str, inquiry_id: str) -> dict[str, Any]:
    for statuses in (OPEN_INQUIRY_STATUSES, INQUIRY_STATUSES):
        rows = _dicts(
            await _get(
                ctx,
                f"/campaigns/{campaign_id}/concierge/inquiries",
                params={"status": statuses, "limit": 100},
            )
        )
        found = next((row for row in rows if row.get("id") == inquiry_id), None)
        if found is not None:
            return found
    raise RuntimeError(
        f"not_found: concierge_inquiry_not_found: no inquiry {inquiry_id} in campaign {campaign_id}"
    )


async def _execute_concierge_reply(ctx: CommandContext) -> Any:
    args = ctx.arguments
    campaign_id = args["campaign_id"]
    inquiry_id = args["id"]
    inquiry = await _find_inquiry(ctx, campaign_id, inquiry_id)
    expected_updated_at = args.get("expected_updated_at") or inquiry.get("updated_at")
    if not expected_updated_at:
        raise RuntimeError("concierge_inquiry_not_found: inquiry has no updated_at token")
    data: dict[str, Any] = {
        "dry_run": args["dry_run"],
        "inquiry": pick(
            inquiry,
            "id",
            "enrollment_id",
            "creator_name",
            "channel_id",
            "message_id",
            "message_text",
            "status",
            "private",
            "updated_at",
        ),
        "body": args["body"],
        "expected_updated_at": expected_updated_at,
    }
    warnings: list[str] = []
    if inquiry.get("private"):
        warnings.append("This inquiry is marked private (money topic); MuseOn Bot will reply by DM.")
    else:
        warnings.append(
            "MuseOn Bot will post this reply in Discord quoting the creator's original message."
        )
    if inquiry.get("status") not in OPEN_INQUIRY_STATUSES:
        warnings.append(
            f"Inquiry status is currently {inquiry.get('status')!r}; confirm before replying again."
        )
    if args["dry_run"]:
        return data, warnings, [_ask_next_step("the Discord Concierge reply and target inquiry")]
    data["result"] = await call(
        ctx,
        "POST",
        f"/campaigns/{campaign_id}/concierge/inquiries/{inquiry_id}/reply",
        {"body": args["body"], "expected_updated_at": expected_updated_at},
    )
    return data, [], []


async def _execute_concierge_dismiss(ctx: CommandContext) -> Any:
    args = ctx.arguments
    campaign_id = args["campaign_id"]
    inquiry_id = args["id"]
    inquiry = await _find_inquiry(ctx, campaign_id, inquiry_id)
    expected_updated_at = args.get("expected_updated_at") or inquiry.get("updated_at")
    if not expected_updated_at:
        raise RuntimeError("concierge_inquiry_not_found: inquiry has no updated_at token")
    data: dict[str, Any] = {
        "dry_run": args["dry_run"],
        "inquiry": pick(
            inquiry,
            "id",
            "enrollment_id",
            "creator_name",
            "channel_id",
            "message_text",
            "status",
            "updated_at",
        ),
        "expected_updated_at": expected_updated_at,
    }
    warnings = ["Dismissing closes the inquiry without posting a Discord reply."]
    if args["dry_run"]:
        return data, warnings, [_ask_next_step("which Concierge inquiry would be dismissed")]
    data["result"] = await call(
        ctx,
        "POST",
        f"/campaigns/{campaign_id}/concierge/inquiries/{inquiry_id}/dismiss",
        {"expected_updated_at": expected_updated_at},
    )
    return data, [], []


# -- argparse wiring -----------------------------------------------------------


def _add_discord_list(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--campaign-id", required=True)
    parser.add_argument("--enrollment-id")
    parser.add_argument("--channel-id")
    parser.add_argument("--author-id")
    parser.add_argument("--since")
    parser.add_argument("--until")
    parser.add_argument("--include-deleted", action="store_true")
    parser.add_argument("--cursor")
    parser.add_argument("--page-size", type=int)


def _discord_list_args(args: argparse.Namespace) -> dict[str, Any]:
    return compact_params(
        {
            "campaign_id": _uuid(args.campaign_id, flag="--campaign-id"),
            "enrollment_id": _optional_uuid(args.enrollment_id, flag="--enrollment-id"),
            "channel_id": _optional_snowflake(args.channel_id, flag="--channel-id"),
            "author_id": _optional_snowflake(args.author_id, flag="--author-id"),
            "since": args.since,
            "until": args.until,
            "include_deleted": True if args.include_deleted else None,
            "cursor": args.cursor,
            "page_size": _page_size(args.page_size, default=50)
            if args.page_size is not None
            else None,
        }
    )


def _add_discord_search(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--campaign-id", required=True)
    parser.add_argument("--search", required=True)
    parser.add_argument("--enrollment-id")
    parser.add_argument("--channel-id")
    parser.add_argument("--since")
    parser.add_argument("--until")
    parser.add_argument("--include-deleted", action="store_true")
    parser.add_argument("--page", type=int)
    parser.add_argument("--page-size", type=int)


def _discord_search_args(args: argparse.Namespace) -> dict[str, Any]:
    query = text(args.search, flag="--search", limit=300, required=True)
    if len(query) < 2:
        raise ValueError("--search must be at least 2 characters.")
    return compact_params(
        {
            "campaign_id": _uuid(args.campaign_id, flag="--campaign-id"),
            "search": query,
            "enrollment_id": _optional_uuid(args.enrollment_id, flag="--enrollment-id"),
            "channel_id": _optional_snowflake(args.channel_id, flag="--channel-id"),
            "since": args.since,
            "until": args.until,
            "include_deleted": True if args.include_deleted else None,
            "page": _page(args.page) if args.page is not None else None,
            "page_size": _page_size(args.page_size, default=20)
            if args.page_size is not None
            else None,
        }
    )


def _add_discord_send(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--enrollment-id", required=True)
    parser.add_argument("--body", required=True)
    parser.add_argument("--reply-to-message-id")
    parser.add_argument("--mention-creator", action="store_true")
    parser.add_argument("--idempotency-key")
    add_dry_run(parser)
    add_yes(parser)


def _discord_send_args(args: argparse.Namespace) -> dict[str, Any]:
    return {
        "enrollment_id": _uuid(args.enrollment_id, flag="--enrollment-id"),
        "body": text(args.body, flag="--body", limit=_DISCORD_MAX_CHARS, required=True),
        "mention_creator": bool(args.mention_creator),
        "dry_run": bool(args.dry_run),
        **compact_params(
            {
                "reply_to_message_id": _optional_snowflake(
                    args.reply_to_message_id, flag="--reply-to-message-id"
                ),
                "idempotency_key": idempotency_key(args.idempotency_key),
            }
        ),
    }


def _add_concierge_inbox(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--campaign-id", required=True)
    parser.add_argument(
        "--status",
        action="append",
        choices=kebab_choices(INQUIRY_STATUSES),
    )
    parser.add_argument("--awaiting-only", action="store_true")
    parser.add_argument("--before")
    parser.add_argument("--page-size", type=int)


def _concierge_inbox_args(args: argparse.Namespace) -> dict[str, Any]:
    statuses = [dekebab(item) for item in args.status] if args.status else None
    return compact_params(
        {
            "campaign_id": _uuid(args.campaign_id, flag="--campaign-id"),
            "status": statuses,
            "awaiting_only": True if args.awaiting_only else None,
            "before": args.before,
            "page_size": _page_size(args.page_size, default=50)
            if args.page_size is not None
            else None,
        }
    )


def _add_concierge_counts(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--campaign-id", required=True)


def _concierge_counts_args(args: argparse.Namespace) -> dict[str, Any]:
    return {"campaign_id": _uuid(args.campaign_id, flag="--campaign-id")}


def _add_concierge_reply(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--campaign-id", required=True)
    parser.add_argument("--id", required=True)
    parser.add_argument("--body", required=True)
    parser.add_argument("--expected-updated-at")
    add_dry_run(parser)
    add_yes(parser)


def _concierge_reply_args(args: argparse.Namespace) -> dict[str, Any]:
    return {
        "campaign_id": _uuid(args.campaign_id, flag="--campaign-id"),
        "id": _uuid(args.id, flag="--id"),
        "body": text(args.body, flag="--body", limit=_DISCORD_MAX_CHARS, required=True),
        "dry_run": bool(args.dry_run),
        **compact_params({"expected_updated_at": args.expected_updated_at}),
    }


def _add_concierge_dismiss(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--campaign-id", required=True)
    parser.add_argument("--id", required=True)
    parser.add_argument("--expected-updated-at")
    add_dry_run(parser)
    add_yes(parser)


def _concierge_dismiss_args(args: argparse.Namespace) -> dict[str, Any]:
    return {
        "campaign_id": _uuid(args.campaign_id, flag="--campaign-id"),
        "id": _uuid(args.id, flag="--id"),
        "dry_run": bool(args.dry_run),
        **compact_params({"expected_updated_at": args.expected_updated_at}),
    }


# -- specs ---------------------------------------------------------------------


def specs() -> list[CommandSpec]:
    domain = Domain.UGC
    campaign = "11111111-1111-4111-8111-111111111111"
    enrollment = "44444444-4444-4444-8444-444444444444"
    inquiry = "77777777-7777-4777-8777-777777777777"
    return [
        CommandSpec(
            domain=domain,
            resource="discord-message",
            shortcut="+list",
            summary=(
                "Read collected Discord messages from creators' bound private channels in a UGC "
                "Campaign, newest first. Filter by --enrollment-id or --channel-id for one creator."
                + _STAFF_ONLY
            ),
            adapter_tool_name="ugc_discord_message_list",
            risk_level="read",
            execution="direct",
            required_roles=_STAFF_ROLES,
            input_schema=_schema(
                {
                    "campaign_id": CAMPAIGN_ID,
                    "enrollment_id": _ENROLLMENT_ID,
                    "channel_id": {
                        **_SNOWFLAKE_SCHEMA,
                        "description": "Discord channel snowflake ID.",
                    },
                    "author_id": {
                        **_SNOWFLAKE_SCHEMA,
                        "description": "Filter by Discord author snowflake ID.",
                    },
                    "since": {**_ISO_DATETIME_SCHEMA, "description": "Messages on or after this ISO-8601 time."},
                    "until": {**_ISO_DATETIME_SCHEMA, "description": "Messages on or before this ISO-8601 time."},
                    "include_deleted": {
                        "type": "boolean",
                        "description": "Include messages observed as deleted in Discord.",
                    },
                    "cursor": {
                        "type": "string",
                        "minLength": 1,
                        "maxLength": 2000,
                        "description": "next_cursor from the previous page.",
                    },
                    "page_size": {
                        "type": "integer",
                        "minimum": 1,
                        "maximum": _MESSAGE_LIMIT_MAX,
                        "description": f"Messages per page (1-{_MESSAGE_LIMIT_MAX}, default 50).",
                    },
                },
                ["campaign_id"],
            ),
            output_schema=_direct_output_schema("A page of Discord messages (items) and next_cursor."),
            examples=[
                f"museoncli ugc discord-message +list --campaign-id {campaign} --enrollment-id {enrollment} --page-size 20"
            ],
            add_arguments=_add_discord_list,
            build_arguments=_discord_list_args,
        ),
        CommandSpec(
            domain=domain,
            resource="discord-message",
            shortcut="+search",
            summary=(
                "Search collected Discord private-channel messages across a UGC Campaign by keyword "
                "(e.g. payout, Wise, W-8, warmup)." + _STAFF_ONLY
            ),
            adapter_tool_name="ugc_discord_message_search",
            risk_level="read",
            execution="direct",
            required_roles=_STAFF_ROLES,
            input_schema=_schema(
                {
                    "campaign_id": CAMPAIGN_ID,
                    "search": {
                        "type": "string",
                        "minLength": 2,
                        "maxLength": 300,
                        "description": "Search query (at least 2 characters).",
                    },
                    "enrollment_id": _ENROLLMENT_ID,
                    "channel_id": {
                        **_SNOWFLAKE_SCHEMA,
                        "description": "Limit search to one Discord channel snowflake ID.",
                    },
                    "since": {**_ISO_DATETIME_SCHEMA, "description": "Messages on or after this ISO-8601 time."},
                    "until": {**_ISO_DATETIME_SCHEMA, "description": "Messages on or before this ISO-8601 time."},
                    "include_deleted": {
                        "type": "boolean",
                        "description": "Include messages observed as deleted in Discord.",
                    },
                    "page": {
                        "type": "integer",
                        "minimum": 1,
                        "description": "Page number, starting at 1.",
                    },
                    "page_size": {
                        "type": "integer",
                        "minimum": 1,
                        "maximum": _MESSAGE_LIMIT_MAX,
                        "description": f"Messages per page (1-{_MESSAGE_LIMIT_MAX}, default 20).",
                    },
                },
                ["campaign_id", "search"],
            ),
            output_schema=_direct_output_schema("Matching Discord messages (items) and total_count."),
            examples=[
                f"museoncli ugc discord-message +search --campaign-id {campaign} --search 'Wise' --page-size 20"
            ],
            add_arguments=_add_discord_search,
            build_arguments=_discord_search_args,
        ),
        CommandSpec(
            domain=domain,
            resource="discord-message",
            shortcut="+send",
            summary=(
                "Send a plain-text 1:1 message via MuseOn Bot into one enrolled creator's bound "
                "Discord private channel (optionally quoting --reply-to-message-id or pinging "
                "--mention-creator). Does not create a campaign broadcast. An idempotency key "
                "makes retries safe; the CLI makes one when left out and returns it."
                + OUTBOUND_NOTE
                + _STAFF_ONLY
            ),
            adapter_tool_name="ugc_discord_message_send",
            required_roles=_STAFF_ROLES,
            input_schema=_schema(
                {
                    "enrollment_id": _ENROLLMENT_ID,
                    "body": {
                        "type": "string",
                        "minLength": 1,
                        "maxLength": _DISCORD_MAX_CHARS,
                        "description": f"Plain-text Discord message body (at most {_DISCORD_MAX_CHARS} characters).",
                    },
                    "reply_to_message_id": {
                        **_SNOWFLAKE_SCHEMA,
                        "description": "Optional Discord message ID in that channel to reply to.",
                    },
                    "mention_creator": {
                        "type": "boolean",
                        "default": False,
                        "description": "Prefix and ping the creator's Discord account.",
                    },
                    "idempotency_key": {
                        "type": "string",
                        "maxLength": 128,
                        "description": "Stable key for this send; retry with the same key and text.",
                    },
                    "dry_run": DRY_RUN,
                },
                ["enrollment_id", "body"],
            ),
            output_schema=_direct_output_schema(
                "dry_run, enrollment_id, discord, body, idempotency_key and message."
            ),
            examples=[
                f"museoncli ugc discord-message +send --enrollment-id {enrollment} "
                "--body 'Hi! Your settlement breakdown is ready.' --mention-creator --dry-run",
                f"museoncli ugc discord-message +send --enrollment-id {enrollment} "
                "--body 'Thanks! We have submitted your payout.' --reply-to-message-id 1578491405939118124 --yes",
            ],
            add_arguments=_add_discord_send,
            build_arguments=_discord_send_args,
            **OUTBOUND,
        ),
        CommandSpec(
            domain=domain,
            resource="concierge",
            shortcut="+inbox",
            summary=(
                "List Discord Concierge creator inquiries for a UGC Campaign (defaults to open "
                "drafted/escalated inquiries; pass --awaiting-only to hide those already answered "
                "in Discord)." + _STAFF_ONLY
            ),
            adapter_tool_name="ugc_concierge_inbox",
            risk_level="read",
            execution="direct",
            required_roles=_STAFF_ROLES,
            input_schema=_schema(
                {
                    "campaign_id": CAMPAIGN_ID,
                    "status": {
                        "type": "array",
                        "items": {"type": "string", "enum": kebab_choices(INQUIRY_STATUSES)},
                        "description": "Filter by inquiry status (repeatable).",
                    },
                    "awaiting_only": {
                        "type": "boolean",
                        "description": "Exclude inquiries the team has already replied to in Discord.",
                    },
                    "before": {
                        **_ISO_DATETIME_SCHEMA,
                        "description": "Return inquiries before this ISO-8601 timestamp.",
                    },
                    "page_size": {
                        "type": "integer",
                        "minimum": 1,
                        "maximum": _MESSAGE_LIMIT_MAX,
                        "description": f"Inquiries per page (1-{_MESSAGE_LIMIT_MAX}, default 50).",
                    },
                },
                ["campaign_id"],
            ),
            output_schema=_direct_output_schema("List of Concierge inquiries with message text, status and replies."),
            examples=[
                f"museoncli ugc concierge +inbox --campaign-id {campaign} --awaiting-only"
            ],
            add_arguments=_add_concierge_inbox,
            build_arguments=_concierge_inbox_args,
        ),
        CommandSpec(
            domain=domain,
            resource="concierge",
            shortcut="+counts",
            summary=(
                "Count Discord Concierge inquiries by status for a UGC Campaign." + _STAFF_ONLY
            ),
            adapter_tool_name="ugc_concierge_counts",
            risk_level="read",
            execution="direct",
            required_roles=_STAFF_ROLES,
            input_schema=_schema({"campaign_id": CAMPAIGN_ID}, ["campaign_id"]),
            output_schema=_direct_output_schema("Status count list ({status, total})."),
            examples=[f"museoncli ugc concierge +counts --campaign-id {campaign}"],
            add_arguments=_add_concierge_counts,
            build_arguments=_concierge_counts_args,
        ),
        CommandSpec(
            domain=domain,
            resource="concierge",
            shortcut="+reply",
            summary=(
                "Reply to one Discord Concierge inquiry through MuseOn Bot (quotes the creator's "
                "message in Discord, or sends a DM when the inquiry is private)."
                + OUTBOUND_NOTE
                + _STAFF_ONLY
            ),
            adapter_tool_name="ugc_concierge_reply",
            required_roles=_STAFF_ROLES,
            input_schema=_schema(
                {
                    "campaign_id": CAMPAIGN_ID,
                    "id": _INQUIRY_ID,
                    "body": {
                        "type": "string",
                        "minLength": 1,
                        "maxLength": _DISCORD_MAX_CHARS,
                        "description": f"Reply text posted by MuseOn Bot (at most {_DISCORD_MAX_CHARS} characters).",
                    },
                    "expected_updated_at": {
                        **_ISO_DATETIME_SCHEMA,
                        "description": "Optional compare-and-set updated_at token; read live when omitted.",
                    },
                    "dry_run": DRY_RUN,
                },
                ["campaign_id", "id", "body"],
            ),
            output_schema=_direct_output_schema("dry_run, inquiry, body, expected_updated_at and result."),
            examples=[
                f"museoncli ugc concierge +reply --campaign-id {campaign} --id {inquiry} "
                "--body 'Your payout is queued for Friday.' --dry-run"
            ],
            add_arguments=_add_concierge_reply,
            build_arguments=_concierge_reply_args,
            **OUTBOUND,
        ),
        CommandSpec(
            domain=domain,
            resource="concierge",
            shortcut="+dismiss",
            summary=(
                "Dismiss one Discord Concierge inquiry without posting a reply."
                + OUTBOUND_NOTE
                + _STAFF_ONLY
            ),
            adapter_tool_name="ugc_concierge_dismiss",
            required_roles=_STAFF_ROLES,
            input_schema=_schema(
                {
                    "campaign_id": CAMPAIGN_ID,
                    "id": _INQUIRY_ID,
                    "expected_updated_at": {
                        **_ISO_DATETIME_SCHEMA,
                        "description": "Optional compare-and-set updated_at token; read live when omitted.",
                    },
                    "dry_run": DRY_RUN,
                },
                ["campaign_id", "id"],
            ),
            output_schema=_direct_output_schema("dry_run, inquiry, expected_updated_at and result."),
            examples=[
                f"museoncli ugc concierge +dismiss --campaign-id {campaign} --id {inquiry} --dry-run"
            ],
            add_arguments=_add_concierge_dismiss,
            build_arguments=_concierge_dismiss_args,
            **OUTBOUND,
        ),
    ]


EXECUTORS = {
    "ugc.discord-message-list": direct_enveloped(_execute_discord_list),
    "ugc.discord-message-search": direct_enveloped(_execute_discord_search),
    "ugc.discord-message-send": _with_notes(_execute_discord_send),
    "ugc.concierge-inbox": direct_enveloped(_execute_concierge_inbox),
    "ugc.concierge-counts": direct_enveloped(_execute_concierge_counts),
    "ugc.concierge-reply": _with_notes(_execute_concierge_reply),
    "ugc.concierge-dismiss": _with_notes(_execute_concierge_dismiss),
}
