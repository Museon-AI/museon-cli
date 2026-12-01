from __future__ import annotations

import pytest

from museoncli.domains import command_executors, get_command_spec, schema_payload


RETAINED = {
    "list",
    "get",
    "credentials-totp-code",
    "credentials-get",
    "credentials-bulk-status",
    "credentials-bulk-totp-codes",
    "credentials-bulk-get",
    "credentials-bulk-upsert",
    "credential-identity-list",
    "credential-identity-get",
    "credential-identity-update",
    "registration-list",
    "registration-get",
    "registration-mark-done",
    "registration-mark-stuck",
    "registration-give-up",
    "registration-bulk-record",
    "registration-batch-list",
    "registration-batch-get",
    "registration-batch-create",
    "registration-reason-list",
    "registration-reason-create",
    "registration-reason-update",
    "warmup-plan-queue",
    "warmup-record",
    "warmup-bulk-record",
    "warmup-history",
    "warmup-summary",
    "warmup-policy-get",
    "warmup-policy-set",
    "health-list",
    "health-get",
    "health-check",
    "health-report-failure",
    "ready-list",
    "ready-claim",
    "ready-confirm",
    "ready-release",
    "handover-preview",
    "handover-commit",
    "connect-adb",
    "get-stream-url",
    "renew-phone-lease",
    "create-connect-link",
    "get-connect-link",
    "get-performance",
    "draft-profile-edit",
    "submit-profile-edit",
    "bulk-submit-profile-edit",
    "get-profile-edit",
    "bulk-generate-avatars",
    "get-avatar-generation",
    "tag-set",
    "tag-add",
    "tag-remove",
    "sync",
    "sync-all",
    "unbind",
    "folder-list",
    "folder-create",
    "folder-assign",
}

REMOVED = {
    "assets-get",
    "assets-set",
    "bgm-asset-list",
    "bgm-asset-create",
    "config-get",
    "config-update",
    "config-batch-update",
    "version-list",
    "version-get",
    "version-create",
    "version-activate",
    "schedule-list",
    "schedule-get",
    "schedule-generate",
    "schedule-create",
    "schedule-update",
    "schedule-delete",
}


def test_social_account_exposes_only_the_retained_product_surface() -> None:
    schema = schema_payload("social-account")
    shortcuts = {item["name"].removeprefix("social-account.") for item in schema["commands"]}
    executors = {
        name.removeprefix("social-account.")
        for name in command_executors()
        if name.startswith("social-account.")
    }

    assert shortcuts == RETAINED
    assert executors == RETAINED


@pytest.mark.parametrize("action", sorted(REMOVED))
def test_removed_social_account_actions_are_not_discoverable(action: str) -> None:
    with pytest.raises(ValueError, match="Unknown"):
        get_command_spec(f"social-account.{action}")
