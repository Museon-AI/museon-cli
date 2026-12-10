"""Which organization role a command needs, as the Museon API's routes declare it (M-338).

The API decides every call (D-113: owner, admin, an operator, a member who only reads, a
Campaign's assigned team); a command spec only declares it, in ``required_roles``:

- ``organization_member``: any role in the organization, a member included (in at least one
  kind of organization, brand or operator).
- ``organization_operator``: owner, admin or operator (on a Campaign, its operating team); a
  member's role does not cover what its routes need.
- ``organization_admin_or_staff``: owner or admin, or staff.
- ``staff``: MuseOn staff (``is_staff``) only.

The tier is the lowest organization role whose catalog role covers the route's requirement in
the API's role matrix (``ROLE_SEED``), raised by the handler's own guards: a workspace-editor
check (which no member passes) needs an operator, an owner/admin check an admin. Staff commands
say so in their own spec; operator and admin commands are listed here and applied by
``with_declared_role``, so one table holds them. The Museon
API repository checks these declarations against its routes in both directions
(the routes ``scripts/gen_command_routes.py`` records); the CLI records the
role and never enforces it.
"""

from __future__ import annotations

from dataclasses import replace

from museoncli.domains._model import CommandSpec

ORGANIZATION_MEMBER = "organization_member"
ORGANIZATION_OPERATOR = "organization_operator"
ORGANIZATION_ADMIN_OR_STAFF = "organization_admin_or_staff"
STAFF = "staff"

OPERATOR_COMMANDS: frozenset[str] = frozenset(
    {
        "agentic-campaign.campaign-activate",
        "agentic-campaign.campaign-archive",
        "agentic-campaign.campaign-create",
        "agentic-campaign.campaign-pause",
        "agentic-campaign.campaign-review-only",
        "agentic-campaign.campaign-update",
        "agentic-campaign.plan-create",
        "agentic-campaign.plan-extra-post",
        "agentic-campaign.plan-update",
        "agentic-campaign.proposal-withdraw",
        "agentic-campaign.schedule-rollout-preflight",
        "ai-slideshow.asset-create",
        "ai-slideshow.asset-delete",
        "ai-slideshow.asset-update",
        "ai-slideshow.cta-target-retire",
        "ai-slideshow.publish-activate-version",
        "ai-slideshow.publish-bulk-set-asset-pools",
        "ai-slideshow.publish-bulk-update-config",
        "ai-slideshow.publish-cancel-asset-pool-job",
        "ai-slideshow.publish-cancel-schedule-plan-job",
        "ai-slideshow.publish-create-schedule",
        "ai-slideshow.publish-create-version",
        "ai-slideshow.publish-delete-schedule",
        "ai-slideshow.publish-generate-schedule",
        "ai-slideshow.publish-retry-failed",
        "ai-slideshow.publish-submit-schedule-plan",
        "ai-slideshow.publish-update-config",
        "ai-slideshow.publish-update-schedule",
        "ai-slideshow.review-adjust",
        "ai-slideshow.review-approve",
        "ai-slideshow.review-reject",
        "ai-slideshow.review-retry",
        "ai-slideshow.review-unreview",
        "analytics.board-create",
        "analytics.board-delete",
        "analytics.board-set-source",
        "artifacts.share",
        "artifacts.unshare",
        "artifacts.upload",
        "campaign.activity-list",
        "campaign.archive",
        "campaign.complete",
        "campaign.content-add",
        "campaign.content-bulk-remove",
        "campaign.content-remove",
        "campaign.create",
        "campaign.creator-add",
        "campaign.creator-remove",
        "campaign.launch",
        "campaign.pause",
        "campaign.payout-list",
        "campaign.restore",
        "campaign.resume",
        "campaign.settings-update",
        "campaign.settlement-get",
        "campaign.setup-get",
        "campaign.staff-list",
        "campaign.staff-set",
        "content-analysis.run",
        "media.collection-add",
        "media.collection-create",
        "media.collection-delete",
        "media.collection-remove",
        "media.collection-update",
        "media.generate",
        "media.import",
        "media.upload",
        "organization.member-list",
        "publish.job-cancel",
        "research.analyze-visual",
        "research.check-hooks-analyzed",
        "research.create-ads-search",
        "research.create-hook-analysis",
        "research.search-community",
        "research.search-social-media",
        "research.search-web",
        "research.submit-hook-candidates",
        "skills.create",
        "social-account.bulk-generate-avatars",
        "social-account.bulk-submit-profile-edit",
        "social-account.connect-adb",
        "social-account.create-connect-link",
        "social-account.draft-profile-edit",
        "social-account.get-stream-url",
        "social-account.health-check",
        "social-account.health-report-failure",
        "social-account.ready-claim",
        "social-account.ready-confirm",
        "social-account.ready-release",
        "social-account.renew-phone-lease",
        "social-account.submit-profile-edit",
        "social-account.sync",
        "social-account.sync-all",
        "social-account.tag-add",
        "social-account.tag-set",
        "social-account.unbind",
        "social-account.warmup-bulk-record",
        "social-account.warmup-policy-set",
        "social-account.warmup-record",
        "ugc.assignment-create",
        "ugc.assignment-list",
        "ugc.assignment-update-terms",
        "ugc.assignment-withdraw",
        "ugc.auto-nudge-get",
        "ugc.auto-nudge-update",
        "ugc.brief-copy",
        "ugc.brief-create",
        "ugc.brief-library-copy",
        "ugc.brief-library-create",
        "ugc.brief-link",
        "ugc.brief-progress",
        "ugc.brief-unlink",
        "ugc.brief-upload-media",
        "ugc.broadcast-audience",
        "ugc.broadcast-create",
        "ugc.broadcast-discard",
        "ugc.broadcast-get",
        "ugc.broadcast-list",
        "ugc.broadcast-retry",
        "ugc.broadcast-unschedule",
        "ugc.broadcast-update",
        "ugc.broadcast-withdraw",
        "ugc.client-report-config-get",
        "ugc.client-report-config-update",
        "ugc.client-report-create",
        "ugc.client-report-get",
        "ugc.client-report-list",
        "ugc.client-report-refresh",
        "ugc.client-report-regenerate",
        "ugc.client-report-update",
        "ugc.contract-template-get",
        "ugc.contract-template-set",
        "ugc.creative-apply-default-briefs",
        "ugc.creative-list",
        "ugc.creative-review",
        "ugc.creative-set-counting",
        "ugc.creator-check-get",
        "ugc.creator-check-list",
        "ugc.delivery-target-create",
        "ugc.delivery-target-delete",
        "ugc.delivery-target-list",
        "ugc.delivery-target-update",
        "ugc.discord-server-get",
        "ugc.discord-server-initialize",
        "ugc.discord-server-remove",
        "ugc.discord-server-set",
        "ugc.dm-automation-list",
        "ugc.dm-rule-create",
        "ugc.dm-rule-list",
        "ugc.dm-rule-update",
        "ugc.enrollment-admit",
        "ugc.enrollment-approve",
        "ugc.enrollment-bulk-nudge",
        "ugc.enrollment-cleanup-discord",
        "ugc.enrollment-get-contract",
        "ugc.enrollment-list",
        "ugc.enrollment-nudge",
        "ugc.enrollment-pause",
        "ugc.enrollment-reject",
        "ugc.enrollment-resume",
        "ugc.enrollment-set-persona",
        "ugc.feedback-thread-create",
        "ugc.feedback-thread-reply",
        "ugc.feedback-thread-set-status",
        "ugc.invitation-create",
        "ugc.invitation-list",
        "ugc.invitation-resend",
        "ugc.invitation-revoke",
        "ugc.message-list",
        "ugc.message-resend-card",
        "ugc.message-retry",
        "ugc.message-send",
        "ugc.pay-rate-delete",
        "ugc.payscale-create",
        "ugc.payscale-delete",
        "ugc.payscale-list",
        "ugc.payscale-update",
        "ugc.persona-create",
        "ugc.persona-delete",
        "ugc.persona-update",
        "ugc.post-split",
        "ugc.post-stop-counting",
        "ugc.recruit-link-create",
        "ugc.recruit-link-list",
        "ugc.recruit-link-revoke",
        "ugc.recruit-link-update",
        "ugc.reminder-get",
        "ugc.reminder-update",
        "ugc.task-claim",
        "ugc.task-comment",
        "ugc.task-defer-reminder",
        "ugc.task-list",
        "ugc.task-release",
        "ugc.task-set-assignees",
        "ugc.task-set-due",
        "ugc.task-summary-get",
    }
)

OPERATOR_COMMANDS_NOT_PROBED: frozenset[str] = frozenset(
    {
        "agentic-campaign.apply-spec",
        "analytics.board-update",
        "campaign.rename",
        "publish.post-schedule",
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
"""Writes the route probe cannot drive to their write call yet (KNOWN_INCOMPLETE in
scripts/gen_command_routes.py): declared operator from their resource's other writes. The API
repository checks only the routes the probe did reach (a floor) until it reaches them all."""

ADMIN_COMMANDS: frozenset[str] = frozenset(
    {
        "agentic-campaign.confirm-schedule-rollout",
        "agentic-campaign.plan-account-control",
        "agentic-campaign.plan-members-reconcile",
        "agentic-campaign.plan-supply-update",
        "organization.billing-get",
    }
)

_DECLARED = {
    **dict.fromkeys(OPERATOR_COMMANDS | OPERATOR_COMMANDS_NOT_PROBED, ORGANIZATION_OPERATOR),
    **dict.fromkeys(ADMIN_COMMANDS, ORGANIZATION_ADMIN_OR_STAFF),
}


def with_declared_role(spec: CommandSpec) -> CommandSpec:
    """The spec with the role its routes need, when that is more than a member's."""
    role = _DECLARED.get(spec.schema_name)
    if role is None:
        return spec
    if spec.required_roles != (ORGANIZATION_MEMBER,):
        raise RuntimeError(f"{spec.schema_name} declares {spec.required_roles} in its spec")
    return replace(spec, required_roles=(role,))
