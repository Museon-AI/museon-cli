"""Multi-tenant cloud-phone warmup, health checks, and ready-account failover CLI tests."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from museoncli.main import ConfirmationRequired
from tests.test_org_housekeeping_commands import Server, assert_organization_only, run

ROOT = "/api/v1/agent-cli/social-accounts"
ACCT_ID = "11111111-1111-4111-8111-111111111111"
DEV_ID = "22222222-2222-4222-8222-222222222222"
LEASE = "33333333-3333-4333-8333-333333333333"
TASK_ID = "pub-non-uuid-42"


def _json_resp(payload: dict[str, Any], status_code: int = 200):
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(status_code, json=payload)

    return handler


def test_warmup_plan_queue_and_record(monkeypatch) -> None:
    captured: list[tuple[str, str, Any]] = []

    def handle_post(request: httpx.Request) -> httpx.Response:
        captured.append((request.method, str(request.url), json.loads(request.content)))
        return httpx.Response(
            201,
            json={
                "recorded": 1,
                "deduplicated": 0,
                "run_ids": ["run-1"],
                "deduplicated_keys": [],
                "readiness": [],
            },
        )

    server = Server(
        {
            ("GET", f"{ROOT}/warmup/plan-queue"): _json_resp(
                {
                    "organization_id": "org-1",
                    "run_date": "2026-11-30",
                    "phone_count": 1,
                    "task_count": 1,
                    "skipped": {},
                    "phones": [{"set": 1, "provider_device_id": "gl-1", "tasks": []}],
                }
            ),
            ("POST", f"{ROOT}/warmup/runs"): handle_post,
        }
    )

    plan = run(
        monkeypatch,
        server,
        [
            "social-account",
            "warmup",
            "+plan-queue",
            "--platform",
            "instagram",
            "--niche-tag",
            "meshy",
        ],
    )
    assert plan["data"]["phone_count"] == 1

    rec = run(
        monkeypatch,
        server,
        [
            "social-account",
            "warmup",
            "+record",
            "--id",
            ACCT_ID,
            "--platform",
            "instagram",
            "--idempotency-key",
            "ig-day-1",
            "--status",
            "logged-out",
            "--mode",
            "zero-interaction",
            "--niche-tags",
            "meshy",
        ],
    )
    assert rec["data"]["recorded"] == 1
    assert captured[0][2]["runs"][0]["status"] == "logged_out"
    assert captured[0][2]["runs"][0]["mode"] == "zero_interaction"
    assert captured[0][2]["runs"][0]["pool_account_id"] == ACCT_ID
    assert_organization_only(server)


def test_warmup_bulk_record_jsonl(monkeypatch, tmp_path: Path) -> None:
    captured: list[dict[str, Any]] = []

    def handle_post(request: httpx.Request) -> httpx.Response:
        captured.append(json.loads(request.content))
        return httpx.Response(
            201,
            json={
                "recorded": 1,
                "deduplicated": 0,
                "run_ids": ["run-1"],
                "deduplicated_keys": [],
                "readiness": [],
            },
        )

    f = tmp_path / "runs.jsonl"
    f.write_text(
        json.dumps(
            {
                "pool_account_id": ACCT_ID,
                "platform": "youtube",
                "idempotency_key": "yt-1",
                "status": "completed",
                "identity_verified": True,
                "search_count": 3,
                "browse_count": 5,
            }
        )
        + "\n",
        encoding="utf-8",
    )
    server = Server({("POST", f"{ROOT}/warmup/runs"): handle_post})
    out = run(monkeypatch, server, ["social-account", "warmup", "+bulk-record", "--file", str(f)])
    assert out["data"]["recorded"] == 1
    assert len(captured[0]["runs"]) == 1
    assert captured[0]["runs"][0]["platform"] == "youtube"
    assert_organization_only(server)


def test_health_report_failure_and_ready_claim_confirm_release(monkeypatch) -> None:
    captured: list[tuple[str, dict[str, Any]]] = []

    def capture(path_tag: str, response_payload: dict[str, Any]):
        def handler(request: httpx.Request) -> httpx.Response:
            captured.append((path_tag, json.loads(request.content)))
            return httpx.Response(200, json=response_payload)

        return handler

    server = Server(
        {
            ("POST", f"{ROOT}/{ACCT_ID}/health/report-failure"): capture(
                "report-failure",
                {"check_id": "c1", "issue_opened": "verification_required", "readiness": {}},
            ),
            ("POST", f"{ROOT}/ready/claim"): capture(
                "claim",
                {
                    "claimed": True,
                    "idempotent_replay": False,
                    "dry_run": False,
                    "lease_token": LEASE,
                    "status": "claimed",
                    "account": {"pool_account_id": ACCT_ID},
                },
            ),
            ("POST", f"{ROOT}/ready/confirm"): capture(
                "confirm",
                {
                    "confirmed": True,
                    "idempotent_replay": False,
                    "lease_token": LEASE,
                    "pool_account_id": ACCT_ID,
                    "readiness_status": "in_use",
                },
            ),
            ("POST", f"{ROOT}/ready/release"): capture(
                "release",
                {
                    "released": True,
                    "idempotent_replay": False,
                    "lease_token": LEASE,
                    "pool_account_id": ACCT_ID,
                    "readiness_status": "quarantined",
                },
            ),
        }
    )

    out = run(
        monkeypatch,
        server,
        [
            "social-account",
            "health",
            "+report-failure",
            "--id",
            ACCT_ID,
            "--reason",
            "verification-required",
            "--for-task-id",
            TASK_ID,
        ],
    )
    assert out["data"]["issue_opened"] == "verification_required"
    assert captured[-1] == (
        "report-failure",
        {
            "reason": "verification_required",
            "detail": "",
            "source": "publish_skill",
            "task_id": TASK_ID,
        },
    )

    out = run(
        monkeypatch,
        server,
        [
            "social-account",
            "ready",
            "+claim",
            "--platform",
            "instagram",
            "--idempotency-key",
            "failover-42",
            "--for-task-id",
            TASK_ID,
            "--exclude-device-id",
            DEV_ID,
            "--niche-tag",
            "meshy",
        ],
    )
    assert out["data"]["claimed"] is True
    assert captured[-1][1]["exclude_device_id"] == DEV_ID

    out = run(
        monkeypatch,
        server,
        ["social-account", "ready", "+confirm", "--lease-token", LEASE, "--for-task-id", TASK_ID],
    )
    assert out["data"]["confirmed"] is True
    assert captured[-1][1]["lease_token"] == LEASE
    assert captured[-1][1]["task_id"] == TASK_ID

    out = run(
        monkeypatch,
        server,
        [
            "social-account",
            "ready",
            "+release",
            "--lease-token",
            LEASE,
            "--failure-reason",
            "logged-out",
        ],
    )
    assert out["data"]["released"] is True
    assert captured[-1][1]["failure_reason"] == "logged_out"
    assert_organization_only(server)


def test_warmup_bulk_record_accepts_account_id_and_legacy_pool_account_id(
    monkeypatch, tmp_path: Path
) -> None:
    captured: list[dict[str, Any]] = []

    def handle_post(request: httpx.Request) -> httpx.Response:
        captured.append(json.loads(request.content))
        return httpx.Response(
            201,
            json={
                "recorded": 2,
                "deduplicated": 0,
                "run_ids": ["run-1", "run-2"],
                "deduplicated_keys": [],
                "readiness": [],
            },
        )

    acct_2 = "44444444-4444-4444-8444-444444444444"
    f = tmp_path / "runs.jsonl"
    f.write_text(
        "\n".join(
            [
                json.dumps(
                    {
                        "account_id": ACCT_ID,
                        "platform": "instagram",
                        "idempotency_key": "ig-1",
                        "status": "completed",
                    }
                ),
                json.dumps(
                    {
                        "pool_account_id": acct_2,
                        "platform": "tiktok",
                        "idempotency_key": "tt-1",
                        "status": "completed",
                    }
                ),
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    server = Server({("POST", f"{ROOT}/warmup/runs"): handle_post})
    out = run(monkeypatch, server, ["social-account", "warmup", "+bulk-record", "--file", str(f)])
    assert out["data"]["recorded"] == 2
    assert [row["pool_account_id"] for row in captured[0]["runs"]] == [ACCT_ID, acct_2]
    assert_organization_only(server)


def test_handover_preview_and_commit_flow(monkeypatch) -> None:
    target_org = "55555555-5555-4555-8555-555555555555"
    captured: list[tuple[str, dict[str, Any]]] = []

    def capture(path_tag: str, response_payload: dict[str, Any]):
        def handler(request: httpx.Request) -> httpx.Response:
            captured.append((path_tag, json.loads(request.content)))
            return httpx.Response(200, json=response_payload)

        return handler

    server = Server(
        {
            ("POST", f"{ROOT}/handover/preview"): capture(
                "preview",
                {
                    "target_organization_id": target_org,
                    "target_organization_name": "Customer Org",
                    "preview_token": "pool-account-handover-preview:abc123",
                    "can_commit": True,
                    "transfer_count": 1,
                    "skipped_count": 0,
                    "accounts": [],
                    "impact": {
                        "managed_operations_to_stop": 0,
                        "publish_schedules_to_cancel": 0,
                        "manual_publish_tasks_to_cancel": 0,
                        "nurture_accounts_to_stop": 0,
                        "active_failover_leases_to_release": 0,
                    },
                    "blockers": [],
                    "live_enrollments": [],
                },
            ),
            ("POST", f"{ROOT}/handover/commit"): capture(
                "commit",
                {
                    "target_organization_id": target_org,
                    "target_organization_name": "Customer Org",
                    "transferred_count": 1,
                    "skipped_count": 0,
                    "stopped_operations": 0,
                    "cancelled_schedules": 0,
                    "released_failover_leases": 0,
                    "migrated_warmup_runs": 3,
                    "migrated_health_checks": 1,
                    "carry_warmup_readiness": False,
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
            "--to-organization-id",
            target_org,
            "--account-id",
            ACCT_ID,
        ],
    )
    assert preview["data"]["can_commit"] is True
    assert captured[-1] == (
        "preview",
        {"target_organization_id": target_org, "account_ids": [ACCT_ID]},
    )

    # Without --yes, commit raises ConfirmationRequired and does not call server.
    before_calls = len(captured)
    with pytest.raises(ConfirmationRequired):
        run(
            monkeypatch,
            server,
            [
                "social-account",
                "handover",
                "+commit",
                "--to-organization-id",
                target_org,
                "--preview-token",
                "pool-account-handover-preview:abc123",
                "--account-id",
                ACCT_ID,
            ],
        )
    assert len(captured) == before_calls

    # --dry-run validates locally without calling server.
    dry = run(
        monkeypatch,
        server,
        [
            "social-account",
            "handover",
            "+commit",
            "--to-organization-id",
            target_org,
            "--preview-token",
            "pool-account-handover-preview:abc123",
            "--account-id",
            ACCT_ID,
            "--dry-run",
        ],
    )
    assert dry["data"]["dry_run"] is True
    assert len(captured) == before_calls

    # --yes commits and forwards --no-carry-warmup-readiness cleanly.
    committed = run(
        monkeypatch,
        server,
        [
            "social-account",
            "handover",
            "+commit",
            "--to-organization-id",
            target_org,
            "--preview-token",
            "pool-account-handover-preview:abc123",
            "--account-id",
            ACCT_ID,
            "--no-carry-warmup-readiness",
            "--yes",
        ],
    )
    assert committed["data"]["transferred_count"] == 1
    assert captured[-1] == (
        "commit",
        {
            "target_organization_id": target_org,
            "account_ids": [ACCT_ID],
            "preview_token": "pool-account-handover-preview:abc123",
            "carry_warmup_readiness": False,
        },
    )
    assert_organization_only(server)


def test_ready_record_swap_history_and_supply_summary(monkeypatch) -> None:
    new_acct = "44444444-4444-4444-8444-444444444444"
    captured: list[tuple[str, Any]] = []

    def handle_record_swap(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        captured.append(("record-swap", body))
        return httpx.Response(
            200,
            json={
                "recorded": True,
                "idempotent_replay": False,
                "dry_run": body["dry_run"],
                "event_id": "evt-1",
                "from_account_id": body["from_account_id"],
                "from_username": "old_ig",
                "to_account_id": body["to_account_id"],
                "to_username": "new_ig",
                "platform": body["platform"],
                "reason": body["reason"],
                "detail": body["detail"],
                "task_id": body.get("for_task_id"),
                "status": "confirmed",
                "from_failure_reported": body["report_from_failure"],
                "created_at": "2026-12-01T06:00:00+00:00",
            },
        )

    def handle_history(request: httpx.Request) -> httpx.Response:
        captured.append(("history", dict(request.url.params)))
        return httpx.Response(
            200,
            json={
                "organization_id": "org-1",
                "items": [
                    {
                        "id": "evt-1",
                        "platform": "instagram",
                        "status": "confirmed",
                        "from_account_id": ACCT_ID,
                        "from_username": "old_ig",
                        "to_account_id": new_acct,
                        "to_username": "new_ig",
                        "reason": "shadowban",
                        "detail": "2 days < 10 views",
                        "task_id": "EN-01",
                        "idempotency_key": "swap-1",
                    }
                ],
                "total": 1,
                "page": 1,
                "page_size": 50,
                "has_more": False,
            },
        )

    def handle_supply(request: httpx.Request) -> httpx.Response:
        captured.append(("supply-summary", dict(request.url.params)))
        return httpx.Response(
            200,
            json={
                "organization_id": "org-1",
                "date": "2026-12-01",
                "timezone": "Asia/Shanghai",
                "window_days": 7,
                "recent_batches": [{"id": "b1", "name": "Batch Nov30"}],
                "totals": {
                    "added_today": 3,
                    "consumed_today": 1,
                    "net_today": 2,
                    "consumed_window": 4,
                    "forecast_next_7d": 5,
                    "recent_batches_available": 10,
                    "gap_next_7d": 0,
                },
                "by_platform": [],
            },
        )

    server = Server(
        {
            ("POST", f"{ROOT}/ready/record-swap"): handle_record_swap,
            ("GET", f"{ROOT}/ready/history"): handle_history,
            ("GET", f"{ROOT}/ready/supply-summary"): handle_supply,
        }
    )

    swap_res = run(
        monkeypatch,
        server,
        [
            "social-account",
            "ready",
            "+record-swap",
            "--from-account-id",
            ACCT_ID,
            "--to-account-id",
            new_acct,
            "--platform",
            "instagram",
            "--reason",
            "shadowban",
            "--idempotency-key",
            "swap-1",
            "--for-task-id",
            "EN-01",
            "--detail",
            "2 days < 10 views",
            "--no-report-from-failure",
        ],
    )
    assert swap_res["data"]["recorded"] is True
    assert captured[0] == (
        "record-swap",
        {
            "from_account_id": ACCT_ID,
            "to_account_id": new_acct,
            "platform": "instagram",
            "reason": "shadowban",
            "idempotency_key": "swap-1",
            "detail": "2 days < 10 views",
            "for_task_id": "EN-01",
            "report_from_failure": False,
            "dry_run": False,
        },
    )

    hist_res = run(
        monkeypatch,
        server,
        [
            "social-account",
            "ready",
            "+history",
            "--platform",
            "instagram",
            "--status",
            "confirmed",
        ],
    )
    assert hist_res["data"]["total"] == 1
    assert captured[1][0] == "history"
    assert captured[1][1]["platform"] == "instagram"
    assert captured[1][1]["status"] == "confirmed"

    sup_res = run(
        monkeypatch,
        server,
        [
            "social-account",
            "ready",
            "+supply-summary",
            "--days",
            "7",
            "--recent-batches",
            "2",
            "--candidate-limit",
            "5",
        ],
    )
    assert sup_res["data"]["totals"]["forecast_next_7d"] == 5
    assert captured[2][0] == "supply-summary"
    assert captured[2][1]["recent_batches"] == "2"
    assert captured[2][1]["candidate_limit"] == "5"
    assert_organization_only(server)
