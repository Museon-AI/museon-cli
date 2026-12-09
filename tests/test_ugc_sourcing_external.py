"""Tests for staff-only external creator sourcing commands (`ugc sourcing +external-*`)."""

from __future__ import annotations

import asyncio
import json

import httpx
import pytest

import museoncli.main as cli
from museoncli.config import AuthState, Config, OrganizationState

ORG = "4fb834a5-3237-4bae-9c62-b60cb4c43d46"
CLIENT = httpx.AsyncClient


@pytest.fixture
def server(monkeypatch):
    requests: list[httpx.Request] = []
    monkeypatch.setattr(
        cli,
        "load_config",
        lambda: Config(
            api_base_url="https://api.example.test/api/v1",
            organization=OrganizationState(id=ORG, name="MuseOn Official"),
            auth=AuthState(api_key="test-staff-key"),
        ),
    )

    def handle(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        path = request.url.path
        if path.endswith("/summary"):
            return httpx.Response(200, json={"video_count": 100, "creator_count": 40})
        if path.endswith("/creators/top-videos"):
            return httpx.Response(
                200, json={"items": [{"creator_username": "rinar.creates", "videos": []}]}
            )
        if path.endswith("/notes"):
            return httpx.Response(200, json={"items": [{"id": "n1", "body": "great fit"}]})
        if path.endswith("/intake/creators"):
            return httpx.Response(
                200,
                json={
                    "entries": [
                        {
                            "input": "rinar.creates",
                            "status": "submitted",
                            "key": "rinar.creates",
                            "run_id": "run-1",
                        }
                    ],
                    "run_ids": ["run-1"],
                },
            )
        if path.endswith("/intake/runs"):
            return httpx.Response(
                200, json={"items": [{"id": "run-1", "kind": "creator", "phase": "queued"}]}
            )
        return httpx.Response(200, json={"items": [], "total": 0, "page": 1, "page_size": 50})

    monkeypatch.setattr(
        cli.httpx, "AsyncClient", lambda **kw: CLIENT(**kw, transport=httpx.MockTransport(handle))
    )
    return requests


def _run(*argv: str) -> dict:
    return asyncio.run(cli.dispatch(cli.build_parser().parse_args(list(argv))))


def _qs(request: httpx.Request) -> dict[str, list[str]]:
    params: dict[str, list[str]] = {}
    for key, value in request.url.params.multi_items():
        params.setdefault(key, []).append(value)
    return params


def test_external_summary_and_runs_routes(server) -> None:
    res = _run("ugc", "sourcing", "+external-summary", "--timezone", "Asia/Tokyo")
    assert res["data"]["creator_count"] == 40
    assert server[0].url.path == "/api/v2/social-hook-library/summary"
    assert _qs(server[0]) == {"timezone": ["Asia/Tokyo"]}

    runs = _run("ugc", "sourcing", "+external-runs")
    assert runs["data"]["items"][0]["id"] == "run-1"
    assert server[1].url.path == "/api/v2/social-hook-library/intake/runs"


def test_external_list_wires_filters_and_org_notes(server) -> None:
    res = _run(
        "ugc",
        "sourcing",
        "+external-list",
        "--search",
        "AI",
        "--recommendation",
        "not-recommended",
        "--language",
        "ja",
        "--archetype",
        "talking_head",
        "--published-from",
        "2026-11-01",
        "--published-to",
        "2026-12-01",
        "--timezone",
        "Asia/Tokyo",
        "--min-avg-plays",
        "2000",
        "--max-avg-plays",
        "50000",
        "--min-followers",
        "1000",
        "--max-followers",
        "80000",
        "--min-recommended",
        "1",
        "--brand",
        "renoise",
        "--sort",
        "plays",
        "--page",
        "2",
        "--page-size",
        "20",
    )
    assert res["data"]["total"] == 0
    req = server[0]
    assert req.url.path == "/api/v2/social-hook-library/creators"
    assert _qs(req) == {
        "q": ["AI"],
        "recommendation": ["not_recommended"],
        "language": ["ja"],
        "archetype": ["talking_head"],
        "published_from": ["2026-11-01"],
        "published_to": ["2026-12-01"],
        "timezone": ["Asia/Tokyo"],
        "sort": ["plays"],
        "min_avg_plays": ["2000"],
        "max_avg_plays": ["50000"],
        "min_followers": ["1000"],
        "max_followers": ["80000"],
        "min_recommended": ["1"],
        "brand": ["renoise"],
        "organization_id": [ORG],
        "page": ["2"],
        "page_size": ["20"],
    }


def test_external_list_no_include_notes_omits_organization_id(server) -> None:
    _run("ugc", "sourcing", "+external-list", "--no-include-notes")
    assert "organization_id" not in _qs(server[0])


def test_external_top_videos_videos_and_notes_strip_at_sign(server) -> None:
    _run(
        "ugc",
        "sourcing",
        "+external-top-videos",
        "--creator",
        "@rinar.creates",
        "--creator",
        "anricoben",
        "--per-creator",
        "3",
    )
    assert server[0].url.path == "/api/v2/social-hook-library/creators/top-videos"
    assert _qs(server[0]) == {
        "creators": ["rinar.creates", "anricoben"],
        "per_creator": ["3"],
        "organization_id": [ORG],
    }

    _run(
        "ugc",
        "sourcing",
        "+external-videos",
        "--creator",
        "@rinar.creates",
        "--brand-key",
        "renoise",
        "--mine",
        "--sort",
        "score",
        "--page",
        "1",
        "--page-size",
        "12",
    )
    assert server[1].url.path == "/api/v2/social-hook-library/videos"
    assert _qs(server[1]) == {
        "creator": ["rinar.creates"],
        "mine": ["true"],
        "brand_key": ["renoise"],
        "sort": ["score"],
        "page": ["1"],
        "page_size": ["12"],
    }

    _run("ugc", "sourcing", "+external-notes", "--creator", "@rinar.creates")
    assert server[2].url.path == "/api/v2/social-hook-library/creators/rinar.creates/notes"
    assert _qs(server[2]) == {"organization_id": [ORG]}


def test_external_add_dry_run_and_commit(server) -> None:
    preview = _run(
        "ugc",
        "sourcing",
        "+external-add",
        "--creator",
        "rinar.creates",
        "--creator",
        "https://www.instagram.com/anricoben/",
        "--videos-per-creator",
        "4",
        "--request-key",
        "req-key-0001",
        "--dry-run",
    )
    assert preview["data"]["dry_run"] is True
    assert preview["data"]["arguments"]["videos_per_creator"] == 4
    assert server == []

    committed = _run(
        "ugc",
        "sourcing",
        "+external-add",
        "--creator",
        "rinar.creates",
        "--videos-per-creator",
        "3",
        "--request-key",
        "req-key-0002",
    )
    assert committed["data"]["run_ids"] == ["run-1"]
    assert len(server) == 1
    assert server[0].method == "POST"
    assert server[0].url.path == "/api/v2/social-hook-library/intake/creators"
    assert json.loads(server[0].content) == {
        "creators": ["rinar.creates"],
        "videos_per_creator": 3,
        "request_key": "req-key-0002",
    }


@pytest.mark.parametrize(
    "argv",
    [
        ["ugc", "sourcing", "+external-list", "--min-avg-plays", "5000", "--max-avg-plays", "1000"],
        ["ugc", "sourcing", "+external-list", "--min-followers", "5000", "--max-followers", "1000"],
        [
            "ugc",
            "sourcing",
            "+external-list",
            "--published-from",
            "2026-12-10",
            "--published-to",
            "2026-12-01",
        ],
        ["ugc", "sourcing", "+external-videos", "--brand-key", "INVALID_KEY"],
        ["ugc", "sourcing", "+external-add", "--creator", "a", "--request-key", "short"],
    ],
)
def test_external_validation_refuses_bad_input_locally(server, argv) -> None:
    with pytest.raises((ValueError, SystemExit)):
        _run(*argv)
    assert server == []
