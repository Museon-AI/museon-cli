"""`ai-slideshow generation +create` spends credits per generation; the key a caller passes
must reach the server, which returns the first generation on a retry with the same key."""

from __future__ import annotations

import pytest

import museoncli.main as cli
from museoncli.domains import get_command_spec

_CREATE = [
    "ai-slideshow",
    "generation",
    "+create",
    "--format-id",
    "f-1",
    "--topic-id",
    "t-1",
    "--persona-id",
    "p-1",
]


def _payload(*extra: str) -> dict:
    spec = get_command_spec("ai-slideshow.generation-create")
    return spec.build_arguments(cli.build_parser().parse_args([*_CREATE, *extra]))


def test_idempotency_key_is_sent_to_the_server() -> None:
    assert _payload("--idempotency-key", " launch-01 ")["idempotency_key"] == "launch-01"


def test_without_a_key_the_request_is_unchanged() -> None:
    assert "idempotency_key" not in _payload()


def test_blank_key_is_refused_before_any_request() -> None:
    with pytest.raises(ValueError, match="--idempotency-key"):
        _payload("--idempotency-key", "  ")


def test_a_key_still_in_flight_is_reported_retryable() -> None:
    # The server answers 409 while the first request with this key runs; the Agent should
    # retry the same command, not give up or switch to a new key (which would charge twice).
    payload, _ = cli.error_envelope(
        cli.ApiRequestError(
            409, {"code": "idempotency_key_in_progress", "message": "retry shortly"}
        ),
        command="ai-slideshow.generation-create",
    )

    assert payload["error"]["server_code"] == "idempotency_key_in_progress"
    assert payload["error"]["retryable"] is True
