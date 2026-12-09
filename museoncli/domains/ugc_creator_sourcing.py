"""Creator Sourcing commands: the internal 创作者库 page (/creators / /creator-sourcing).

Covers both pools on the staff-only Creators library:

1. **Registered / applied pool** (``/api/v2/ugc/agency/{organization}/creator-library``):
   ``+list``, ``+questions``, ``+forms`` and ``+works`` — everyone who joined the community
   or applied to a project, with form answers and project performance (D-133, D-134).
2. **External creators pool** (``/api/v2/social-hook-library``):
   ``+external-summary``, ``+external-list``, ``+external-top-videos``, ``+external-videos``,
   ``+external-notes``, ``+external-add`` and ``+external-runs`` — external creators
   discovered through social video analysis, with brand overlaps, MuseOn collaboration tags,
   organization notes, and creator intake (D-193).

MuseOn staff only, exactly as the page: the server checks ``is_staff`` on the live profile
and enforces organization membership and the API key's organization fence on note reads.
Team notes are still edited in a signed-in browser only.
"""

from __future__ import annotations

import argparse
import re
import uuid as uuid_mod
from dataclasses import replace
from typing import Any
from urllib.parse import quote

from museoncli.domains._model import CommandSpec, Domain
from museoncli.domains._org_reads import (
    B,
    D,
    PAGE,
    PAGE_SIZE,
    TZ,
    Route,
    choice,
    get,
    read,
    require_organization,
    text,
    uuid,
)
from museoncli.domains._shared import _direct_output_schema
from museoncli.domains.hireaicreator import _load, _wire, arr, obj
from museoncli.envelopes import direct_api_envelope
from museoncli.execution import CommandContext

EXECUTORS: dict[str, Any] = {}

LIBRARY = "/ugc/agency/{organization_id}/creator-library"
EXTERNAL_LIBRARY = "/social-hook-library"
STAFF = " MuseOn staff only, as in the web."
#: Staff, with the organization's creator read: the page's own rule (museon D-133). The CLI
#: records it and does not enforce it; a caller who is not staff is the server's refusal.
STAFF_POLICY = "staff_with_organization_creator_read"
EXTERNAL_WRITE_POLICY = "staff_social_hook_library_access"
MAX_EXTERNAL_ADD_CREATORS = 10
DEFAULT_EXTERNAL_VIDEOS_PER_CREATOR = 3
MAX_EXTERNAL_VIDEOS_PER_CREATOR = 5
REQUEST_KEY_RE = re.compile(r"^[A-Za-z0-9-]{8,64}$")
BRAND_KEY_RE = re.compile(r"^[a-z0-9]{2,120}$")


def _staff(spec: CommandSpec) -> CommandSpec:
    policy = EXTERNAL_WRITE_POLICY if spec.risk_level != "read" else STAFF_POLICY
    return replace(spec, required_roles=("staff",), resource_policy=policy)


def _strip_handle(raw: str) -> str:
    return raw.strip().lstrip("@")


def _external_filter_props() -> dict[str, Any]:
    return {
        "search": text("Matches creator handle, nickname, bio, video text, or organization notes."),
        "recommendation": choice(
            "Keep only recommended or not-recommended videos/creators.",
            "recommended",
            "not-recommended",
        ),
        "language": {
            **arr(
                text("Language bucket from sourcing +external-summary.", max_length=40), maximum=20
            ),
            "description": (
                "Language bucket from `sourcing +external-summary` (e.g. en, ja, unlabeled). "
                "Repeatable."
            ),
        },
        "archetype": {
            **arr(
                text("Archetype bucket from sourcing +external-summary.", max_length=80), maximum=20
            ),
            "description": "Hook archetype bucket from `sourcing +external-summary`. Repeatable.",
        },
        "style_match": {
            **arr(
                text("Style match bucket from sourcing +external-summary.", max_length=80),
                maximum=20,
            ),
            "description": "Style-match bucket from `sourcing +external-summary`. Repeatable.",
        },
        "published_from": {
            **D,
            "description": "Inclusive start publish date (YYYY-MM-DD) in --timezone.",
        },
        "published_to": {
            **D,
            "description": "Inclusive end publish date (YYYY-MM-DD) in --timezone.",
        },
        "timezone": {
            **TZ,
            "description": "IANA timezone for --published-from / --published-to (default UTC).",
        },
    }


def _external_filter_query(a: dict[str, Any]) -> dict[str, Any]:
    published_from = a.get("published_from")
    published_to = a.get("published_to")
    tz = a.get("timezone") if (published_from or published_to) else None
    return {
        "q": a.get("search"),
        "recommendation": a.get("recommendation"),
        "language": a.get("language"),
        "archetype": a.get("archetype"),
        "style_match": a.get("style_match"),
        "published_from": published_from,
        "published_to": published_to,
        "timezone": tz,
    }


def _check_date_bounds(a: dict[str, Any]) -> None:
    start, end = a.get("published_from"), a.get("published_to")
    if start and end and start > end:
        raise ValueError(f"--published-from ({start}) must not be after --published-to ({end})")


def _check_external_list(a: dict[str, Any]) -> None:
    _check_date_bounds(a)
    min_plays, max_plays = a.get("min_avg_plays"), a.get("max_avg_plays")
    if min_plays is not None and max_plays is not None and min_plays > max_plays:
        raise ValueError(
            f"--min-avg-plays ({min_plays}) must not exceed --max-avg-plays ({max_plays})"
        )
    min_f, max_f = a.get("min_followers"), a.get("max_followers")
    if min_f is not None and max_f is not None and min_f > max_f:
        raise ValueError(f"--min-followers ({min_f}) must not exceed --max-followers ({max_f})")


def _check_external_videos(a: dict[str, Any]) -> None:
    _check_date_bounds(a)
    brand_key = a.get("brand_key")
    if brand_key is not None and not BRAND_KEY_RE.fullmatch(brand_key):
        raise ValueError(
            f"--brand-key must be 2-120 lowercase alphanumeric characters, got {brand_key!r}"
        )


def _check_external_add(a: dict[str, Any]) -> None:
    creators = a.get("creator") or []
    if not creators:
        raise ValueError("pass at least one --creator (Instagram username or profile URL)")
    if len(creators) > MAX_EXTERNAL_ADD_CREATORS:
        raise ValueError(
            f"at most {MAX_EXTERNAL_ADD_CREATORS} --creator entries per request, got {len(creators)}"
        )
    key = a.get("request_key")
    if key is not None and not REQUEST_KEY_RE.fullmatch(key):
        raise ValueError(
            f"--request-key must be 8-64 ASCII letters, digits or hyphens, got {key!r}"
        )


async def _exec_external_list(ctx: CommandContext, a: dict[str, Any]) -> Any:
    include_notes = a.get("include_notes", True)
    org_id = ctx.organization_id if include_notes else None
    query = {
        **_external_filter_query(a),
        "sort": a.get("sort"),
        "min_avg_plays": a.get("min_avg_plays"),
        "max_avg_plays": a.get("max_avg_plays"),
        "min_followers": a.get("min_followers"),
        "max_followers": a.get("max_followers"),
        "min_recommended": a.get("min_recommended"),
        "brand": a.get("brand"),
        "organization_id": org_id,
        "page": a.get("page", 1),
        "page_size": a.get("page_size", 50),
    }
    return await get(ctx, Route(EXTERNAL_LIBRARY + "/creators", query))


async def _exec_external_top_videos(ctx: CommandContext, a: dict[str, Any]) -> Any:
    include_notes = a.get("include_notes", True)
    org_id = ctx.organization_id if include_notes else None
    creators = [_strip_handle(c) for c in (a.get("creator") or []) if _strip_handle(c)]
    if not creators:
        raise ValueError("pass at least one non-empty --creator username")
    query = {
        **_external_filter_query(a),
        "creators": creators,
        "per_creator": a.get("per_creator", 4),
        "organization_id": org_id,
    }
    return await get(ctx, Route(EXTERNAL_LIBRARY + "/creators/top-videos", query))


async def _exec_external_videos(ctx: CommandContext, a: dict[str, Any]) -> Any:
    creator = _strip_handle(a["creator"]) if a.get("creator") else None
    query = {
        **_external_filter_query(a),
        "creator": creator,
        "mine": True if a.get("mine") else None,
        "brand_key": a.get("brand_key"),
        "sort": a.get("sort"),
        "page": a.get("page", 1),
        "page_size": a.get("page_size", 50),
    }
    return await get(ctx, Route(EXTERNAL_LIBRARY + "/videos", query))


async def _exec_external_notes(ctx: CommandContext, a: dict[str, Any]) -> Any:
    org_id = require_organization(ctx)
    creator = _strip_handle(a["creator"])
    if not creator:
        raise ValueError("--creator must be a non-empty Instagram username")
    path = f"{EXTERNAL_LIBRARY}/creators/{quote(creator, safe='')}/notes"
    return await get(ctx, Route(path, {"organization_id": org_id}))


def _external_add_spec() -> CommandSpec:
    props: dict[str, Any] = {
        "creator": {
            **arr(
                text("Instagram username or profile URL.", max_length=500),
                maximum=MAX_EXTERNAL_ADD_CREATORS,
            ),
            "minItems": 1,
            "description": (
                f"Instagram username or profile URL to analyse and add (1-{MAX_EXTERNAL_ADD_CREATORS}). "
                "Repeatable."
            ),
        },
        "videos_per_creator": {
            "type": "integer",
            "minimum": 1,
            "maximum": MAX_EXTERNAL_VIDEOS_PER_CREATOR,
            "description": (
                f"Top recent Reels to analyse per creator (1-{MAX_EXTERNAL_VIDEOS_PER_CREATOR}, "
                f"default {DEFAULT_EXTERNAL_VIDEOS_PER_CREATOR})."
            ),
        },
        "request_key": {
            "type": "string",
            "minLength": 8,
            "maxLength": 64,
            "pattern": "^[A-Za-z0-9-]{8,64}$",
            "description": (
                "Idempotency key (8-64 ASCII letters, digits or hyphens); generated if omitted."
            ),
        },
        "dry_run": {
            **B,
            "description": "Preview the normalized creator intake payload without starting analysis.",
        },
    }
    required = ("creator",)
    schema = obj(props, required)
    name = "ugc.sourcing-external-add"

    def add_arguments(parser: argparse.ArgumentParser) -> None:
        parser.add_argument("--args-json")
        parser.add_argument("--args-file")
        parser.add_argument(
            "--creator",
            dest="creator",
            action="append",
            default=argparse.SUPPRESS,
            help=props["creator"]["description"],
        )
        parser.add_argument(
            "--videos-per-creator",
            dest="videos_per_creator",
            type=int,
            default=argparse.SUPPRESS,
            help=props["videos_per_creator"]["description"],
        )
        parser.add_argument(
            "--request-key",
            dest="request_key",
            default=argparse.SUPPRESS,
            help=props["request_key"]["description"],
        )
        parser.add_argument(
            "--dry-run",
            dest="dry_run",
            action=argparse.BooleanOptionalAction,
            default=argparse.SUPPRESS,
            help=props["dry_run"]["description"],
        )

    def build(args: argparse.Namespace) -> dict[str, Any]:
        payload = _load(args, props, required)
        _check_external_add(payload)
        return payload

    async def run(ctx: CommandContext) -> dict[str, Any]:
        arguments = _wire(dict(ctx.arguments), schema)
        creators = [c.strip() for c in arguments["creator"] if c.strip()]
        if not creators:
            raise ValueError("pass at least one non-empty --creator")
        videos_per_creator = int(
            arguments.get("videos_per_creator") or DEFAULT_EXTERNAL_VIDEOS_PER_CREATOR
        )
        request_key = str(arguments.get("request_key") or uuid_mod.uuid4())
        body = {
            "creators": creators,
            "videos_per_creator": videos_per_creator,
            "request_key": request_key,
        }
        data = await ctx.api_data_v2(
            ctx.cfg, "POST", f"{EXTERNAL_LIBRARY}/intake/creators", json_body=body
        )
        return direct_api_envelope(name, data, site_url=ctx.cfg.site_url)

    EXECUTORS[name] = run
    return CommandSpec(
        domain=Domain.UGC,
        resource="sourcing",
        shortcut="+external-add",
        summary=(
            "Submit up to 10 external Instagram creators (usernames or profile URLs) to analyse "
            "their most played recent Reels and add them to the external creator library. "
            "Run with --dry-run first to preview; pass --request-key for idempotent retries."
            + STAFF
        ),
        risk_level="write",
        execution="direct",
        supports_dry_run=True,
        adapter_tool_name="ugc_sourcing_external_add",
        input_schema=schema,
        output_schema=_direct_output_schema(
            "Per-creator submission statuses (entries) and created analysis run_ids."
        ),
        examples=[
            "museoncli ugc sourcing +external-add --creator rinar.creates --creator anricoben "
            "--videos-per-creator 3 --dry-run"
        ],
        add_arguments=add_arguments,
        build_arguments=build,
    )


def _choices(description: str, *values: str) -> dict[str, Any]:
    return {**arr(choice(description, *values), maximum=len(values)), "description": description}


#: What the profile stores: `US`, and a language tag whose first part is lower case (`en`,
#: `zh-Hant`). Other spellings are refused here rather than matching nobody.
COUNTRY = "^[A-Za-z]{2}$"
LANGUAGE = "^[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8})*$"
ANSWER = "^.*\\S.*::.+$"
#: The topics and content types the creator form offers (museon `CreatorDetails`).
CATEGORIES = (
    "beauty",
    "fashion",
    "food",
    "pets",
    "technology",
    "gaming",
    "home",
    "fitness",
    "travel",
    "parenting",
    "lifestyle",
    "other",
    "exploring",
)
CONTENT_TYPES = (
    "tutorial",
    "review",
    "unboxing",
    "vlog",
    "comedy",
    "testimonial",
    "screen-recording",
    "other",
    "exploring",
)


def _coded(description: str) -> dict[str, Any]:
    return {**arr(text(description, max_length=40), maximum=50), "description": description}


#: Each coded flag, its form, and the refusal that says what to type instead.
_CODED = (
    ("country", COUNTRY, "--country takes two-letter ISO codes such as US or BR, got {!r}"),
    (
        "language",
        LANGUAGE,
        "--language takes language codes such as en, es or zh-Hant, not names, got {!r}",
    ),
    (
        "answer",
        ANSWER,
        "--answer is QUESTION::VALUE, e.g. 'Which of these have you done before?::3D design' "
        "(questions and values from `museoncli ugc sourcing +questions`), got {!r}",
    ),
)


def _check_list(a: dict[str, Any]) -> None:
    """A value in the wrong form would match nobody and answer an empty page; refuse it."""
    for key, pattern, message in _CODED:
        for value in a.get(key) or ():
            if re.search(pattern, value) is None:
                raise ValueError(message.format(value))


def _language(tag: str) -> str:
    first, _, rest = tag.partition("-")
    return first.lower() + ("-" + rest if rest else "")


def _list_route(a: dict[str, Any]) -> Route:
    countries, languages = a.get("country"), a.get("language")
    return Route(
        LIBRARY,
        {
            "q": a.get("search"),
            "sort": a.get("sort"),
            "countries": [code.upper() for code in countries] if countries else None,
            "languages": [_language(tag) for tag in languages] if languages else None,
            "categories": a.get("category"),
            "content_types": a.get("content_type"),
            "platforms": a.get("platform"),
            "sources": a.get("source"),
            "cooperation": a.get("cooperation"),
            "campaign_id": a.get("campaign_id"),
            "activity": a.get("activity"),
            "note": a.get("note"),
            "min_avg_views": a.get("min_avg_views"),
            "min_followers": a.get("min_followers"),
            "viral_only": a.get("viral_only"),
            "answer": a.get("answer"),
        },
    )


def specs() -> list[CommandSpec]:
    return [_staff(spec) for spec in _specs()]


def _specs() -> list[CommandSpec]:
    return [
        read(
            EXECUTORS,
            Domain.UGC,
            "sourcing",
            "list",
            summary=(
                "Find creators for a new project: everyone who joined the community or applied "
                "to a project, filtered and sorted, with how they joined, what they declared, "
                "their latest form answers (`form_answers`), sample videos and work link, their "
                "projects, performance (posts, average and best views, viral posts, last post), "
                "latest stills and the team's note. Total in `total`. Narrow by form answers "
                "with --answer; `sourcing +questions` lists the questions and choices." + STAFF
            ),
            properties={
                "search": text("Name, handle, note or any form answer contains this."),
                "sort": choice(
                    "Order (default newest).",
                    "newest",
                    "avg-views",
                    "viral",
                    "followers",
                    "last-post",
                    "posts",
                ),
                "country": _coded(
                    "Two-letter ISO country code they declared, e.g. US. Repeatable."
                ),
                "language": _coded(
                    "Language code they speak, e.g. en, es, zh-Hant (not a language name). "
                    "Repeatable."
                ),
                "category": _choices("Primary topic they declared. Repeatable.", *CATEGORIES),
                "content_type": _choices("Content type they declared. Repeatable.", *CONTENT_TYPES),
                "platform": _choices(
                    "Has an account on this platform. Repeatable.",
                    "instagram",
                    "tiktok",
                    "youtube",
                    "facebook",
                    "x",
                ),
                "source": _choices(
                    "How they joined. Repeatable.",
                    "community",
                    "community-referral",
                    "recruitment-link",
                    "creator-referral",
                    "apply-page",
                    "invitation",
                    "discord",
                    "import",
                    "unknown",
                ),
                "cooperation": choice(
                    "Worked with us before or not.",
                    "all",
                    "cooperated",
                    "working",
                    "never",
                    "pending",
                ),
                "campaign_id": uuid("Only people in this project (UGC Campaign id)."),
                "activity": choice(
                    "When they last posted in our projects.",
                    "all",
                    "within-7",
                    "within-30",
                    "within-90",
                    "inactive-30",
                    "inactive-90",
                    "never",
                ),
                "note": choice("Whether the team wrote a note.", "all", "with", "without"),
                "min_avg_views": {
                    "type": "integer",
                    "minimum": 0,
                    "description": "Average views of their confirmed posts at least this.",
                },
                "min_followers": {
                    "type": "integer",
                    "minimum": 0,
                    "description": (
                        "Largest follower count at least this, among the accounts they post "
                        "with in our projects (the accounts on their forms are not measured)."
                    ),
                },
                "viral_only": {
                    "type": "boolean",
                    "description": "Only people with a confirmed post past 10,000 views.",
                },
                "answer": {
                    **arr(text("Form answer filter.", max_length=300), maximum=50),
                    "description": (
                        "Their latest answer to a form question holds this value, written "
                        "QUESTION::VALUE with the question and value exactly as "
                        "`sourcing +questions` lists them (question in any case). Repeatable: "
                        "values of one question match any, different questions must all match."
                    ),
                },
            },
            route=_list_route,
            check=_check_list,
            paging="offset",
            example=(
                "museoncli ugc sourcing +list --country US --language en "
                "--answer 'Which of these have you done before?::3D design' "
                "--sort avg-views --page-size 20"
            ),
            output="A page of creators (items), total, offset, limit and notes_visible.",
        ),
        read(
            EXECUTORS,
            Domain.UGC,
            "sourcing",
            "questions",
            summary=(
                "List the form questions creators in scope answered, most answered first: each "
                "question's label and type, how many people answered it, and for a choice "
                "question how many chose each value. Use a label and value with "
                "`sourcing +list --answer 'QUESTION::VALUE'`." + STAFF
            ),
            properties={},
            route=lambda a: Route(LIBRARY + "/form-questions"),
            example="museoncli ugc sourcing +questions",
            output="The questions (items), each with label, type, people and options.",
        ),
        read(
            EXECUTORS,
            Domain.UGC,
            "sourcing",
            "forms",
            summary=(
                "Read every form one creator filled in, newest first: the community registration "
                "form (naming the project it was sent with, if any) and each project application "
                "with its answers, accounts and sample videos." + STAFF
            ),
            properties={"id": uuid("UGC creator id from sourcing +list.")},
            required=("id",),
            route=lambda a: Route(LIBRARY + "/{id}/applications"),
            example="museoncli ugc sourcing +forms --id <creator_id>",
            output="creator_id and the forms (items).",
        ),
        read(
            EXECUTORS,
            Domain.UGC,
            "sourcing",
            "works",
            summary=(
                "Read one creator's newest works in our projects (up to `limit`): each cut's "
                "still, media and original links, project, platform, publish date and views of "
                "its latest post." + STAFF
            ),
            properties={"id": uuid("UGC creator id from sourcing +list.")},
            required=("id",),
            route=lambda a: Route(LIBRARY + "/{id}/works"),
            example="museoncli ugc sourcing +works --id <creator_id>",
            output="creator_id, the works (items) and limit.",
        ),
        read(
            EXECUTORS,
            Domain.UGC,
            "sourcing",
            "external-summary",
            summary=(
                "Read summary counts and filter buckets of the external creator library "
                "(total videos, external creators, recommended videos, and valid values for "
                "--language, --archetype and --style-match)." + STAFF
            ),
            properties={
                "timezone": {
                    **TZ,
                    "description": "IANA timezone for the daily trend buckets (default UTC).",
                }
            },
            route=lambda a: Route(
                EXTERNAL_LIBRARY + "/summary",
                {"timezone": a.get("timezone", "UTC")},
            ),
            example="museoncli ugc sourcing +external-summary",
            output=(
                "video_count, creator_count, recommended_count, languages, archetypes, "
                "style_matches and trend."
            ),
        ),
        read(
            EXECUTORS,
            Domain.UGC,
            "sourcing",
            "external-list",
            summary=(
                "Find external creators discovered through social video analysis (the 外部博主 "
                "tab on /creators): filter by search, language, archetype, style match, "
                "recommendation, brand, followers and average plays. Each row carries "
                "content_brands, museon_brands (whether already cooperated with MuseOn) and "
                "the selected organization's latest_note / note_count." + STAFF
            ),
            properties={
                **_external_filter_props(),
                "sort": choice(
                    "Order (default plays).",
                    "plays",
                    "videos",
                    "score",
                    "followers",
                ),
                "min_avg_plays": {
                    "type": "integer",
                    "minimum": 0,
                    "description": "Minimum average play count across matching videos.",
                },
                "max_avg_plays": {
                    "type": "integer",
                    "minimum": 0,
                    "description": "Maximum average play count across matching videos.",
                },
                "min_followers": {
                    "type": "integer",
                    "minimum": 0,
                    "description": "Minimum follower count.",
                },
                "max_followers": {
                    "type": "integer",
                    "minimum": 0,
                    "description": "Maximum follower count.",
                },
                "min_recommended": {
                    "type": "integer",
                    "minimum": 0,
                    "description": "Minimum number of recommended videos.",
                },
                "brand": text(
                    "Keep creators promoting or having collaborated with a brand containing this."
                ),
                "include_notes": {
                    **B,
                    "description": (
                        "Attach the selected organization's notes and match them with --search "
                        "(default true when an organization is selected; pass --no-include-notes "
                        "to browse without organization notes)."
                    ),
                },
                "page": PAGE,
                "page_size": PAGE_SIZE,
            },
            execute=_exec_external_list,
            check=_check_external_list,
            example=(
                "museoncli ugc sourcing +external-list --language ja --min-followers 1000 "
                "--min-avg-plays 2000 --sort plays --page-size 20"
            ),
            output="A page of external creators (items), total, page and page_size.",
        ),
        read(
            EXECUTORS,
            Domain.UGC,
            "sourcing",
            "external-top-videos",
            summary=(
                "Read the top-scoring analyzed videos for up to 100 external creators in one "
                "batch request, matching the 外部博主 table preview." + STAFF
            ),
            properties={
                "creator": {
                    **arr(text("Instagram username (without @).", max_length=200), maximum=100),
                    "minItems": 1,
                    "description": "External creator Instagram username (1-100). Repeatable.",
                },
                "per_creator": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 6,
                    "description": "Videos returned per creator (1-6, default 4).",
                },
                **_external_filter_props(),
                "include_notes": {
                    **B,
                    "description": (
                        "Pass the selected organization so --search matches the same way as "
                        "sourcing +external-list (default true when an organization is selected)."
                    ),
                },
            },
            required=("creator",),
            execute=_exec_external_top_videos,
            check=_check_date_bounds,
            example=(
                "museoncli ugc sourcing +external-top-videos --creator rinar.creates "
                "--creator anricoben --per-creator 3"
            ),
            output="items list of {creator_username, videos}.",
        ),
        read(
            EXECUTORS,
            Domain.UGC,
            "sourcing",
            "external-videos",
            summary=(
                "List analyzed videos in the external creator library, optionally narrowed to "
                "one external creator (--creator), one promoted brand (--brand-key) or the "
                "caller's own submissions (--mine)." + STAFF
            ),
            properties={
                "creator": text("Single external creator Instagram username (without @)."),
                "mine": {
                    **B,
                    "description": "Keep only videos submitted by the signed-in caller.",
                },
                "brand_key": {
                    "type": "string",
                    "minLength": 2,
                    "maxLength": 120,
                    "pattern": "^[a-z0-9]{2,120}$",
                    "description": "Keep only videos promoting this brand key.",
                },
                **_external_filter_props(),
                "sort": choice(
                    "Order (default newest).",
                    "newest",
                    "score",
                    "plays",
                ),
                "page": PAGE,
                "page_size": PAGE_SIZE,
            },
            execute=_exec_external_videos,
            check=_check_external_videos,
            example=(
                "museoncli ugc sourcing +external-videos --creator rinar.creates "
                "--sort score --page-size 12"
            ),
            output="A page of analyzed videos (items), total, page and page_size.",
        ),
        read(
            EXECUTORS,
            Domain.UGC,
            "sourcing",
            "external-notes",
            summary=(
                "Read the selected organization's notes on one external creator, newest first."
                + STAFF
            ),
            properties={
                "creator": text("External creator Instagram username (without @)."),
            },
            required=("creator",),
            execute=_exec_external_notes,
            example="museoncli ugc sourcing +external-notes --creator rinar.creates",
            output="items list of organization notes for that creator.",
        ),
        _external_add_spec(),
        read(
            EXECUTORS,
            Domain.UGC,
            "sourcing",
            "external-runs",
            summary=(
                "Read the caller's recent external creator and format intake runs and their "
                "analysis progress." + STAFF
            ),
            properties={},
            route=lambda a: Route(EXTERNAL_LIBRARY + "/intake/runs"),
            example="museoncli ugc sourcing +external-runs",
            output="items list of recent intake runs with phase, counts and issues.",
        ),
    ]
