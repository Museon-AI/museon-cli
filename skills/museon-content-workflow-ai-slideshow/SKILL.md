---
name: museon-content-workflow-ai-slideshow
description: "Manage reusable slideshow assets, create explicit-asset slideshows, and publish completed slideshow generations to a selected social account with Museon CLI."
metadata:
  requires:
    bins: ["museoncli"]
    skills: ["museon-content-workflow-base"]
  cliHelp: "museoncli schema ai-slideshow"
---

# AI slideshow

**CRITICAL — first read [`../museon-content-workflow-base/SKILL.md`](../museon-content-workflow-base/SKILL.md).**

## Mental model

Use `asset` to manage reusable inputs and `generation` to create or inspect a slideshow from explicit format, topic, persona, and optional product assets. Generation is independent of accounts and schedules. Use `publish` only after a generation is `done` and its result media is present; the publish target account and timing belong to that stage.

Read [slideshow-lifecycle.md](references/slideshow-lifecycle.md) for the supported lifecycle, write/readback rules, and publishing completion facts.

## Persistent Museon managed publishing

When the operator wants daily image posts to continue after Codex closes, use
`museoncli schema agentic-campaign`. This is Museon, separate from HireAICreator.
The server performs recurring generation, publishing and metrics collection.
Do not schedule a local Codex loop or use the manual generation path for this intent.

1. Resolve organization, existing Campaign/Plan, persona and the explicit account
   roster. When picking idle accounts, follow the unified account-selection rule in
   [social-accounts.md](../museon-content-workflow-base/references/social-accounts.md)
   (`social-account +list --allocation-status available --all`; treat warmup/health as an
   optional filter rather than a hard gate). Do not enroll every account that happens to
   reference the persona.
2. Analyze each supplied link/image page by page. Preserve its topic, facts,
   order and page count; mark unreadable text instead of inventing it. Create or
   reuse the existing Format and Topic assets, keeping source provenance.
3. Keep each reference as an explicit `{format_id, topic_id}` pair. Twenty
   references mean twenty reviewed pairs, never a Cartesian product. Read back
   resource IDs before retrying imports; do not blindly recreate successful assets.
4. Agree the publish time with the operator before any account is admitted: a
   window in `--preferred-publish-windows-json` read in `--publish-timezone`
   (IANA, e.g. `Europe/London`; default `Asia/Shanghai`), set on
   `+campaign-create` or `+campaign-update`. One Campaign has one publish time
   for all member accounts. Never convert the time into Asia/Shanghai by hand.
   Create a Campaign only when the selected scope needs one. New CLI campaigns
   require manual strategy review and disable automatic recruitment. Existing
   campaigns must have that policy before `plan +supply-update`; changing it with
   `+campaign-review-only` affects the whole Campaign, so do not silently change
   other Plans' operating policy.
5. Create a draft with `+plan-create --persona-id ...`. Use `plan +supply-update`
   with the complete desired paired supply and its latest Plan version. Keep
   existing pairs when adding references. Read the returned proposal and inspect
   generated previews. Saving supply does not mean publishing has started.
6. Run `+schedule-rollout-preflight` before `+confirm-schedule-rollout`, with a
   caller-owned idempotency key for confirmation. A new Plan with no accounts may
   have zero slots: confirm its reviewed reference supply first; never describe
   that receipt as an active publishing schedule.
7. Use `plan +members-reconcile` to admit only the specified accounts after the
   reference version is confirmed. This applies their finalized supply and tops
   up the existing seven-day window. Inspect the calendar and `+plan-get` before
   `plan +account-control --action enable` for each selected account, using its
   returned version. Current cadence is one post per account per day at the
   Campaign publish time, starting with the next day; do not promise arbitrary
   daily frequency. Changing the publish time later moves future slots that
   have not started generating; today's slot keeps its time.
8. Return the Plan ID, `web_url`, exact accounts, reference count, schedule,
   timezone and execution state. Use `plan +posts` and the account/calendar views
   for readback. Generation done, channel acceptance, public post and metrics
   availability are different facts. Missing metrics are not zero results.

To make up a missed day or add a post for one member, use `plan +extra-post`
with a stable idempotency key; it does not change the daily cadence.

### Whole Campaign from one file (`agentic-campaign +apply-spec`)

When the user hands over a plan of personas, topics and a day-by-day schedule
(for example a document listing each account's 14 days), write ONE spec file and
apply it instead of chaining plan, supply, member and schedule commands:

```yaml
version: 1
publish: {timezone: Europe/London, windows: [{start: "20:00", end: "20:01"}]}
formats: {R02: <ready format id>}          # formats are only referenced
personas:
  EN-01: {name: ..., description: ...}      # your own keys
topics:
  EN-01-D01: {title: ..., narrative: ...}
plans:
  EN-01:
    persona: EN-01
    accounts: ["@handle"]                   # optional exact roster
    pairs: [{format: R02, topic: EN-01-D01}]
    schedule:                               # optional calendar
      rule: {type: sequence, start: 2026-11-17}   # one pair per day, in order
      cells:                                # any single day; wins over the rule
        - {date: 2026-11-18, format: R02, topic: EN-01-D01}
        - {date: 2026-11-19, account: "@handle", format: R02, topic: EN-01-D01}
```

1. `museoncli agentic-campaign +apply-spec --campaign-id <id> --file spec.yaml`
   previews: it writes nothing and returns the diff and a `preview_token`.
2. Show the diff to the user. On their go-ahead run the same command with
   `--preview-token <token>`; it answers `status: accepted` and applies in the
   background. Preview again until it reports `changed: false`. A changed
   campaign after the preview is refused; preview again.
3. Re-applying the same file is a no-op; editing one day re-commits only that
   Plan. Calendar dates are in the Campaign publish timezone. Days without a
   cell keep the Plan's rotation. Plans without accounts keep their calendar
   until accounts join. Applying generates nothing by itself.
Maintenance uses the same Plan and resource IDs. Retire references through a
reviewed supply update; do not erase their history. Reconcile the full desired
account list to add/remove members. Pause/resume/stop selected accounts through
`plan +account-control`; resume skips expired slots, and stop releases ownership.
Submitted external posts continue reconciliation and cannot be promised withdrawn.
For another persona, prepare a new Plan, release the explicitly selected old
members, then admit them to the new Plan; preserve the old Plan's history and
stop on a handover conflict. Never overwrite the old Plan's persona identity.

## Shortcuts

| Situation | Start with |
| --- | --- |
| Find or maintain inputs | `museoncli ai-slideshow asset +list` |
| Generate from explicit assets | `museoncli ai-slideshow generation +create` |
| Inspect or change account asset pools | `museoncli ai-slideshow publish +bulk-preview-asset-pools` |
| Create or overwrite a whole Agentic Campaign (personas, topics, plans, calendar) | `museoncli agentic-campaign +apply-spec` |
| Preview or apply schedule plans | `museoncli ai-slideshow publish +preview-schedule-plan` |
| Inspect account publish configuration | `museoncli ai-slideshow publish +get-config` |
| Read or change a product's CTA targets | `museoncli ai-slideshow cta-target +list --product-id <id>` |

## DON'T

- **DON'T** bind generation to an account or schedule.
- **DON'T** expect a manual publish schedule on an Agentic Creative Campaign account to add a post: `publish +create-schedule` / `+submit-schedule-plan` on such an account makes that row the day's Plan post and replaces the automatic post of the day (even if already generated) unless it is publishing. Use it when the operator prepared that day's post by hand; for a multi-day calendar of a Campaign use `agentic-campaign +apply-spec` instead. To add a post on top of the daily one use `agentic-campaign plan +extra-post`; to post a new format/topic add the pair with `plan +supply-update` (other pairs are rejected with `AGENTIC_PLAN_PAIR_NOT_IN_PLAN`).
- **DON'T** treat generation creation or a batch job receipt as terminal success.
- **DON'T** add evaluator or CTA inputs, or bind generation itself to an account or schedule.
- **DON'T** confuse a product's CTA targets (`cta-target`, what its posts point viewers to) with generation inputs. Listing, creating and editing them is staff only; `+retire` takes owner, admin or operator and `--yes` after the user agrees. `+create` has no idempotency key: list before retrying an unknown outcome.

## Relationships

Use `museon-content-workflow-base` for media, account, artifact, and routine command details. Use `museon-content-workflow-hireaicreator` only for HireAICreator plans and videos; its generation facts are separate.
