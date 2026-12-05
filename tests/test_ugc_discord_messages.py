from __future__ import annotations

import pytest
from routes_stub import Server, assert_organization_only, body, query, refused, run

CAMPAIGN = "11111111-1111-4111-8111-111111111111"
ENROLLMENT = "44444444-4444-4444-8444-444444444444"
INQUIRY = "77777777-7777-4777-8777-777777777777"
CHANNEL = "1578309521145593886"
AUTHOR = "1558148404490543225"
MSG_ID = "1578491405939118124"

EVIDENCE_BASE = f"/api/v2/monitor-collections/{CAMPAIGN}/discord"
CONCIERGE_BASE = f"/api/v2/ugc/campaigns/{CAMPAIGN}/concierge"
ENROLLMENT_BASE = f"/api/v2/ugc/enrollments/{ENROLLMENT}"


def _inquiry(**extra) -> dict:
    return {
        "id": INQUIRY,
        "enrollment_id": ENROLLMENT,
        "creator_name": "Jee",
        "author_discord_user_id": AUTHOR,
        "channel_id": CHANNEL,
        "message_id": MSG_ID,
        "message_text": "When will my payout arrive?",
        "message_created_at": "2026-12-05T03:19:00Z",
        "sentiment": "neutral",
        "topic": "payout",
        "topic_confidence": 0.94,
        "private": False,
        "team_only": True,
        "status": "escalated",
        "draft_answer": None,
        "escalation_reason": "team_only",
        "source": "unanswered",
        "team_replied_at": None,
        "updated_at": "2026-12-05T04:00:00Z",
        "replies": [],
        "mention_names": {},
        **extra,
    }


def test_discord_message_list_passes_filters(monkeypatch: pytest.MonkeyPatch) -> None:
    server = Server(
        {
            ("GET", f"{EVIDENCE_BASE}/messages"): {
                "items": [{"message_id": MSG_ID, "content": "Shall I prepare warmup videos?"}],
                "next_cursor": "cur-2",
            }
        }
    )

    result = run(
        monkeypatch,
        server,
        [
            "ugc",
            "discord-message",
            "+list",
            "--campaign-id",
            CAMPAIGN,
            "--enrollment-id",
            ENROLLMENT,
            "--channel-id",
            CHANNEL,
            "--author-id",
            AUTHOR,
            "--include-deleted",
            "--page-size",
            "20",
        ],
    )

    assert result["data"]["next_cursor"] == "cur-2"
    assert query(server.requests[0]) == {
        "enrollment_id": ENROLLMENT,
        "channel_id": CHANNEL,
        "author_id": AUTHOR,
        "include_deleted": "true",
        "limit": "20",
    }
    assert_organization_only(server)


def test_discord_message_search_passes_query(monkeypatch: pytest.MonkeyPatch) -> None:
    server = Server(
        {
            ("GET", f"{EVIDENCE_BASE}/messages/search"): {
                "items": [{"message_id": MSG_ID, "content": "Wise payment link"}],
                "total_count": 1,
            }
        }
    )

    result = run(
        monkeypatch,
        server,
        [
            "ugc",
            "discord-message",
            "+search",
            "--campaign-id",
            CAMPAIGN,
            "--search",
            "Wise",
            "--enrollment-id",
            ENROLLMENT,
            "--page",
            "2",
            "--page-size",
            "10",
        ],
    )

    assert result["data"]["total_count"] == 1
    assert query(server.requests[0]) == {
        "search": "Wise",
        "enrollment_id": ENROLLMENT,
        "offset": "10",
        "limit": "10",
    }
    assert_organization_only(server)


def test_discord_message_send_requires_yes_and_previews_channel(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    server = Server(
        {
            ("GET", f"{ENROLLMENT_BASE}/discord"): {
                "enabled": True,
                "identity_linked": True,
                "discord_user_id": AUTHOR,
                "discord_channel_id": CHANNEL,
                "membership": "in_guild",
                "facts": [],
            }
        }
    )

    preview = refused(
        monkeypatch,
        server,
        [
            "ugc",
            "discord-message",
            "+send",
            "--enrollment-id",
            ENROLLMENT,
            "--body",
            "Your settlement is $90.",
            "--mention-creator",
        ],
    )

    assert server.writes() == []
    assert preview["data"]["discord"]["discord_channel_id"] == CHANNEL
    assert preview["data"]["mention_creator"] is True


def test_discord_message_send_posts_plain_reply_with_yes(monkeypatch: pytest.MonkeyPatch) -> None:
    server = Server(
        {
            ("GET", f"{ENROLLMENT_BASE}/discord"): {
                "enabled": True,
                "identity_linked": True,
                "discord_user_id": AUTHOR,
                "discord_channel_id": CHANNEL,
                "membership": "in_guild",
                "facts": [],
            },
            ("POST", f"{ENROLLMENT_BASE}/discord/messages"): {
                "enrollment_id": ENROLLMENT,
                "guild_id": "1575459123972280413",
                "channel_id": CHANNEL,
                "channel_name": "jee",
                "message_id": "1578699999999999999",
                "message_url": f"https://discord.com/channels/1575459123972280413/{CHANNEL}/1578699999999999999",
                "reply_to_message_id": MSG_ID,
                "mentioned_creator": True,
                "idempotency_key": "k-123",
            },
        }
    )

    result = run(
        monkeypatch,
        server,
        [
            "ugc",
            "discord-message",
            "+send",
            "--enrollment-id",
            ENROLLMENT,
            "--body",
            "Your settlement is $90.",
            "--reply-to-message-id",
            MSG_ID,
            "--mention-creator",
            "--idempotency-key",
            "k-123",
            "--yes",
        ],
    )

    assert body(server.writes()[0]) == {
        "body": "Your settlement is $90.",
        "reply_to_message_id": MSG_ID,
        "mention_creator": True,
        "idempotency_key": "k-123",
    }
    assert result["data"]["message"]["message_id"] == "1578699999999999999"


def test_concierge_inbox_and_counts(monkeypatch: pytest.MonkeyPatch) -> None:
    server = Server(
        {
            ("GET", f"{CONCIERGE_BASE}/inquiries"): [_inquiry()],
            ("GET", f"{CONCIERGE_BASE}/inquiries/counts"): [{"status": "escalated", "total": 1}],
        }
    )

    inbox = run(
        monkeypatch,
        server,
        [
            "ugc",
            "concierge",
            "+inbox",
            "--campaign-id",
            CAMPAIGN,
            "--status",
            "escalated",
            "--awaiting-only",
            "--page-size",
            "25",
        ],
    )
    assert len(inbox["data"]) == 1
    assert query(server.requests[0]) == {
        "status": "escalated",
        "awaiting_only": "true",
        "limit": "25",
    }

    counts = run(monkeypatch, server, ["ugc", "concierge", "+counts", "--campaign-id", CAMPAIGN])
    assert counts["data"] == [{"status": "escalated", "total": 1}]


def test_concierge_reply_and_dismiss(monkeypatch: pytest.MonkeyPatch) -> None:
    server = Server(
        {
            ("GET", f"{CONCIERGE_BASE}/inquiries"): [_inquiry()],
            ("POST", f"{CONCIERGE_BASE}/inquiries/{INQUIRY}/reply"): _inquiry(status="replied"),
            ("POST", f"{CONCIERGE_BASE}/inquiries/{INQUIRY}/dismiss"): _inquiry(status="dismissed"),
        }
    )

    preview = refused(
        monkeypatch,
        server,
        [
            "ugc",
            "concierge",
            "+reply",
            "--campaign-id",
            CAMPAIGN,
            "--id",
            INQUIRY,
            "--body",
            "Payout is scheduled for Friday.",
        ],
    )
    assert preview["data"]["expected_updated_at"] == "2026-12-05T04:00:00Z"

    replied = run(
        monkeypatch,
        server,
        [
            "ugc",
            "concierge",
            "+reply",
            "--campaign-id",
            CAMPAIGN,
            "--id",
            INQUIRY,
            "--body",
            "Payout is scheduled for Friday.",
            "--yes",
        ],
    )
    assert body(server.writes()[0]) == {
        "body": "Payout is scheduled for Friday.",
        "expected_updated_at": "2026-12-05T04:00:00Z",
    }
    assert replied["data"]["result"]["status"] == "replied"

    dismissed = run(
        monkeypatch,
        server,
        [
            "ugc",
            "concierge",
            "+dismiss",
            "--campaign-id",
            CAMPAIGN,
            "--id",
            INQUIRY,
            "--yes",
        ],
    )
    assert body(server.writes()[1]) == {"expected_updated_at": "2026-12-05T04:00:00Z"}
    assert dismissed["data"]["result"]["status"] == "dismissed"


def test_all_discord_message_and_concierge_commands_are_staff_only() -> None:
    from museoncli.domains import ugc_discord_messages

    specs = ugc_discord_messages.specs()
    assert len(specs) == 7
    for spec in specs:
        assert spec.required_roles == ("staff",), spec.schema_name
        assert spec.is_staff_only is True, spec.schema_name
        assert spec.audience == "staff", spec.schema_name
