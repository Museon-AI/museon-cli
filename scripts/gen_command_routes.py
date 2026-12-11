#!/usr/bin/env python3
"""Record which Museon API routes each CLI command calls.

The Museon API decides who may run a command on the routes it calls (D-113 roles, staff-only
routes); the command spec only declares it (``required_roles``). The API repository runs
this script against a museon-cli checkout when it syncs the command contract and checks
every declared role against the recorded routes, in both directions. The map names
internal routes, so it is written there and never committed here.

It runs every API command through the real parser and dispatcher with input made from its
schema, against a fake API that answers every request with a permissive object and records
(method, path). Nothing leaves the machine. Commands whose validation needs specific input
get it from ``PROBE_INPUT``; the ones it still cannot drive to their write are listed in
``KNOWN_INCOMPLETE``, and the map marks them so.

Usage (from the museon-cli repository root):
    uv run python scripts/gen_command_routes.py --check
    uv run python scripts/gen_command_routes.py --output /path/to/agent_cli_command_routes.json
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import json
import os
import subprocess
import sys
import tempfile
from collections.abc import Iterator
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import httpx  # noqa: E402

import museoncli.main as cli  # noqa: E402
from museoncli import __version__  # noqa: E402
from museoncli.config import AuthState, Config, OrganizationState  # noqa: E402
from museoncli.domains import command_specs  # noqa: E402
from museoncli.domains._model import CommandSpec  # noqa: E402

PROBE_ID = "00000000-0000-4000-8000-00000000abcd"
PROBE_ORG = "70000000-0000-4000-8000-000000000001"
PROBE_API = "https://probe.invalid/api/v1"
PATH_ID = "{id}"
PATH_ORGANIZATION = "{organization_id}"

# Input a command's own validation needs beyond what its schema says (one-of rules,
# "nothing to change", formats). Keys are schema names; values are --args-json input,
# or a list of argv flags for commands that take flags only.
# In an argv list, FILE is a local sample file.
_ID = "00000000-0000-4000-8000-00000000abcd"
_ID2 = "00000000-0000-4000-8000-00000000abce"
_DISCORD = "123456789012345678"
_TRIGGER = '{"schema_version": 1, "kind": "recurring", "cron": "0 9 * * *", "timezone": "UTC"}'
PROBE_INPUT: dict[str, dict[str, Any] | list[str]] = {
    "agentic-campaign.apply-spec": ["--campaign-id", _ID, "--file", "FILE"],
    "agentic-campaign.campaign-update": ["--campaign-id", _ID, "--name", "probe"],
    "agentic-campaign.plan-members-reconcile": [
        "--campaign-id",
        _ID,
        "--plan-id",
        _ID,
        "--account-ids",
        f'["{_ID}"]',
    ],
    "agentic-campaign.plan-supply-update": [
        "--campaign-id",
        _ID,
        "--plan-id",
        _ID,
        "--persona-id",
        _ID,
        "--expected-version",
        "1",
        "--pairs-json",
        f'[{{"format_id": "{_ID}", "topic_id": "{_ID}"}}]',
    ],
    "agentic-campaign.plan-update": ["--campaign-id", _ID, "--plan-id", _ID, "--name", "probe"],
    "ai-slideshow.asset-create": ["--type", "persona", "--name", "probe"],
    "ai-slideshow.asset-update": ["--type", "persona", "--id", _ID, "--name", "probe"],
    "ai-slideshow.publish-bulk-preview-asset-pools": [
        "--account-id",
        _ID,
        "--persona-operation",
        "set",
        "--persona-id",
        _ID,
    ],
    "ai-slideshow.publish-bulk-set-asset-pools": [
        "--account-id",
        _ID,
        "--persona-operation",
        "set",
        "--persona-id",
        _ID,
        "--preview-token",
        "probe",
        "--idempotency-key",
        "probe-route-0000000000000000",
    ],
    "ai-slideshow.publish-bulk-update-config": [
        "--account-updates",
        f'[{{"id": "{_ID}", "output_language": "en"}}]',
    ],
    "ai-slideshow.publish-preview-schedule-plan": [
        "--account-id",
        _ID,
        "--operation",
        "plan",
        "--start-date",
        "2030-01-01",
        "--days",
        "1",
        "--daily-slot",
        "09:00",
        "--timezone",
        "UTC",
    ],
    "ai-slideshow.publish-submit-schedule-plan": [
        "--account-id",
        _ID,
        "--operation",
        "plan",
        "--start-date",
        "2030-01-01",
        "--days",
        "1",
        "--daily-slot",
        "09:00",
        "--timezone",
        "UTC",
        "--idempotency-key",
        "probe-route-0000000000000000",
    ],
    "ai-slideshow.publish-update-schedule": {"id": _ID, "schedule_item_id": _ID, "caption": "p"},
    "campaign.analytics-get": ["--all-time"],
    "campaign.creator-get": ["--creator-id", _ID],
    "campaign.creator-get-performance": [
        "--creator-id",
        _ID,
        "--date-from",
        "2026-01-01",
        "--date-to",
        "2026-01-02",
    ],
    "campaign.format-list": ["--campaign-id", _ID, "--all-time"],
    "campaign.format-post-list": ["--campaign-id", _ID, "--all-time", "--brief-id", _ID],
    "campaign.post-get": ["--content-id", _ID],
    "campaign.post-get-performance": ["--content-id", _ID],
    "campaign.settings-update": ["--campaign-id", _ID, "--approval-mode", "manual"],
    "campaign.staff-set": ["--campaign-id", _ID, "--no-managers"],
    "research.analyze-visual": ["--prompt", "probe", "--media", "https://example.com/p.png"],
    "routines.create-ad-hoc": [
        "--name",
        "probe",
        "--instruction",
        "probe",
        "--trigger-config-json",
        _TRIGGER,
    ],
    "routines.create-draft": [
        "--name",
        "probe",
        "--instruction",
        "probe",
        "--trigger-config-json",
        _TRIGGER,
    ],
    "routines.rebuild-ad-hoc": [
        "--id",
        _ID,
        "--name",
        "probe",
        "--instruction",
        "probe",
        "--trigger-config-json",
        _TRIGGER,
    ],
    "routines.record": ["output", "--id", _ID, "--content", "probe"],
    "social-account.bulk-submit-profile-edit": [
        "--account-updates",
        f'[{{"id": "{_ID}", "bio": "probe"}}]',
        "--update-bio",
    ],
    "social-account.submit-profile-edit": {"id": _ID, "bio": "probe"},
    "ugc.auto-nudge-update": ["--campaign-id", _ID, "--off"],
    "ugc.brief-library-update": ["--id", _ID, "--expected-version", "1", "--title", "probe"],
    "ugc.brief-update": [
        "--campaign-id",
        _ID,
        "--id",
        _ID,
        "--expected-version",
        "1",
        "--title",
        "probe",
    ],
    "ugc.broadcast-create": ["--campaign-id", _ID, "--body", "probe"],
    "ugc.broadcast-update": ["--campaign-id", _ID, "--id", _ID, "--body", "probe"],
    "ugc.client-report-config-update": ["--campaign-id", _ID, "--timezone", "UTC"],
    "ugc.creative-merge": ["--campaign-id", _ID, "--id", _ID, "--merged-creative-id", _ID2],
    "ugc.discord-server-initialize": ["--campaign-id", _ID, "--guild-id", _DISCORD],
    "ugc.discord-server-set": ["--campaign-id", _ID, "--guild-id", _DISCORD],
    "ugc.invitation-create": ["--campaign-id", _ID, "--email", "probe@example.com"],
    "ugc.pay-rate-create": [
        "--campaign-id",
        _ID,
        "--payscale-id",
        _ID,
        "--kind",
        "video-content",
        "--rate-json",
        '{"amount_cents": 100}',
    ],
    "ugc.pay-rate-update": [
        "--campaign-id",
        _ID,
        "--id",
        _ID,
        "--rate-json",
        '{"amount_cents": 100}',
    ],
    "ugc.reminder-delegation-create": [
        "--campaign-id",
        _ID,
        "--user-id",
        _ID,
        "--delegate-user-id",
        _ID2,
        "--starts-at",
        "2026-01-01T00:00:00Z",
        "--ends-at",
        "2026-01-02T00:00:00Z",
    ],
    "ugc.reminder-update": ["--campaign-id", _ID, "--timezone", "UTC"],
    "ugc.task-set-assignees": ["--id", _ID, "--assignee-user-id", _ID],
}

# Commands the probe cannot drive to their write yet: their file records only the routes it
# reached and lists them under "incomplete", so a reader knows their route set is partial.
# The script fails when this set and the probe disagree, so it only shrinks on purpose.
KNOWN_INCOMPLETE: frozenset[str] = frozenset(
    {
        "agentic-campaign.apply-spec",
        "agentic-campaign.plan-supply-update",
        "analytics.board-update",
        "campaign.rename",
        "hireaicreator.test-plan-ensure",
        "hireaicreator.video-create",
        "hireaicreator.video-publish-local",
        "hireaicreator.warmup-configure",
        "hireaicreator.warmup-create",
        "hireaicreator.warmup-replace",
        "publish.post-schedule",
        "social-account.registration-mark-stuck",
        "social-account.tag-remove",
        "ugc.brief-library-archive",
        "ugc.brief-library-update",
        "ugc.brief-update",
        "ugc.broadcast-schedule",
        "ugc.broadcast-send",
        "ugc.client-report-approve",
        "ugc.client-report-request-review",
        "ugc.client-report-send",
        "ugc.client-report-skip",
        "ugc.creative-merge",
        "ugc.creative-set-brief",
        "ugc.enrollment-graduate-trial",
        "ugc.enrollment-remove",
        "ugc.enrollment-set-payscale",
        "ugc.pay-rate-create",
        "ugc.pay-rate-update",
        "ugc.task-run-action",
    }
)


class Anything(dict):  # type: ignore[type-arg]
    """A response that answers every read an executor makes, so it reaches its write."""

    def __missing__(self, key: Any) -> Any:
        return _answer(key)

    def get(self, key: Any, default: Any = None) -> Any:  # noqa: ARG002
        return dict.get(self, key, _answer(key))

    def __bool__(self) -> bool:
        return True

    def __len__(self) -> int:
        return 1

    def __iter__(self) -> Iterator[Any]:
        yield Anything()

    def __str__(self) -> str:
        return PROBE_ID

    def __int__(self) -> int:
        return 1

    def __eq__(self, other: object) -> bool:
        return _AGREEABLE[0] or other is self

    def __ne__(self, other: object) -> bool:
        return not self.__eq__(other)

    def __hash__(self) -> int:
        return hash(PROBE_ID)


class AnyRows(list):  # type: ignore[type-arg]
    """A list endpoint's answer: one row, and still readable as an object."""

    def __init__(self) -> None:
        super().__init__([Anything()])

    def get(self, key: Any, default: Any = None) -> Any:  # noqa: ARG002
        return _answer(key)

    def __getitem__(self, key: Any) -> Any:
        if isinstance(key, str):
            return _answer(key)
        return super().__getitem__(key)


_PAGING_KEYS = ("cursor", "has_more", "next_page", "next_offset")
_LIST_KEYS = ("items", "rows", "results", "records", "entries")


_LIST_SHAPED = [False]
"""Whether a GET of a plural path answers a list rather than an object."""

_AGREEABLE = [True]
"""Whether an Anything equals every value. A lookup by value passes when it does; a
"nothing changed" check lets the write through when it does not. Each command is tried
both ways."""


def _answer(key: Any) -> Any:
    """Paging keys say "no more pages", ids are the probe id, list keys hold one row,
    versions are 1, the rest is another Anything."""
    if isinstance(key, str) and any(word in key for word in _PAGING_KEYS):
        return None
    if key == "id" or (isinstance(key, str) and key.endswith("_id")):
        return PROBE_ID
    if key in ("version", "expected_version"):
        return 1
    if key in ("name", "title", "label", "handle", "slug"):
        return "probe"
    if key in _LIST_KEYS or (
        isinstance(key, str) and key.endswith("s") and not key.endswith(("ss", "us", "is"))
    ):
        return [Anything()]
    return Anything()


def _synth(schema: Any, name: str = "") -> Any:  # noqa: PLR0911, PLR0912
    if not isinstance(schema, dict):
        return "probe"
    if "const" in schema:
        return schema["const"]
    if schema.get("enum"):
        return schema["enum"][0]
    for key in ("anyOf", "oneOf"):
        if schema.get(key):
            return _synth(schema[key][0], name)
    kind = schema.get("type")
    if isinstance(kind, list):
        kind = next((item for item in kind if item != "null"), "string")
    if kind == "object" or "properties" in schema:
        return _synth_object(schema)
    if kind == "array":
        count = max(1, int(schema.get("minItems", 1)))
        return [_synth(schema.get("items", {}), name) for _ in range(count)]
    if kind in ("integer", "number"):
        return schema.get("minimum", 1) or 1
    if kind == "boolean":
        return True
    fmt = schema.get("format")
    if fmt == "uuid" or name == "id" or name.endswith("_id"):
        return PROBE_ID
    if fmt == "date":
        return "2026-01-01"
    if fmt == "date-time" or name.endswith("_at"):
        return "2030-01-01T00:00:00Z"
    if fmt == "uri" or "url" in name:
        return "https://www.tiktok.com/@probe/video/7000000000000000001"
    if name.endswith("timezone") or fmt == "timezone":
        return "UTC"
    pattern = schema.get("pattern", "")
    if pattern == r"^\d{2}:\d{2}$":
        return "09:00"
    if pattern == r"^\d+$":
        return "1"
    min_length = int(schema.get("minLength", 0) or 0)
    return "probe".ljust(max(min_length, 5), "e")


def _synth_object(schema: dict[str, Any], *, every_field: bool = False) -> dict[str, Any]:
    properties = schema.get("properties", {})
    required = list(schema.get("required", []))
    if every_field:
        required += [key for key in properties if key not in ("dry_run", "organization_id")]
    for key in ("anyOf", "oneOf"):
        for branch in schema.get(key, [])[:1]:
            required += branch.get("required", [])
    return {key: _synth(properties.get(key, {}), key) for key in dict.fromkeys(required)}


def _leaf_parser(parser: argparse.ArgumentParser, argv: list[str]) -> argparse.ArgumentParser:
    for token in argv:
        actions = [a for a in parser._actions if isinstance(a, argparse._SubParsersAction)]  # noqa: SLF001
        if not actions or token not in actions[0].choices:
            break
        parser = actions[0].choices[token]
    return parser


def _flag_argv(parser: argparse.ArgumentParser, values: dict[str, Any]) -> list[str]:
    argv: list[str] = []
    group_firsts = {
        id(group._group_actions[0])  # noqa: SLF001
        for group in parser._mutually_exclusive_groups  # noqa: SLF001
        if group.required
        and group._group_actions  # noqa: SLF001
        and not any(a.dest in values for a in group._group_actions)  # noqa: SLF001
    }
    for action in parser._actions:  # noqa: SLF001
        if not action.option_strings or action.dest in ("help", "args_json", "args_file"):
            continue
        wanted = action.dest in values or action.required or id(action) in group_firsts
        if not wanted:
            continue
        flag = action.option_strings[0]
        if action.nargs == 0:
            argv.append(flag)
            continue
        value = values.get(action.dest, PROBE_ID if action.dest.endswith("id") else "probe")
        if action.choices:
            value = next(iter(action.choices))
        if isinstance(value, list):
            value = value[0]
        if isinstance(value, dict):
            value = json.dumps(value)
        argv += [flag, str(value)]
    return argv


class _Recorder:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []

    def path(self, url: str) -> str:
        path = httpx.URL(url).path.replace(PROBE_ID, PATH_ID)
        return path.replace(PROBE_ORG, PATH_ORGANIZATION)

    async def request(self, cfg: Config, method: str, url: str, **_: Any) -> Any:  # noqa: ARG002
        path = self.path(url)
        self.calls.append((method.upper(), path))
        last = path.rstrip("/").rsplit("/", 1)[-1]
        if _LIST_SHAPED[0] and method.upper() == "GET" and last.endswith("s") and last != PATH_ID:
            return AnyRows()
        return Anything()

    def transport(self, request: httpx.Request) -> httpx.Response:
        # A signed upload URL is storage, not a Museon API route.
        if request.url.host == httpx.URL(PROBE_API).host:
            self.calls.append((request.method.upper(), self.path(str(request.url))))
        return httpx.Response(200, json={"success": True, "data": {"id": PROBE_ID}})

    async def download(self, cfg: Config, path: str, **_: Any) -> dict[str, Any]:
        self.calls.append(("GET", self.path(f"{cfg.api_base_url.rstrip('/')}{path}")))
        return {"content_type": "video/mp4", "bytes": 1}


@contextlib.contextmanager
def _probe_environment(recorder: _Recorder, workdir: Path) -> Iterator[None]:
    cfg = Config(
        api_base_url=PROBE_API,
        auth=AuthState(api_key="probe", user={"id": PROBE_ID, "is_staff": True}),
        organization=OrganizationState(id=PROBE_ORG, name="Probe"),
    )
    client = httpx.AsyncClient
    saved = (cli.load_config, cli._api_request, cli.download_api_file, httpx.AsyncClient)  # noqa: SLF001
    cwd = Path.cwd()
    cli.load_config = lambda: cfg
    cli._api_request = recorder.request  # type: ignore[assignment]  # noqa: SLF001
    cli.download_api_file = recorder.download  # type: ignore[assignment]
    httpx.AsyncClient = lambda **kwargs: client(  # type: ignore[misc]
        **{k: v for k, v in kwargs.items() if k != "transport"},
        transport=httpx.MockTransport(recorder.transport),
    )
    os.chdir(workdir)
    try:
        yield
    finally:
        os.chdir(cwd)
        cli.load_config, cli._api_request, cli.download_api_file, httpx.AsyncClient = saved  # noqa: SLF001


_PARSER: argparse.ArgumentParser | None = None


def _parser() -> argparse.ArgumentParser:
    global _PARSER  # noqa: PLW0603
    if _PARSER is None:
        _PARSER = cli.build_parser(include_staff=True)
    return _PARSER


def _base_argv(spec: CommandSpec) -> list[str]:
    return [spec.domain.value, *([spec.resource] if spec.resource else []), spec.shortcut]


def _values(spec: CommandSpec, workdir: Path, *, every_field: bool) -> dict[str, Any]:
    values = _synth_object(spec.input_schema, every_field=every_field)
    override = PROBE_INPUT.get(spec.schema_name)
    if isinstance(override, dict):
        values.update(override)
    sample = workdir / "probe.md"
    sample.write_text("---\ntitle: probe\n---\nprobe\n", encoding="utf-8")
    for key, value in list(values.items()):
        if isinstance(value, str) and (key.endswith("file") or key in ("path", "output")):
            values[key] = str(workdir / f"probe-{key}.md") if key == "output" else str(sample)
    return values


def _attempts(spec: CommandSpec, workdir: Path) -> list[list[str]]:
    base = _base_argv(spec)
    override = PROBE_INPUT.get(spec.schema_name)
    if isinstance(override, list):
        sample = workdir / "probe.md"
        sample.write_text("---\ntitle: probe\n---\nprobe\n", encoding="utf-8")
        argv = base + [str(sample) if token == "FILE" else token for token in override]
        return [argv + (["--yes"] if spec.requires_confirmation else [])]
    leaf = _leaf_parser(_parser(), base)
    attempts = []
    for every_field in (False, True):
        values = _values(spec, workdir, every_field=every_field)
        attempts += [base + ["--args-json", json.dumps(values)], base + _flag_argv(leaf, values)]
    if spec.requires_confirmation:
        attempts = [argv + ["--yes"] for argv in attempts]
    return attempts


def _probe(spec: CommandSpec) -> tuple[list[tuple[str, str]], str | None]:
    best: tuple[tuple[bool, int], list[tuple[str, str]], str | None] | None = None
    for attempt in range(12):
        _AGREEABLE[0] = attempt % 8 < 4
        _LIST_SHAPED[0] = attempt >= 8
        with tempfile.TemporaryDirectory() as tmp:
            workdir = Path(tmp)
            argvs = _attempts(spec, workdir)
            if attempt % 4 >= len(argvs):
                continue
            recorder = _Recorder()
            error: str | None = None
            with _probe_environment(recorder, workdir):
                try:
                    parsed = _parser().parse_args(argvs[attempt % 4])
                    asyncio.run(asyncio.wait_for(cli.dispatch(parsed), 10))
                except SystemExit as exc:
                    error = f"argparse: {exc}"
                except Exception as exc:  # noqa: BLE001 - a probe only records how far it got
                    error = f"{type(exc).__name__}: {str(exc)[:160]}"
            calls = list(dict.fromkeys(recorder.calls))
            score = (any(method != "GET" for method, _ in calls), len(calls))
            if best is None or score >= best[0]:
                best = (score, calls, error)
            if error is None and calls and (score[0] or spec.risk_level == "read"):
                break  # this attempt ran the whole command
    assert best is not None
    return best[1], best[2]


class _NoProcess(RuntimeError):
    pass


def _refuse_process(*_: Any, **__: Any) -> Any:
    raise _NoProcess("the route probe starts no process")


@contextlib.contextmanager
def _sealed() -> Iterator[None]:
    """No process starts (adb, the ADB relay) and home, config and caches are a temp dir, so
    the probe never touches the machine's real credentials, devices or files."""
    saved_env = dict(os.environ)
    saved = (subprocess.Popen, subprocess.run, asyncio.create_subprocess_exec)
    with tempfile.TemporaryDirectory() as home, open(os.devnull, "w") as devnull:  # noqa: PTH123
        os.environ.update(
            {
                "HOME": home,
                "XDG_CACHE_HOME": f"{home}/.cache",
                "XDG_CONFIG_HOME": f"{home}/.config",
                "XDG_DATA_HOME": f"{home}/.local/share",
                "MUSEONCLI_CONFIG": f"{home}/.museoncli/config.json",
                "MUSEONCLI_UPDATE_CHECK": "0",
            }
        )
        subprocess.Popen = _refuse_process  # type: ignore[assignment, misc]
        subprocess.run = _refuse_process  # type: ignore[assignment]
        asyncio.create_subprocess_exec = _refuse_process  # type: ignore[assignment]
        try:
            with contextlib.redirect_stderr(devnull):
                yield
        finally:
            subprocess.Popen, subprocess.run, asyncio.create_subprocess_exec = saved  # type: ignore[misc]
            os.environ.clear()
            os.environ.update(saved_env)


def build_routes() -> tuple[dict[str, Any], list[str]]:
    routes: dict[str, list[list[str]]] = {}
    incomplete: dict[str, str] = {}
    only = set(filter(None, os.environ.get("PROBE_ONLY", "").split(",")))
    with _sealed():
        for spec in sorted(command_specs(), key=lambda s: s.schema_name):
            if spec.transport != "agent_cli_api" or (only and spec.schema_name not in only):
                continue
            calls, _ = _probe(spec)
            routes[spec.schema_name] = [[method, path] for method, path in calls]
            if not calls:
                incomplete[spec.schema_name] = "no_call"
            elif spec.risk_level != "read" and all(method == "GET" for method, _ in calls):
                incomplete[spec.schema_name] = "reads_only"
    problems = []
    if not only:
        problems += [
            f"{name}: the probe no longer reaches its routes ({why}); give it input in "
            "PROBE_INPUT, or list it in KNOWN_INCOMPLETE"
            for name, why in sorted(incomplete.items())
            if name not in KNOWN_INCOMPLETE
        ]
        problems += [
            f"{name}: the probe now reaches its write; remove it from KNOWN_INCOMPLETE"
            for name in sorted(KNOWN_INCOMPLETE - set(incomplete))
        ]
    payload = {
        "package": "museoncli",
        "contract_revision": __version__,
        "routes": routes,
        "incomplete": incomplete,
    }
    return payload, problems


def render(payload: dict[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--check",
        action="store_true",
        help="Only check that the probe still reaches every command (CI).",
    )
    mode.add_argument("--output", type=Path, help="Write the route map here.")
    args = parser.parse_args()
    payload, problems = build_routes()
    if problems:
        print("command route probe:", file=sys.stderr)
        for line in problems:
            print(f"  {line}", file=sys.stderr)
        return 1
    if args.check:
        print(f"command route probe reaches {len(payload['routes'])} commands")
        return 0
    output = args.output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(render(payload), encoding="utf-8")
    print(f"wrote {output} ({len(payload['routes'])} commands)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
