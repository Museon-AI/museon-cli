"""Multi-tenant cloud-phone warmup, health checks, and ready-account failover CLI tests."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx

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
