"""Registration sets: the to-do list, one set by Gmail, recording results, batches and reasons.

Every command runs through the real dispatch and HTTP layer against a mock server, so the
assertions see the exact request: reason names and the newest batch are looked up, a set is
named by its Gmail, and the server's outcome words become done / stuck / given-up.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from tests.test_org_housekeeping_commands import Server, run

ROOT = "/api/v1/agent-cli/pool-accounts/registration"
BATCH = "11111111-1111-4111-8111-111111111111"
OLD_BATCH = "22222222-2222-4222-8222-222222222222"
PHONE_REASON = "7a1f0c52-0002-4c6e-9a51-2f4b1c000002"
CAPTCHA = "7a1f0c52-0001-4c6e-9a51-2f4b1c000001"
RETIRED = "7a1f0c52-0009-4c6e-9a51-2f4b1c000009"
REASONS = [
    {
        "id": CAPTCHA,
        "name": "需要人工过验证",
        "description": "人工过",
        "tone": "danger",
        "sort_order": 10,
        "archived": False,
    },
    {
        "id": PHONE_REASON,
        "name": "要求绑定手机号",
        "description": "有号码再处理",
        "tone": "danger",
        "sort_order": 20,
        "archived": False,
    },
    {
        "id": RETIRED,
        "name": "旧原因",
        "description": "",
        "tone": "neutral",
        "sort_order": 90,
        "archived": True,
    },
]
BATCHES = [
    {
        "id": BATCH,
        "name": "2026-11-28",
        "source": "飞书",
        "created_at": "2026-11-29T00:00:00Z",
        "member_count": 2,
    },
    {
        "id": OLD_BATCH,
        "name": "older",
        "source": "",
        "created_at": "2026-11-01T00:00:00Z",
        "member_count": 1,
    },
]
DEVICE = {
    "id": "d",
    "name": "3247 未分组",
    "serial_no": "3247",
    "status": "offline",
    "proxy_server": "96.62.57.194",
    "proxy_health": None,
}
STUCK_SET = {
    "identity_id": "33333333-3333-4333-8333-333333333333",
    "email": "teresa@gmail.com",
    "position": 1,
    "status": "blocked",
    "blocked_step": "tiktok",
    "blocked_group_id": PHONE_REASON,
    "device": DEVICE,
    "cells": {
        "gmail": {
            "outcome": "success",
            "failure_group_id": None,
            "detail": "",
            "attempted_at": "2026-11-28T04:00:00Z",
            "account": None,
        },
        "youtube": {
            "outcome": "success",
            "failure_group_id": None,
            "detail": "",
            "attempted_at": None,
            "account": {"id": "a1", "username": "Casey"},
        },
        "tiktok": {
            "outcome": "failed",
            "failure_group_id": PHONE_REASON,
            "detail": "phone",
            "attempted_at": "2026-11-28T04:00:00Z",
            "account": None,
        },
    },
}


def _sets(request: httpx.Request) -> httpx.Response:
    return httpx.Response(200, json={"items": [STUCK_SET], "total": 1, "page": 1, "page_size": 50})


def _server(extra: dict[tuple[str, str], Any] | None = None) -> Server:
    return Server(
        {
            ("GET", f"{ROOT}/batches"): BATCHES,
            ("GET", f"{ROOT}/failure-groups"): REASONS,
            ("GET", f"{ROOT}/batches/{BATCH}/sets"): _sets,
            **(extra or {}),
        }
    )


def _body(server: Server, path: str) -> dict[str, Any]:
    request = next(r for r in server.requests if r.url.path == path and r.method != "GET")
    return json.loads(request.content)


def test_list_is_the_newest_batch_to_do_list_in_plain_words(monkeypatch) -> None:
    server = _server()
    result = run(monkeypatch, server, ["social-account", "registration", "+list"])
    assert "data" in result, result
    sets_request = next(r for r in server.requests if r.url.path.endswith("/sets"))
    assert sets_request.url.params.get_list("status") == ["blocked", "in_progress", "not_started"]
    row = result["data"]["items"][0]
    assert result["data"]["batch"]["name"] == "2026-11-28"
    assert row["gmail"] == "teresa@gmail.com" and row["next"] == "tiktok: 要求绑定手机号"
    assert row["phone"] == {
        "name": "3247 未分组",
        "status": "offline",
        "ip": "96.62.57.194",
        "ip_health": None,
    }
    assert row["steps"]["tiktok"] == {
        "state": "stuck",
        "at": "2026-11-28T04:00:00Z",
        "reason": "要求绑定手机号",
        "note": "phone",
    }
    assert row["steps"]["youtube"]["account"] == {"id": "a1", "username": "Casey"}
    assert row["steps"]["instagram"] == {"state": "not-started"}


def test_list_narrows_to_one_reason_by_name_and_refuses_unknown_names(monkeypatch) -> None:
    server = _server()
    result = run(
        monkeypatch,
        server,
        [
            "social-account",
            "registration",
            "+list",
            "--stuck-on",
            "要求绑定手机号",
            "--include-finished",
        ],
    )
    assert "data" in result, result
    sets_request = next(r for r in server.requests if r.url.path.endswith("/sets"))
    assert sets_request.url.params["failure_group_id"] == PHONE_REASON
    assert "status" not in sets_request.url.params

    with pytest.raises(LookupError, match="not_found: .*要求绑定手机号"):
        run(
            monkeypatch,
            _server(),
            ["social-account", "registration", "+list", "--stuck-on", "封号"],
        )


def test_mark_stuck_names_the_set_by_gmail_and_the_reason_by_name(monkeypatch) -> None:
    server = _server({("POST", f"{ROOT}/attempts"): {"recorded": 1}})
    result = run(
        monkeypatch,
        server,
        [
            "social-account",
            "registration",
            "+mark-stuck",
            "--gmail",
            "Teresa@gmail.com",
            "--step",
            "tiktok",
            "--reason",
            "要求绑定手机号",
            "--note",
            "asked for a phone",
        ],
    )
    assert "data" in result, result
    assert _body(server, f"{ROOT}/attempts") == {
        "attempts": [
            {
                "email": "Teresa@gmail.com",
                "step": "tiktok",
                "outcome": "failed",
                "detail": "asked for a phone",
                "failure_group_id": PHONE_REASON,
            }
        ],
        "source": "staff",
    }
    with pytest.raises(LookupError, match="no active reason"):
        run(
            monkeypatch,
            _server(),
            [
                "social-account",
                "registration",
                "+mark-stuck",
                "--gmail",
                "t@gmail.com",
                "--step",
                "tiktok",
                "--reason",
                "旧原因",
            ],
        )


def test_give_up_dry_run_sends_nothing(monkeypatch) -> None:
    server = _server()
    result = run(
        monkeypatch,
        server,
        [
            "social-account",
            "registration",
            "+give-up",
            "--gmail",
            "t@gmail.com",
            "--step",
            "tiktok",
            "--dry-run",
        ],
    )
    assert "data" in result, result
    assert server.requests == []


def test_bulk_record_reads_a_file_and_rejects_a_bad_row_before_any_request(
    monkeypatch, tmp_path: Path
) -> None:
    good = tmp_path / "results.jsonl"
    good.write_text(
        "\n".join(
            json.dumps(row)
            for row in (
                {"gmail": "a@gmail.com", "step": "youtube", "result": "done"},
                {
                    "gmail": "b@gmail.com",
                    "step": "gmail",
                    "result": "stuck",
                    "reason": "需要人工过验证",
                    "at": "2026-11-29T01:00:00+08:00",
                },
            )
        ),
        encoding="utf-8",
    )
    server = _server({("POST", f"{ROOT}/attempts"): {"recorded": 2}})
    result = run(
        monkeypatch, server, ["social-account", "registration", "+bulk-record", "--file", str(good)]
    )
    assert result["data"] == {"recorded": 2}
    body = _body(server, f"{ROOT}/attempts")
    assert body["source"] == "script"
    assert [a["outcome"] for a in body["attempts"]] == ["success", "failed"]
    assert body["attempts"][1]["failure_group_id"] == CAPTCHA
    assert body["attempts"][1]["attempted_at"] == "2026-11-29T01:00:00+08:00"

    bad = tmp_path / "bad.csv"
    bad.write_text("gmail,step,result\na@gmail.com,youtube,maybe\n", encoding="utf-8")
    server = _server()
    with pytest.raises(ValueError, match="result must be"):
        run(
            monkeypatch,
            server,
            ["social-account", "registration", "+bulk-record", "--file", str(bad)],
        )
    assert server.requests == []


def test_batch_get_reports_progress_and_what_is_stuck_by_reason(monkeypatch) -> None:
    overview = {
        "batch": BATCHES[0],
        "total": 50,
        "funnel": [{"step": "gmail", "done": 38}, {"step": "tiktok", "done": 0}],
        "status_counts": {"not_started": 1, "in_progress": 2, "blocked": 40, "complete": 7},
        "queue": [
            {"failure_group_id": PHONE_REASON, "count": 3},
            {"failure_group_id": CAPTCHA, "count": 20},
            {"failure_group_id": None, "count": 1},
        ],
    }
    server = _server({("GET", f"{ROOT}/batches/{BATCH}/overview"): overview})
    result = run(monkeypatch, server, ["social-account", "registration-batch", "+get"])
    assert "data" in result, result
    data = result["data"]
    assert data["progress"] == {"gmail": "38/50", "tiktok": "0/50"}
    assert data["status"]["not-started"] == 1
    assert [(q["reason"], q["sets"]) for q in data["to_handle"]] == [
        ("需要人工过验证", 20),
        ("要求绑定手机号", 3),
        ("ungrouped", 1),
    ]


def test_reason_update_finds_the_reason_by_name(monkeypatch) -> None:
    saved = {**REASONS[1], "name": "绑手机号"}
    server = _server({("PATCH", f"{ROOT}/failure-groups/{PHONE_REASON}"): saved})
    result = run(
        monkeypatch,
        server,
        [
            "social-account",
            "registration-reason",
            "+update",
            "--name",
            "要求绑定手机号",
            "--rename",
            "绑手机号",
            "--color",
            "yellow",
        ],
    )
    assert "data" in result, result
    assert _body(server, f"{ROOT}/failure-groups/{PHONE_REASON}") == {
        "name": "绑手机号",
        "tone": "warning",
    }


def test_structured_dry_run_stays_a_preview(monkeypatch) -> None:
    server = _server()
    result = run(
        monkeypatch,
        server,
        [
            "social-account",
            "registration",
            "+give-up",
            "--args-json",
            json.dumps({"gmail": "t@gmail.com", "step": "tiktok", "dry_run": True}),
        ],
    )
    assert result["data"]["dry_run"] is True
    assert server.requests == []


def test_bulk_record_refuses_unknown_columns_and_reads_excel_csv(
    monkeypatch, tmp_path: Path
) -> None:
    typo = tmp_path / "typo.jsonl"
    typo.write_text(
        json.dumps(
            {
                "gmail": "a@gmail.com",
                "step": "gmail",
                "result": "stuck",
                "reson": "x",
                "password": "never",
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="unknown field"):
        run(
            monkeypatch,
            _server(),
            ["social-account", "registration", "+bulk-record", "--file", str(typo), "--dry-run"],
        )

    excel = tmp_path / "RESULTS.CSV"
    excel.write_text("\ufeffgmail, step ,result\na@gmail.com,youtube, done\n", encoding="utf-8")
    server = _server({("POST", f"{ROOT}/attempts"): {"recorded": 1}})
    result = run(
        monkeypatch,
        server,
        ["social-account", "registration", "+bulk-record", "--file", str(excel)],
    )
    assert result["data"]["recorded"] == 1
    assert _body(server, f"{ROOT}/attempts")["attempts"][0]["outcome"] == "success"


def test_list_pages_like_every_paged_read(monkeypatch) -> None:
    result = run(monkeypatch, _server(), ["social-account", "registration", "+list"])
    assert result["page_info"]["total"] == 1 and result["page_info"]["has_more"] is False
