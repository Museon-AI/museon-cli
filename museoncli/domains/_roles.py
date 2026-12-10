"""Which organization role a command needs, as the Museon API's routes declare it (M-338).

The API decides every call (D-113: owner, admin, an operator, a member who only reads, a
Campaign's assigned team); a command spec only declares it, in ``required_roles``:

- ``organization_member``: any role in the organization; its routes only read.
- ``organization_operator``: owner, admin or operator (on a Campaign, its operating team). Its
  routes need more than read: edit, approve, review or manage.
- ``organization_admin_or_staff``: owner or admin, or staff.
- ``staff``: MuseOn staff (``is_staff``) only.

Staff and admin commands say so in their own spec. The commands that need an operator are
listed here and applied by ``with_declared_role``, so one table holds them all. The Museon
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
        "agentic-campaign.confirm-schedule-rollout",
        "agentic-campaign.plan-account-control",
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
        "campaign.restore",
        "campaign.resume",
        "campaign.settings-update",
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
        "publish.job-cancel",
        "research.analyze-visual",
        "research.check-hooks-analyzed",
        "research.create-ads-search",
        "research.create-hook-analysis",
        "research.search-community",
        "research.search-social-media",
        "research.search-web",
        "research.submit-hook-candidates",
        "routines.accept-draft",
        "routines.cancel",
        "routines.create-ad-hoc",
        "routines.create-draft",
        "routines.pause",
        "routines.rebuild-ad-hoc",
        "routines.record",
        "routines.resume",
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
        "ugc.assignment-update-terms",
        "ugc.assignment-withdraw",
        "ugc.auto-nudge-update",
        "ugc.brief-copy",
        "ugc.brief-create",
        "ugc.brief-library-copy",
        "ugc.brief-library-create",
        "ugc.brief-link",
        "ugc.brief-unlink",
        "ugc.brief-upload-media",
        "ugc.broadcast-create",
        "ugc.broadcast-discard",
        "ugc.broadcast-retry",
        "ugc.broadcast-unschedule",
        "ugc.broadcast-update",
        "ugc.broadcast-withdraw",
        "ugc.client-report-config-update",
        "ugc.client-report-create",
        "ugc.client-report-refresh",
        "ugc.client-report-regenerate",
        "ugc.client-report-update",
        "ugc.contract-template-set",
        "ugc.creative-apply-default-briefs",
        "ugc.creative-review",
        "ugc.creative-set-counting",
        "ugc.delivery-target-create",
        "ugc.delivery-target-delete",
        "ugc.delivery-target-update",
        "ugc.discord-server-initialize",
        "ugc.discord-server-remove",
        "ugc.discord-server-set",
        "ugc.dm-rule-create",
        "ugc.dm-rule-update",
        "ugc.enrollment-admit",
        "ugc.enrollment-approve",
        "ugc.enrollment-bulk-nudge",
        "ugc.enrollment-cleanup-discord",
        "ugc.enrollment-nudge",
        "ugc.enrollment-pause",
        "ugc.enrollment-reject",
        "ugc.enrollment-resume",
        "ugc.enrollment-set-persona",
        "ugc.feedback-thread-create",
        "ugc.feedback-thread-reply",
        "ugc.feedback-thread-set-status",
        "ugc.invitation-create",
        "ugc.invitation-resend",
        "ugc.invitation-revoke",
        "ugc.message-resend-card",
        "ugc.message-retry",
        "ugc.message-send",
        "ugc.pay-rate-delete",
        "ugc.payscale-create",
        "ugc.payscale-delete",
        "ugc.payscale-update",
        "ugc.persona-create",
        "ugc.persona-delete",
        "ugc.persona-update",
        "ugc.post-split",
        "ugc.post-stop-counting",
        "ugc.recruit-link-create",
        "ugc.recruit-link-revoke",
        "ugc.recruit-link-update",
        "ugc.reminder-update",
        "ugc.task-claim",
        "ugc.task-comment",
        "ugc.task-defer-reminder",
        "ugc.task-release",
        "ugc.task-set-assignees",
        "ugc.task-set-due",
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
scripts/gen_command_routes.py): declared operator from their resource's other writes, not
checked by the API repository until the probe reaches them."""


def with_declared_role(spec: CommandSpec) -> CommandSpec:
    """The spec with the operator role when its routes need more than read."""
    if spec.schema_name not in OPERATOR_COMMANDS | OPERATOR_COMMANDS_NOT_PROBED:
        return spec
    if spec.required_roles != (ORGANIZATION_MEMBER,):
        raise RuntimeError(f"{spec.schema_name} declares {spec.required_roles} in its spec")
    return replace(spec, required_roles=(ORGANIZATION_OPERATOR,))
