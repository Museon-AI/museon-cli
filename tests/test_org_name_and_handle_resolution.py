"""Tests for global --org name resolution and handle-first social-account commands."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from tests.test_org_housekeeping_commands import Server, run

ORG_OFFICIAL = "4fb834a5-3237-4bae-9c62-b60cb4c43d46"
ORG_FUREVER = "3e313730-0e71-4e33-9820-10cf9389c29e"
ACCT_IG = "11111111-1111-4111-8111-111111111111"
ACCT_YT = "22222222-2222-4222-8222-222222222222"


def _whoami_response(orgs: list[dict[str, Any]]) -> Any:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "success": True,
                "data": {
                    "user": {"id": "u-1", "email": "staff@museon.ai", "is_staff": True},
                    "organizations": orgs,
                    "default_organization_id": orgs[0]["id"] if orgs else None,
                },
            },
        )

    return handler


def test_global_org_flag_resolves_org_name_case_insensitively(monkeypatch) -> None:
    seen_headers: list[str | None] = []

    def handle_summary(request: httpx.Request) -> httpx.Response:
        seen_headers.append(request.headers.get("X-Organization-Id"))
        return httpx.Response(
            200,
            json={
                "organization_id": ORG_FUREVER,
                "platform": None,
                "readiness_counts": {},
                "health_counts": {},
                "last_7d_run_counts": {},
            },
        )

    server = Server(
        {
            ("GET", "/api/v1/agent-cli/whoami"): _whoami_response(
                [
                    {"id": ORG_OFFICIAL, "name": "MuseOn Official"},
                    {"id": ORG_FUREVER, "name": "Fureverdock"},
                ]
            ),
            ("GET", "/api/v1/agent-cli/social-accounts/warmup/summary"): handle_summary,
        }
    )

    out = run(
        monkeypatch,
        server,
        ["social-account", "warmup", "+summary", "--org", "fureverdock"],
    )
    assert seen_headers == [ORG_FUREVER]
    assert out["organization"] == {"id": ORG_FUREVER, "name": "Fureverdock"}


def test_global_org_flag_rejects_ambiguous_or_missing_names(monkeypatch) -> None:
    server = Server(
        {
            ("GET", "/api/v1/agent-cli/whoami"): _whoami_response(
                [
                    {"id": ORG_OFFICIAL, "name": "Acme"},
                    {"id": ORG_FUREVER, "name": "Acme"},
                ]
            ),
        }
    )

    with pytest.raises(RuntimeError, match="conflict: 2 organizations match"):
        run(monkeypatch, server, ["social-account", "warmup", "+summary", "--org", "Acme"])

    with pytest.raises(RuntimeError, match="not_found: organization 'GhostOrg'"):
        run(monkeypatch, server, ["social-account", "warmup", "+summary", "--org", "GhostOrg"])

    with pytest.raises(ValueError, match="either --org or --organization-id"):
        run(
            monkeypatch,
            server,
            [
                "social-account",
                "warmup",
                "+summary",
                "--org",
                "Acme",
                "--organization-id",
                ORG_FUREVER,
            ],
        )


def test_social_account_get_and_health_get_by_handle(monkeypatch) -> None:
    seen_paths: list[str] = []

    def handle_lookup(request: httpx.Request) -> httpx.Response:
        assert request.url.params.get("platform") == "instagram"
        assert request.url.params.get_list("search_terms") == ["wren.designer"]
        return httpx.Response(
            200,
            json={
                "success": True,
                "data": {
                    "items": [
                        {"id": ACCT_IG, "platform": "instagram", "username": "wren.designer"},
                        {"id": ACCT_YT, "platform": "instagram", "username": "wren.designer.alt"},
                    ],
                    "total": 2,
                },
            },
        )

    def handle_get(request: httpx.Request) -> httpx.Response:
        seen_paths.append(request.url.path)
        return httpx.Response(200, json={"success": True, "data": {"id": ACCT_IG}})

    def handle_health(request: httpx.Request) -> httpx.Response:
        seen_paths.append(request.url.path)
        return httpx.Response(
            200,
            json={"readiness": {"pool_account_id": ACCT_IG, "readiness_status": "warming"}},
        )

    server = Server(
        {
            ("GET", "/api/v1/agent-cli/social-accounts"): handle_lookup,
            ("GET", f"/api/v1/agent-cli/social-accounts/{ACCT_IG}"): handle_get,
            ("GET", f"/api/v1/agent-cli/social-accounts/{ACCT_IG}/health"): handle_health,
        }
    )

    got = run(monkeypatch, server, ["social-account", "+get", "--account", "ig:@Wren.Designer"])
    assert got["data"]["id"] == ACCT_IG

    health = run(
        monkeypatch,
        server,
        [
            "social-account",
            "health",
            "+get",
            "--platform",
            "instagram",
            "--handle",
            "@wren.designer",
        ],
    )
    assert health["data"]["readiness"]["readiness_status"] == "warming"
    assert seen_paths == [
        f"/api/v1/agent-cli/social-accounts/{ACCT_IG}",
        f"/api/v1/agent-cli/social-accounts/{ACCT_IG}/health",
    ]


def test_warmup_record_and_bulk_record_by_handle(monkeypatch, tmp_path: Path) -> None:
    posted: list[dict[str, Any]] = []

    def handle_lookup(request: httpx.Request) -> httpx.Response:
        plat = request.url.params.get("platform")
        if plat == "instagram":
            items = [{"id": ACCT_IG, "platform": "instagram", "username": "wren.designer"}]
        else:
            items = [{"id": ACCT_YT, "platform": "youtube", "username": "maker_yt"}]
        return httpx.Response(200, json={"success": True, "data": {"items": items, "total": 1}})

    def handle_post(request: httpx.Request) -> httpx.Response:
        posted.append(json.loads(request.content))
        return httpx.Response(
            201,
            json={
                "recorded": len(posted[-1]["runs"]),
                "deduplicated": 0,
                "run_ids": [],
                "deduplicated_keys": [],
                "readiness": [],
            },
        )

    server = Server(
        {
            ("GET", "/api/v1/agent-cli/social-accounts"): handle_lookup,
            ("POST", "/api/v1/agent-cli/social-accounts/warmup/runs"): handle_post,
        }
    )

    rec = run(
        monkeypatch,
        server,
        [
            "social-account",
            "warmup",
            "+record",
            "--account",
            "ig:@wren.designer",
            "--idempotency-key",
            "ig-day-1",
            "--status",
            "completed",
        ],
    )
    assert rec["data"]["recorded"] == 1
    assert posted[-1]["runs"][0]["pool_account_id"] == ACCT_IG
    assert posted[-1]["runs"][0]["platform"] == "instagram"

    batch_file = tmp_path / "handles.jsonl"
    batch_file.write_text(
        "\n".join(
            [
                json.dumps(
                    {
                        "account": "ig:@wren.designer",
                        "idempotency_key": "b-1",
                        "status": "completed",
                    }
                ),
                json.dumps(
                    {
                        "platform": "yt",
                        "handle": "@maker_yt",
                        "idempotency_key": "b-2",
                        "status": "completed",
                    }
                ),
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    bulk = run(
        monkeypatch,
        server,
        ["social-account", "warmup", "+bulk-record", "--file", str(batch_file)],
    )
    assert bulk["data"]["recorded"] == 2
    assert [row["pool_account_id"] for row in posted[-1]["runs"]] == [ACCT_IG, ACCT_YT]


def test_handover_preview_and_commit_by_org_name_and_handle(monkeypatch) -> None:
    captured: list[tuple[str, dict[str, Any]]] = []

    def capture(tag: str, resp: dict[str, Any]):
        def handler(request: httpx.Request) -> httpx.Response:
            captured.append((tag, json.loads(request.content)))
            return httpx.Response(200, json=resp)

        return handler

    server = Server(
        {
            ("POST", "/api/v1/agent-cli/social-accounts/handover/preview"): capture(
                "preview",
                {
                    "target_organization_id": ORG_FUREVER,
                    "target_organization_name": "Fureverdock",
                    "preview_token": "tok-123",
                    "can_commit": True,
                    "transfer_count": 2,
                    "already_in_target_count": 0,
                    "account_count": 2,
                    "accounts": [],
                    "blockers": [],
                    "live_enrollments": [],
                    "impact": {
                        "managed_operations_to_stop": 0,
                        "publish_schedules_to_cancel": 0,
                        "manual_publish_tasks_to_cancel": 0,
                        "nurture_accounts_to_stop": 0,
                        "active_failover_leases_to_release": 0,
                    },
                },
            ),
            ("POST", "/api/v1/agent-cli/social-accounts/handover/commit"): capture(
                "commit",
                {
                    "target_organization_id": ORG_FUREVER,
                    "target_organization_name": "Fureverdock",
                    "transferred_count": 2,
                    "already_in_target_count": 0,
                    "account_count": 2,
                    "carry_warmup_readiness": True,
                    "released_failover_leases": 0,
                    "migrated_warmup_runs": 2,
                    "migrated_health_checks": 1,
                    "impact": {
                        "managed_operations_stopped": 0,
                        "publish_schedules_cancelled": 0,
                        "manual_publish_tasks_cancelled": 0,
                        "nurture_accounts_stopped": 0,
                    },
                    "readiness": [],
                },
            ),
        }
    )

    preview = run(
        monkeypatch,
        server,
        [
            "social-account",
            "handover",
            "+preview",
            "--to-org",
            "Fureverdock",
            "--account",
            "ig:@wren.designer",
            "--platform",
            "yt",
            "--handle",
            "@maker_yt",
        ],
    )
    assert preview["data"]["can_commit"] is True
    assert captured[-1] == (
        "preview",
        {
            "target_organization_name": "Fureverdock",
            "accounts": [
                {"platform": "instagram", "handle": "wren.designer"},
                {"platform": "youtube", "handle": "maker_yt"},
            ],
        },
    )
    assert "--to-org" in preview["next_steps"][0]
    assert "--account instagram:@wren.designer" in preview["next_steps"][0]

    committed = run(
        monkeypatch,
        server,
        [
            "social-account",
            "handover",
            "+commit",
            "--to-org",
            "Fureverdock",
            "--preview-token",
            "tok-123",
            "--account",
            "ig:@wren.designer",
            "--yes",
        ],
    )
    assert committed["data"]["transferred_count"] == 2
    assert captured[-1] == (
        "commit",
        {
            "target_organization_name": "Fureverdock",
            "accounts": [{"platform": "instagram", "handle": "wren.designer"}],
            "preview_token": "tok-123",
            "carry_warmup_readiness": True,
        },
    )
    assert '--org "Fureverdock"' in committed["next_steps"][0]


def test_folder_commands_and_handover_optional_folder(monkeypatch) -> None:
    captured: list[tuple[str, Any]] = []

    def handle_list(_request: httpx.Request) -> httpx.Response:
        captured.append(("list", None))
        return httpx.Response(
            200,
            json={
                "items": [],
                "live_items": [{"id": "live:shared", "name": "Shared", "kind": "live_section", "count": 1}],
                "totals": {"all": 1, "owned": 1, "claimed": 0, "unclaimed": 1, "unknown": 0},
                "scope": "all_accounts",
            },
        )

    def handle_create(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        captured.append(("create", body))
        return httpx.Response(201, json={"id": "folder:abc", **body})

    def handle_assign(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        captured.append(("assign", body))
        return httpx.Response(200, json={"updated_count": 1, "group_id": "folder:abc"})

    def handle_commit(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        captured.append(("commit", body))
        return httpx.Response(
            200,
            json={
                "target_organization_id": "70000000-0000-4000-8000-000000000002",
                "target_organization_name": "Fureverdock",
                "transferred_count": 1,
                "folder": {"updated_count": 1, "group_id": "folder:abc"},
            },
        )

    server = Server(
        {
            ("GET", "/api/v1/agent-cli/social-accounts/folders"): handle_list,
            ("POST", "/api/v1/agent-cli/social-accounts/folders"): handle_create,
            ("POST", "/api/v1/agent-cli/social-accounts/folders/assign"): handle_assign,
            ("POST", "/api/v1/agent-cli/social-accounts/handover/commit"): handle_commit,
        }
    )

    listed = run(monkeypatch, server, ["social-account", "folder", "+list"])
    assert listed["data"]["live_items"][0]["id"] == "live:shared"

    created = run(
        monkeypatch,
        server,
        ["social-account", "folder", "+create", "--kind", "business-type", "--name", "Sales"],
    )
    assert created["data"]["id"] == "folder:abc"
    assert captured[-1] == ("create", {"name": "Sales", "kind": "business_type"})

    assigned = run(
        monkeypatch,
        server,
        [
            "social-account",
            "folder",
            "+assign",
            "--account",
            "ig:@wren.designer",
            "--folder",
            "Sales / Fureverdock / Batch 1",
        ],
    )
    assert assigned["data"]["updated_count"] == 1
    assert captured[-1] == (
        "assign",
        {
            "account_ids": [],
            "accounts": [{"platform": "instagram", "handle": "wren.designer"}],
            "clear": False,
            "folder": "Sales / Fureverdock / Batch 1",
        },
    )

    committed = run(
        monkeypatch,
        server,
        [
            "social-account",
            "handover",
            "+commit",
            "--to-org",
            "Fureverdock",
            "--preview-token",
            "tok-123",
            "--account",
            "ig:@wren.designer",
            "--folder",
            "Sales / Fureverdock / Batch 1",
            "--yes",
        ],
    )
    assert committed["data"]["folder"]["updated_count"] == 1
    assert captured[-1][1]["folder"] == "Sales / Fureverdock / Batch 1"
