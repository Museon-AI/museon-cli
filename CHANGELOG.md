# Changelog

Museon CLI follows semantic versioning for its package and command contract.

## Unreleased

Automatic upgrades never block a command, Skill edits are kept, and the bare `schema` is an index (M-339).

- A failed automatic upgrade (download, checksum, installer, lock) no longer refuses the user's command: it runs on the installed version, stderr says so, and the JSON carries `_notice.update` with `reason: upgrade_failed`; the failure is recorded before the update lock is released, so waiting commands do not retry it, and the next attempt waits for the 15-minute check interval. When the installer did run, the command runs only if the installed CLI still imports at its starting version; otherwise it stops with `cli_update_failed` as before. An explicit `museoncli upgrade` still fails with `cli_update_failed`.
- `museoncli upgrade --to X.Y.Z` installs one stable release (newer or older) and pins it: automatic upgrades stop until a plain `museoncli upgrade` (reinstalling the uv tool also drops the pin). The result is reported without re-running the command on the installed release; a release older than pinning installs but says it will upgrade itself unless `MUSEONCLI_UPDATE_CHECK=0`. The `upgrade` parser takes no abbreviated flags. `version` and `upgrade` report `pinned_version`; `update_status` gains `pinned`. pip/pipx installs get the command for that version. `MUSEONCLI_UPDATE_CHECK=0` behaves as before.
- `museoncli --version` is the same as `museoncli version` (it used to be a usage error).
- `setup` and the automatic Skill sync no longer overwrite a Skill the user edited. Setup now leaves an install record (`.museon-skill.json`) in each Skill folder; a folder from an older release counts as unedited only if it matches a released version (`museoncli/skill_release_digests.json`). Kept Skills are listed in `kept_modified_skills` and, once per edit and release, in `_notice.skills.modified`; `setup --force` replaces them.
- `setup` installs `museon-content-workflow-hireaicreator`, and the research Skill's cloud-phone runbook and Feishu delivery scripts, only for a signed-in Museon staff caller; for others the sync removes unedited copies left by older releases. The automatic sync now runs only while a login is active, so an expired staff login does not remove and reinstall them. The release's `skills.tar.gz` still carries everything.
- `museoncli schema` with no name returns an index (`domains`, `groups` with each domain's summary and command count, `cli`, `next_steps`) instead of every command's schema (about 640 KB); `museoncli schema --full` returns the full catalog as before.
- The `media +generate` and `social-account +sync` summaries no longer name suppliers.
- `docs/install.md` is English only, with one numbered step each and the organization selected before Business Skills are listed; onboarding no longer asks for the full schema.

## 3.13.0

HireAICreator commands are declared Museon staff only, matching the server (D-018).

- Every `hireaicreator` command now declares `required_roles: ["staff"]` with `resource_policy: staff_or_museon_hosted_agent`: the server answers Museon staff, and a Museon-hosted agent acting for its customer on an agent capability.
- Help, `museoncli guide`, `museoncli schema` and the public docs hide `hireaicreator` from other callers. A Museon-hosted agent (agent capability managed by the agents host) still sees it; other staff commands stay hidden from it.
- Commands stay callable as before; the server decides access.
- The command contract revision moves with the package to 3.13.0.

## 3.12.0

Staff-only External Creators sourcing pool (`/creators?pool=external`, 外部博主) under `museoncli ugc sourcing`.

- `ugc sourcing +external-summary`: read external creator library counts and valid filter buckets (`languages`, `archetypes`, `style_matches`).
- `ugc sourcing +external-list`: search, filter and sort external creators discovered through social video analysis (with brand overlaps, MuseOn collaboration tags and optional organization notes).
- `ugc sourcing +external-top-videos`: batch top-scoring analyzed videos for up to 100 external creators in one read.
- `ugc sourcing +external-videos`: list analyzed videos for one external creator or across the external library.
- `ugc sourcing +external-notes`: read the selected organization's notes on one external creator.
- `ugc sourcing +external-add`: submit up to 10 Instagram usernames or profile URLs to analyse their top recent Reels and add them to the external creator library (`--dry-run` preview + `--request-key` idempotency).
- `ugc sourcing +external-runs`: check recent external creator and format intake runs and progress.
- The command contract revision moves with the package to 3.12.0.

## 3.11.0

UGC enrollment Discord kick and private-channel deletion (opt-in on removal or post-removal cleanup).

- `ugc enrollment +remove`: add opt-in `--kick-discord` and `--delete-channel` flags (both default `false`, preserving existing removal semantics unless explicitly requested).
- `ugc enrollment +cleanup-discord`: new command to kick removed creators from Discord and/or permanently delete their bound private channels (archives messages before deletion; strictly refuses any non-`removed` enrollment such as `offboarding`).
- The command contract revision moves with the package to 3.11.0.

## 3.10.0

UGC briefs, campaign compliance rules, AI brief-reading start date, and silent brief assignments.

- `ugc brief +create/+update` and `ugc brief-library +create/+update`: add `--publish-deadline-at` (ISO-8601 datetime with timezone offset, or `none` to clear) and `--required-caption-level` (`hard|soft`); `ugc brief +list/+get` and `ugc brief-library +list/+get` surface both fields.
- `campaign settings +update` (and `+get`): add `--caption-rules-json` (campaign-level AND/OR caption rule groups with `hard|soft` levels, or `none` to clear) and `--brief-reading-starts-on` (`YYYY-MM-DD`, or `none` to clear), also accepted via `--settings-json`.
- `ugc assignment +create`: add `--no-notify` to record assignments silently without Discord cards, emails, or due reminders.
- The command contract revision moves with the package to 3.10.0.

## 3.9.0

Staff: UGC Discord private-channel messaging, Discord Concierge inbox replies, and standalone manual publish verification.

- New `ugc discord-message +list/+search/+send`: read and search collected Discord private-channel chat history and send plain-text 1:1 messages through MuseOn Bot (staff-only).
- New `ugc concierge +inbox/+counts/+reply/+dismiss`: inspect open Discord Concierge inquiries and post replies or dismiss inquiries through MuseOn Bot (staff-only).
- New `publish job +create-manual`: create a standalone manual verification publish job (staff-only).
- The command contract revision moves with the package to 3.9.0. Sync the API's vendored `agent_cli_command_catalog.json` to this revision before tagging.

## 3.8.0

Staff: `html-documents +update` refreshes a published HTML page at its existing share URL, and HTML uploads/updates support up to 5 MB.

- `html-documents +update --id <document-id> --file <file>` replaces the HTML of an existing document and preserves its share URL and visibility.
- HTML uploads and updates accept UTF-8 files up to 5 MB (5,000,000 bytes) on servers with the increased HTML document limit.
- The command contract revision moves with the package to 3.8.0. Sync the API's vendored `agent_cli_command_catalog.json` to this revision before tagging.

## 3.7.0

Staff: `credentials +get/+totp-code --gmail` read a Gmail login identity directly, even when no account uses it yet.

- New `credential-identity +list/+get/+update`: the credential vault by Gmail without secrets (filters for missing 2FA, needs verification, unlinked), plus login-status changes and secret rotation from files.
- The command contract revision moves with the package to 3.7.0. Sync the API's vendored `agent_cli_command_catalog.json` to this revision before tagging.

## 3.6.0

Staff: registration sets (one Gmail and the accounts registered from it).

- `registration +list` is the to-do list with next step, cloud phone and IP.
- `+get --gmail`, `+mark-done` / `+mark-stuck --reason` / `+give-up`, and `+bulk-record --file` for scripts.
- `registration-batch +get/+list/+create` and `registration-reason +list/+create/+update`.
- The command contract revision moves with the package to 3.6.0. Sync the API's vendored `agent_cli_command_catalog.json` to this revision before tagging.

## 3.5.1

Staff credential lookups under `social-account credentials` now resolve accounts across the full pool by `platform + handle` in addition to UUID `--id`. Other domains are unchanged.

- `social-account credentials +totp-code` and `+get` accept either `--id ACCOUNT_ID` or `--platform PLATFORM --handle HANDLE` (full-pool lookup not restricted to the current organization; returns 409 candidates when multiple active accounts match).
- `social-account credentials +bulk-status`, `+bulk-totp-codes`, and `+bulk-get` accept `--id`, `--platform PLATFORM --handle H1 --handle H2 ...`, and mixed-platform `--account platform:handle` targets (or `accounts` in `--args-json`), with per-item `ambiguous` candidate reporting when duplicates exist.
- The command contract revision moves with the package to 3.5.1. Sync the API's vendored `agent_cli_command_catalog.json` to this revision before tagging.

## 3.5.0

Staff can generate live 6-digit 2FA codes and resolve login credentials for pool social accounts through the encrypted credential vault. Other domains are unchanged.

- `social-account credentials +totp-code --id ACCOUNT_ID [--reason TEXT]` (staff only) returns a live 6-digit TOTP code with remaining seconds, effective login type, and verification links without exposing passwords or permanent TOTP seeds.
- `social-account credentials +get --id ACCOUNT_ID [--reason TEXT] [--include-totp-secret]` (staff only) resolves effective login credentials (including shared Google/email identities, Facebook Page parent-profile inheritance, third-party SSO, and a live 6-digit TOTP code); permanent 32-character TOTP seeds stay omitted unless `--include-totp-secret` is explicitly passed. Every call is audited and non-cacheable.
- Batch staff credential operations under `social-account credentials`: `+bulk-status` (up to 200 accounts, non-secret metadata only), `+bulk-totp-codes` (up to 50 accounts, live 6-digit codes only), `+bulk-get` (up to 20 accounts, `--reason` required), and `+bulk-upsert` (up to 200 rows from `--file` `.csv`/`.json` or `--args-json`, with server-side redacted `--dry-run` and `--overwrite`).
- The command contract revision moves with the package to 3.5.0. Sync the API's vendored `agent_cli_command_catalog.json` to this revision before tagging.

## 3.4.0

Staff can have a failed publish job verified after posting it by hand. Other domains are unchanged.

- `publish job +verify-manual --id JOB_ID [--posted-at TIME] [--post-url URL]` (staff only) declares that a failed job's video went out by hand, for example over ADB, and has MuseOn find that post on the job's account. Nothing is published or retried: the job returns to verifying and becomes published when the post is found, or fails again at `delivery.verification.deadline_at`.
- The server refuses jobs whose own publishing attempt could still post, and jobs whose video another job is sending to the same account. Once declared, a job can no longer be retried.
- The command contract revision moves with the package to 3.4.0. Sync the API's vendored `agent_cli_command_catalog.json` to this revision before tagging.

## 3.3.0

A Campaign's team is one role, PM (MuseOn D-142, 2026-11-23). Other domains are unchanged.

- `campaign staff +set`: `--operator-user-id` and `--no-operators` are gone. `--manager-user-id` names the PMs (at most 20; the list replaces the current one) and `--no-managers` removes them all. The request no longer sends `operator_user_ids`, and the output's `before` / `after` carry only the PMs.
- `campaign staff +list` and the setup reads describe the staff as PMs.
- If a script passes `--operator-user-id`, pass those people as `--manager-user-id` instead. The server has treated them as PMs since 2026-11-23.
- The profile-edit summaries say "TikTok or Instagram", which the server already supports.
- The command contract revision moves with the package to 3.3.0. Sync the API's vendored `agent_cli_command_catalog.json` to this revision before tagging.

## 3.2.0

Creator Sourcing reads what people wrote on their forms. Other domains are unchanged.

- `ugc sourcing +questions` lists the form questions people answered, most answered first, with how many answered each and, for a choice question, how many chose each value.
- `ugc sourcing +list --answer 'QUESTION::VALUE'` narrows by their latest answer to a question (the same question on every project's form counts as one). Values of one question match any; different questions must all match. Each row now carries `form_answers`, `sample_videos` and `creator_link`, and `--search` also matches answer text.
- `--category` and `--content-type` take only the creator form's values, and `--country` / `--language` take only codes (`US`, `en`, `zh-Hant`; country in any case). A misspelt value used to match nobody without a word; it is now refused with the accepted values.
- The command contract revision moves with the package to 3.2.0. Sync the API's vendored `agent_cli_command_catalog.json` to this revision before tagging.

## 3.1.0

Creator Sourcing for MuseOn staff, matching the internal `/creator-sourcing` page. Other domains are unchanged.

- `ugc sourcing +list` finds creators for a new project: everyone who joined the community or applied, with how they joined, what they declared, their projects and performance. It takes the page's filters (country, language, topic, content type, platform, how they joined, cooperation, project, last post, note, minimum average views and followers, viral only), its sorts and offset paging.
- `ugc sourcing +forms --id` reads every form one person filled in: the community registration form and each project application.
- `ugc sourcing +works --id` reads their newest works in our projects with views, stills and media links.
- All three are staff only (`required_roles: staff`, `resource_policy: staff_with_organization_creator_read`). The CLI records that and does not enforce it: the server checks that the key's holder is staff and the key's organization holds creator read. The team's notes stay in the web.
- The command contract revision moves with the package to 3.1.0. Sync the API's vendored `agent_cli_command_catalog.json` to this revision before tagging.

## 3.0.1

Staff-only HTML document management, matching the admin UI. Other domains are unchanged.

- The six private `html-documents` commands (`+list`, `+upload`, `+share`, `+unshare`, `folder +create`, `+install-defaults`) stay organization-bound and now also require Museon staff (`required_roles: staff`, `resource_policy: staff_with_organization_asset_access`). Listing still needs asset read; writing still needs asset edit. The CLI records that and does not enforce it: a caller who is not staff is the server's 403.
- Customer share links stay anonymous. They are not one of these commands.
- The command contract revision moves with the package to 3.0.1. Sync the API's vendored `agent_cli_command_catalog.json` to this revision before tagging, or a byte compare against the published catalog fails.

## 3.0.0

- HTML uploads now enable customer link sharing by default and return `data.share_url`.
  Anyone with that link can view the document without signing in. Add `--private`
  (or `"private": true` in structured input) to preserve organization-only access.
  Existing documents and built-in guides remain private until explicitly shared.
- New `html-documents +share --id <document-id>` and `+unshare --id <document-id>`
  enable and stop link access without uploading a duplicate document. An active
  link is reused. After stopping sharing, enabling it restores a reserved custom
  name or creates a new random link.
- `+upload` and `+share` accept `--share-slug manus-proposal` for a customer URL
  such as `museon.ai/share/manus-proposal`. `+share --random-link` clears the custom
  name; omitted options preserve it. Private uploads can reserve a name without
  making the document public. Renamed names stop resolving and stay reserved to
  the same document, so another document cannot take over an old customer link.
- Migration: scripts uploading internal HTML must add `--private` before upgrading.
  Deploy the corresponding HTML-sharing API before releasing this CLI change.
  This major release changes the upload visibility default.

## 2.3.1

Fixes from production QA of 2.3.0 `html-documents` errors.

- A business error whose body is only `{"code": "..."}` (or one JSON encoding of that object) no longer lands in `error.message` as that JSON. The envelope sets `error.server_code`. HTML document codes that carry no message of their own use a sentence: `folder_not_found` is `Folder not found`, `folder_name_taken` is `A folder with this name already exists`, and the same for `document_not_found`, `folder_not_empty`, `html_too_large`, `invalid_filename`, `invalid_html`, `invalid_title`, `invalid_folder`, `invalid_folder_name`, `invalid_slug`, `slug_taken`, and `invalid_document`. A body that already has its own message is unchanged. An unknown code-only object keeps the JSON text it showed before.
- A bad id on `html-documents` says to look it up with `+list`. That domain has no `+get`. Other commands still say `+list or +get`.
- `html-documents +list --folder` accepts `root` in any case and sends `root`. Any other non-UUID says the literal `root` is valid.
- `html-documents +list --q` that is empty or only whitespace is a usage error (exit 2) and sends no request. The schema already required `minLength` 1.

## 2.3.0

Organization HTML document library.

- New `html-documents +upload --file <path> --title <title> [--filename <name>] [--folder-id <id>]`: upload one local HTML file into the selected organization's document library. The stored filename is `--filename`, or the file's basename when that is one `*.html` or `*.htm` name with no `..` or slash; otherwise the server names the file from the title.
- `html-documents +list [--q <text>] [--folder root|<id>]` lists the organization's documents and its one-level folders. `--q` searches titles. Omit `--folder` for every document, pass `root` for documents in no folder, or pass a folder id.
- `html-documents folder +create --name <name>` creates one folder. Folders do not nest, and the request sends the name only. No idempotency key: after an unknown outcome, `+list` before retrying.
- `html-documents +install-defaults` copies the three built-in guides into the organization. Running it again does not add duplicates.

## 2.2.0

Declarative Agentic Campaign specs.

- New `agentic-campaign +apply-spec --campaign-id <id> --file spec.yaml`: one YAML/JSON file declares Personas and Topics under your own keys, Formats by key -> id, and Plans with their format x topic pairs, an optional exact member roster and an optional dated calendar (`schedule.rule` walks the pairs one per day; `schedule.cells` pins any day, optionally for one account). Without `--preview-token` it previews the diff and returns a token; with the token Museon accepts it (`status: accepted`) and applies it in the background, so preview again until `changed` is false. Re-applying the same file changes nothing; a changed day re-commits only that Plan. Applying generates nothing by itself.
- `ai-slideshow publish +create-schedule`, `+preview-schedule-plan`, `+submit-schedule-plan`, the managed-publishing skill and the task guide point multi-day Campaign calendars to `+apply-spec`.

## 2.1.0

Agentic Creative Campaign publish time and one-off Plan posts.

- `agentic-campaign +campaign-create` / `+campaign-update --publish-timezone <IANA>`: the Campaign publish time is `--preferred-publish-windows-json` read in this timezone for every member account (default `Asia/Shanghai`). Both may change while the Campaign is active; future slots that have not started generating move to the new time. The help no longer says config is setup-only.
- New `agentic-campaign plan +extra-post`: one more post for one Plan member outside the daily cadence (for example a missed day), from the Plan's current reference pairs, generated and published by Museon, idempotent per `--idempotency-key`.
- `ai-slideshow publish +create-schedule`, `+preview-schedule-plan` and `+submit-schedule-plan` explain Agentic Campaign accounts: a manual row becomes that day's Plan post and replaces the automatic post of the day unless it is publishing; pairs outside the Plan are rejected with `AGENTIC_PLAN_PAIR_NOT_IN_PLAN`; `plan +extra-post` adds a post on top. The managed-publishing skill and task guide say the same and ask to agree the publish time before admitting accounts.

## 2.0.1

Fixes from a production sweep of 2.0.0.

- One flag per id inside `campaign creator` and `campaign post`: the social account is `--creator-id` on every `campaign creator` command (`+get` and `+get-performance` took `--id`) and on `campaign post +list`; a post is `--content-id` on `campaign post +get` / `+get-performance` (they took `--id`). `--id` still answers there, hidden from help, with a deprecation warning in `warnings`.
- `campaign creator +list` answers one shape for UGC and tracking Campaigns: `data.items` (the same fields for either kind: `creator_social_account_id`, platform, handle, profile, followers, tier, how and when it was added, post figures), `data.source_kind` (`ugc` or `tracking`), `data.campaign`, `total`, `page`, `page_size`, `total_pages`, `has_more` and `meta`. It answered the service's raw page (`data.data.creators`).
- `campaign content +list` answers the same way (`data.items`, `data.source_kind`). On a UGC Campaign with no synced post for the filters, `next_steps` points at `campaign video +list`, its Content tab.
- `campaign format +list`, `campaign format-post +list` and `campaign analytics +get` need `--date-from` and `--date-to`, or `--all-time`, and say so before any request (`invalid_input`); without a window the service answered `analytics_date_range_required`.
- `campaign creator +add` / `campaign content +add` queue a background import and returned `ok` even when it later failed (an unsupported URL, say). They now say how to read the outcome (`next_steps`), and `--wait` (`--timeout`, `--poll-interval`) waits for it and reports each import in `data.imports` with every URL it could not read in `warnings`. New `campaign import +get --id <task_id>` reads an import's status, counts and per-URL failures later.

## 2.0.0

One `campaign` command group for both kinds of Campaign, UGC and content tracking. Breaking: `campaign-monitor` and the Campaign commands of `ugc` are removed, with no aliases.

- A Campaign has one id, and every command that addresses one takes it as `--campaign-id`, the Campaign's own commands included (`campaign +get --campaign-id`, `campaign +launch --campaign-id`; 1.x took `--id` there). The "monitor collection id" is gone from help, the guide and the Skills: it was always the Campaign's id.
- `campaign` is the Campaign itself and its figures: `+list` (both kinds and shared-in Campaigns, as the Campaigns page lists them; `--type ugc|tracking`, `--status`, `--search`, `--with-progress`), `+get` (the Dashboard header and the tracking record in one read), `+create`, `+launch` / `+pause` / `+resume` / `+complete` / `+archive` / `+restore` / `+rename`, `settings`, `staff`, `setup`, the figures (`+get-summary`, `+get-period-performance`, `+list-dimensions`, `+get-breakdown`), the Dashboard tabs (`video`, `roster`, `format`, `format-post`, `report`, `creator-tag`, `audience`, `settlement`, `payout`, `activity`), the organization's `analytics` and `payment` reads, and a Campaign's `creator` and `content` (posts).
- `campaign creator +add` / `+remove` and `campaign content +add` / `+remove` / `+bulk-remove` refuse a UGC Campaign with `invalid_input`, as the web does: its creators join through enrollments and its posts are counted through review (`ugc post +stop-counting`).
- `ugc` keeps the work with a UGC Campaign's creators. `ugc enrollment +list` takes `--trial-only`, `--creator-id` (a UGC creator) and `--detail` (the Operations tab's whole row, with contract and Discord state), replacing `campaign-monitor enrollment +list`. `ugc assignment +list` and `ugc creator-check +get` / `+list` moved from `campaign-monitor`.
- Dashboard reads address their routes by the Campaign id directly: the extra read that mapped a collection to its UGC Campaign is gone. The organization-wide reads (`campaign +list`, `campaign analytics +get`) need an organization (`museoncli org select` or `--organization-id`); they no longer fall back to the caller's operator organization.
- A removed name answers `ok: false`, `reason: invalid_command` (exit 2) with `error.replacement`, the command to use instead, whether it is run, passed to `museoncli schema`, or named as a group (`museoncli campaign-monitor`). `museoncli guide --search <old name>` finds its replacement. The command contract lists the removed names under each replacement as `removed_aliases`, so the Museon API still resolves a 1.x name.
- Skills: `museon-content-workflow-campaign-monitor` is now `museon-content-workflow-campaigns`. `museoncli setup` (and the automatic Skill sync) removes the old one when Museon installed it; a same-named folder of your own is left alone.

| 1.x command | 2.0 command |
| --- | --- |
| `campaign-monitor +list` | `campaign +list` |
| `campaign-monitor +get` | `campaign +get` |
| `campaign-monitor campaign +get` | `campaign +get` |
| `campaign-monitor agency-campaign +list` | `campaign +list` |
| `campaign-monitor +list-dimensions` | `campaign +list-dimensions` |
| `campaign-monitor +get-breakdown` | `campaign +get-breakdown` |
| `campaign-monitor +get-summary` | `campaign +get-summary` |
| `campaign-monitor +summary` | `campaign +get-summary` |
| `campaign-monitor +get-period-performance` | `campaign +get-period-performance` |
| `campaign-monitor +period-performance` | `campaign +get-period-performance` |
| `campaign-monitor +list-creators` | `campaign creator +list` |
| `campaign-monitor +creator-list` | `campaign creator +list` |
| `campaign-monitor +add-creators` | `campaign creator +add` |
| `campaign-monitor +creator-add` | `campaign creator +add` |
| `campaign-monitor +remove-creators` | `campaign creator +remove` |
| `campaign-monitor +creator-remove` | `campaign creator +remove` |
| `campaign-monitor +list-content` | `campaign content +list` |
| `campaign-monitor +content-list` | `campaign content +list` |
| `campaign-monitor +add-content` | `campaign content +add` |
| `campaign-monitor +content-add` | `campaign content +add` |
| `campaign-monitor +remove-content` | `campaign content +remove` |
| `campaign-monitor +content-remove` | `campaign content +remove` |
| `campaign-monitor +bulk-remove-content` | `campaign content +bulk-remove` |
| `campaign-monitor +content-batch-remove` | `campaign content +bulk-remove` |
| `campaign-monitor +get-creator` | `campaign creator +get` |
| `campaign-monitor +creator-get` | `campaign creator +get` |
| `campaign-monitor +get-creator-performance` | `campaign creator +get-performance` |
| `campaign-monitor +creator-performance-get` | `campaign creator +get-performance` |
| `campaign-monitor +list-posts` | `campaign post +list` |
| `campaign-monitor +post-list` | `campaign post +list` |
| `campaign-monitor +get-post` | `campaign post +get` |
| `campaign-monitor +post-get` | `campaign post +get` |
| `campaign-monitor +get-post-performance` | `campaign post +get-performance` |
| `campaign-monitor +post-performance-get` | `campaign post +get-performance` |
| `campaign-monitor +resolve-post` | `campaign post +resolve` |
| `campaign-monitor +post-resolve` | `campaign post +resolve` |
| `campaign-monitor video +list` | `campaign video +list` |
| `campaign-monitor video +get` | `campaign video +get` |
| `campaign-monitor roster +list` | `campaign roster +list` |
| `campaign-monitor format +list` | `campaign format +list` |
| `campaign-monitor format-post +list` | `campaign format-post +list` |
| `campaign-monitor report +get` | `campaign report +get` |
| `campaign-monitor creator-tag +list` | `campaign creator-tag +list` |
| `campaign-monitor audience +get` | `campaign audience +get` |
| `campaign-monitor payment +list` | `campaign payment +list` |
| `campaign-monitor payment-summary +get` | `campaign payment-summary +get` |
| `campaign-monitor settlement +get` | `campaign settlement +get` |
| `campaign-monitor payout +list` | `campaign payout +list` |
| `campaign-monitor activity +list` | `campaign activity +list` |
| `campaign-monitor agency-analytics +get` | `campaign analytics +get` |
| `campaign-monitor enrollment +list` | `ugc enrollment +list` |
| `campaign-monitor assignment +list` | `ugc assignment +list` |
| `campaign-monitor creator-check +get` | `ugc creator-check +get` |
| `campaign-monitor creator-check +list` | `ugc creator-check +list` |
| `ugc campaign +list` | `campaign +list` |
| `ugc campaign +create` | `campaign +create` |
| `ugc campaign +launch` | `campaign +launch` |
| `ugc campaign +pause` | `campaign +pause` |
| `ugc campaign +resume` | `campaign +resume` |
| `ugc campaign +complete` | `campaign +complete` |
| `ugc campaign +archive` | `campaign +archive` |
| `ugc campaign +restore` | `campaign +restore` |
| `ugc campaign +rename` | `campaign +rename` |
| `ugc campaign-settings +get` | `campaign settings +get` |
| `ugc campaign-settings +update` | `campaign settings +update` |
| `ugc campaign-staff +list` | `campaign staff +list` |
| `ugc campaign-staff +set` | `campaign staff +set` |
| `ugc campaign-setup +get` | `campaign setup +get` |

## 1.2.1

- `museoncli guide --search` finds the application approval task by 审批 / 审批报名 / 批准 (it only knew 审核报名, 通过报名, 拒绝报名).

## 1.2.0

Which command does a job: a task guide, short help at every level, and a compact, searchable schema.

- New `museoncli guide`. No argument lists the chapters and their tasks, one line each: 0 Start, 1 Run a UGC Campaign (in the order the work happens: create and set up, recruit, approve, contract, daily tasks and messages, content review, counting, client reports, settlement reads), 2 content tracking, 3 analytics and boards, 4 accounts, publishing and cloud phones, 5 AI image posts and Agentic Creative Campaigns, 6 research and media, 7 organization, Business Skills and routines. `museoncli guide <task-id>` returns the task's commands in order, each with its usage line (required flags), risk, whether it needs `--yes`, its summary and a one-line gotcha. `museoncli guide --search <words>` ranks tasks and commands by the user's words, in English or Chinese, and finds a renamed command by its old name. Topics cover which id goes where (UGC Campaign id vs monitor collection id, enrollment, creative, content), the three creator ids, the kinds of campaign, the confirmation rule, conflicts and retries, organizations and roles, failures, which of two similar commands to use, and every renamed command. It reads the task index bundled in the wheel: no login, no network.
- One source: `contracts/task-index.yaml` is written by hand; usage lines, risk and summaries come from the registry. `scripts/gen_task_index.py` renders it as the Agent Skill reference `museon-content-workflow-base/references/task-index.md`, `docs/guide.md` and `docs/llms.txt`; `--check` runs in CI and the release. A step that names a missing or renamed command fails the tests, and so does a new command that sits in no task and is not listed as unlisted with a reason (`hireaicreator` and `staff-ops` keep their own Skills).
- New release assets `guide.md` (the whole guide) and `llms.txt` (a short index following the llms.txt convention), next to `install.md`, for https://www.museon.ai/cli/guide.md and /cli/llms.txt.
- `museoncli schema --compact` lists name, usage line, risk, confirmation and summary without schemas or the authorization block (the whole catalog drops from about 524 KB to 190 KB; `schema ugc --compact` from 130 KB to 68 KB). `museoncli schema --search <words>` returns the best-matching commands in that form.
- `--help` says what each entry does at every level: every domain has a one-line description, every resource lists its actions, every action shows the first sentence of its summary, and the built-in commands have help.
- `campaign-monitor`: `--id` help and generated usage lines now say it is the monitor collection id from `campaign-monitor +list`, not the UGC Campaign id `ugc` commands take; social-account ids read `<social-account-id>` in generated usage lines.
- Skills: the base Skill starts with `museoncli guide`; `museon-content-workflow-campaign-monitor`'s description is shorter (what and when, under 300 characters) and points to the guide's chapters.

## 1.1.1

Fixes for what the production end-to-end run of 1.1.0 found. Each was checked against the server source before it was changed.

- `analytics board +get-data` no longer fails with 422 under the board's default post scope. The `/monitor-collection-sets/...` routes accept `link_status=linked` or no value; the CLI sent `not_excluded` for the `all` scope. It now sends `linked` for `approved` and nothing for `all`, as the board page does. (`campaign-monitor` Dashboard reads use a different server that does accept `not_excluded`; they are unchanged.)
- `campaign-monitor +get-breakdown --by source-video`: a Tracking Campaign can be broken down by source video as well as by creator tag.
- `campaign-monitor +get-creator` and `+get-creator-performance`: `--id` is the creator's social account id, and the help now says so (it read "campaign monitor ID"). `+get-creator-performance` needs both `--date-from` and `--date-to` (inclusive, at most 180 days, as the server enforces); without them the CLI now fails with `invalid_input` and says why instead of passing on an unexplained 422.
- `ugc delivery-target +create` / `+update` no longer send `sets_campaign_start`, and the `--sets-campaign-start` flag is gone: the server removed it when the Campaign start day was decoupled from delivery targets. A target is `--target-views`, `--target-posts`, `--target-creators`, `--start-date`, `--due-date`; its dates never move the Campaign's start day, which is a separate setting. The dry run no longer reports `started_on`.
- `social-account +unbind --dry-run` no longer claims to read the account. No organization-addressed read returns the bound-account row (the account list takes a workspace), so the dry run only validates and echoes the id, and the description says so. Without `--yes` the command now refuses with `confirmation_required` and no preview.
- `ugc pay-rate +create` / `+update` check the server's pay-rate pairings before any request, in the dry run too: a `video-content` rate needs a `description`, a `lifetime-views` rate needs `min_creator_views`, `base_fee_cents` goes with `base_rate_mode: per_video`, `retainer_cents` and `retainer_videos_per_month` with `monthly_retainer`, `cpm_cents` with `cpm_enabled`. Before, the dry run accepted a rate the server then refused with a bare 422 `invalid_state`.
- `ugc campaign +launch` / `+pause` / `+resume` / `+complete` / `+archive` / `+restore` / `+rename` accept `--campaign-id` as well as `--id`. `ugc campaign +restore --dry-run` reports `after: "draft or complete"` (the status the Campaign was archived from) instead of `null`. `ugc client-report +get` accepts `--id` as well as `--report-id`.

## 1.1.0

The CLI covers what the web reads and does day to day (settlement and money writes excepted): task, enrollment, review, messaging, recruiting, Campaign setup, analytics boards, client reports, broadcasts and reminders, plus organization-addressed account, slideshow review and collection routes. Every command that needs `--yes` follows one confirmation rule.

### Read what the web shows (coverage batch 1)

New read commands, each calling the route the web page already calls, addressed by the organization (`X-Organization-Id`); what a login may read is the server's decision, as in the browser. Agent Skill: `museon-content-workflow-campaign-monitor` → `references/organization-reads.md`.

| Command | Route | Who reads it |
| --- | --- | --- |
| `ugc task +list` | `GET /api/v2/ugc/agency/{org}/tasks` | owner/admin every Campaign's tasks, operator assigned Campaigns', member reads |
| `ugc task-summary +get` | `GET /api/v2/ugc/agency/{org}/tasks/summary` | same |
| `ugc task +get` | `GET /api/v2/ugc/tasks/{id}` and `.../events` | same |
| `ugc campaign-settings +get` | `GET /api/v2/ugc/campaigns/{id}` | anyone who sees the Campaign (payscales and contract for its team) |
| `ugc campaign-staff +list` | `GET .../campaigns/{id}/staff` | owner, admin, the Campaign's operators |
| `ugc delivery-target +list` | `GET .../campaigns/{id}/targets` | same |
| `ugc payscale +list` | `GET .../campaigns/{id}/payscales` | same |
| `ugc contract-template +get` | `GET .../campaigns/{id}/contract-template` | same |
| `ugc discord-server +get` | `GET .../campaigns/{id}/discord/guild-link` | same |
| `ugc dm-rule +list` / `ugc dm-automation +list` | `GET .../campaigns/{id}/dm-rules`, `/dm-automations` | same |
| `ugc campaign-setup +get` | all of the above at once; unreadable sections under `unavailable` | per section |
| `ugc message +list` | `GET /api/v2/ugc/enrollments/{id}/conversation` | owner, admin, the Campaign's operators |
| `ugc enrollment +get-contract` | `GET /api/v2/ugc/enrollments/{id}/contract` | same |
| `ugc creator +list` / `+get` | `GET /api/v2/ugc/agency/{org}/creators[/{id}]` | operating organization's owner, admin, operators |
| `ugc client-report +list` / `+get`, `ugc client-report-config +get` | `GET /api/v2/ugc/agency/campaigns/{id}/client-reports` | operating organization's owner, admin, the Campaign's operators |
| `analytics board +list` / `+get` | `GET /api/v1/analytics-dashboards[/{id}]` | every member |
| `analytics board +get-data` | the board's `/monitor-collection-sets/...` reads (trends, core metrics, content, creators) | every member |
| `organization member +list` | `GET /api/v1/organizations/{org}/members` | owner, admin, operator |
| `organization billing +get` | `GET /api/v1/billing/organizations/{org}/overview` | owner, admin |

- New domains `analytics` and `organization`.
- `campaign-monitor agency-campaign +list` and `agency-analytics +get` now read the organization the command acts in instead of always the operator organization: a brand organization lists its own Campaigns and those shared into it, as the web's Campaigns page does. Without a selected organization they still read the caller's operator organization; with neither they fail with `missing_organization` (was `forbidden`).
- The `campaign-monitor` settlement, payout, enrollment and creator-check commands work for a brand organization on a Campaign shared into it at the operator tier, as the web shows them (needs the server change of museon D-114). Their descriptions now name who reads them instead of "Agency team only".
- Not available to the CLI because the server serves them to a signed-in browser only: the team's work log, the creator directory's insights and a creator's history, partners, Campaign and account shares, and the organization's signature.

### Organization-addressed object routes (coverage batch 7)

The server now resolves the workspace from the organization (`X-Organization-Id`) for these routes, so the CLI covers what batch 6 had to leave out. No workspace is sent; bodies that only held it are `{}`.

- `social-account +sync --profile-id` (one Late profile), `+sync-all` (your landing workspace in the organization only) and `+unbind --account-id` (the bound-account row id; destructive: `--dry-run` previews, `--yes` runs). Owner, admin or operator.
- `ai-slideshow publish +schedule-approve --account-id --schedule-item-id` (staff only) and `+retry-failed --task-id` (`--yes` sends the server's `confirm_no_duplicate`; without it a preview).
- `ai-slideshow review +approve` / `+unreview` / `+reject` / `+retry` / `+adjust --instruction --annotations-json` for AI image post review, by generation id. Owner, admin or operator.
- `media collection +create --name`: creates a collection in the selected organization.
- Changed: `ugc campaign +create` now calls `POST /api/v2/ugc/organizations/{organization_id}/campaigns` (same body) and no longer reads the organization's default workspace; the server picks where the Campaign lives (the product's workspace, else the organization's default). Its dry run no longer lists the organization name in `data.organization` (the envelope still carries it).
- Changed: `ugc client-report` and `ugc client-report-config` send `organization_id` in the query instead of `agency_workspace_id`.

### Campaign lifecycle, setup, Formats and personas (`ugc`)

Agents can now create and run a Campaign end to end, through the routes the web's new-Campaign page, Campaign header, setup page and /formats page call. Every write reads the live state on `--dry-run` and writes nothing; writes that reach people outside, end or delete something also need `--yes`. Writes carry the route's compare-and-set token (`--expected-status`, `--expected-updated-at`, `--expected-version`), from the caller's earlier read or the read the command makes just before writing.

- Lifecycle: `ugc campaign +create` (UGC in operating-team organizations, or tracking; a draft on TikTok, Instagram, YouTube and Facebook, as the web creates it), `+launch` (`--yes`; the dry run shows `launchability`), `+pause`, `+resume`, `+complete` (`--yes`), `+archive` (`--yes`), `+restore`, `+rename`.
- Setup: `ugc campaign-settings +update` (approval and join mode, budget cap, post grouping, Format mode, platforms, Discord onboarding, `--settings-json` for languages, countries, stay/warmup/trial rules, content intake and the apply form, `--platform-pay-rules-json`; the whole settings object is written back with only those fields changed), `ugc campaign-staff +set` (PMs and OPs), `ugc delivery-target +create/+update/+delete`, `ugc contract-template +set` (default or custom; the dry run returns the filled preview), `ugc payscale +create/+update/+delete`, `ugc pay-rate +create/+update/+delete` (the dry run prices a video under the rate), `ugc discord-server +set/+initialize/+remove`, `ugc dm-rule +create/+update`.
- Formats (脚本, `brief`): `ugc brief-library +list/+get/+create/+update/+archive/+copy` for the organization library, and `ugc brief +create/+link/+unlink/+copy` inside a Campaign. Creates send an idempotency key and return it.
- UGC personas: `ugc persona +list/+create/+update/+delete` (not the `ai-slideshow` personas).
- The campaign-monitor Skill gains `references/ugc-campaign-setup.md`.

### Settings and account housekeeping (coverage batch 6)

New commands over the routes the web app already calls. Each addresses the organization only (`X-Organization-Id`); the server decides who may run it.

- `artifacts +list` / `artifacts +get`: list the organization's artifacts (page, search, `--all`) and read one (Markdown or download URL). Any organization role.
- `media collection +list` / `+get` / `+list-media`: the organization's media collections and the media in one. Any organization role.
- `media collection +update` (rename) and `+add` (up to 100 media; already-present media are skipped): owner, admin or operator.
- `media collection +delete` and `+remove` (media out of a collection) are destructive: `--dry-run` reads the collection and writes nothing, `--yes` runs. `+remove` reports `data.removed` and `data.failed` per media.
- `social-account tag +set` / `+add` / `+remove`: change an account's organization tags; `--dry-run` shows before and after. `+add` / `+remove` read and write back the full set (no server version check). Owner, admin or operator.
- `ai-slideshow cta-target +list` / `+create` / `+update` (staff only on the server) and `+retire` (owner, admin or operator; needs `--yes`): a product's CTA targets.

Not added, because the API refuses an API key: organization members (invite, role, Campaign scope, removal), partner organizations, Campaign and account shares, the organization signature (all signed-in session only). Social account sync and unbinding, scheduled-item approval, failed-publish retry, AI image post review and creating a media collection followed in batch 7. The API has no artifact delete.

### One confirmation rule

- Every command that needs `--yes` follows the same rule: without `--yes` it fails (`ok: false`, `reason: confirmation_required`, exit 1) and writes nothing; a command whose dry run reads live state carries that dry run as `preview` (`data`, `warnings`, `next_steps`). Only an explicit `--dry-run` returns the preview as a success. The board, client report, broadcast, reminder and auto-nudge commands used to return the preview as a success when `--yes` was missing; they now refuse like every other command, so an Agent never reads an unconfirmed send as done.

### Boards, client reports, broadcasts and reminders (coverage batch 5)

The writes the web makes, through the same routes.

- New `analytics` domain. `analytics board +create` makes a multi-Campaign board in the selected organization (1 to 10 Campaigns of one type, `mixed` for UGC and tracking together, optional opening filters); `+update` renames it or changes its filters (dates, platform, post scope, accounts, thresholds, metrics, chart mode; only the ones passed); `+set-source` replaces its Campaigns; `+delete` deletes it (`--yes`). The public share link stays in the browser: the server opens and closes it for a signed-in person only.
- `ugc client-report`: `+create` (generate the daily, weekly, monthly or wrap-up report of a date's period), `+update` (title or Markdown, guarded by the report revision), `+regenerate`, `+refresh` (`--dry-run` returns the server's proposed figure changes; `--keep-change` keeps one), `+approve`, `+skip --reason`, and `+request-review` / `+send` (`--test` to your own chat with Mel), which post to Feishu and take `--yes`. Actions carry the report revision, the settings version and an idempotency key per revision, so a rerun never sends twice. `ugc client-report-config +update` changes which reports run, their times, weekly day, timezone, data scope, language, client and internal groups, owner and reviewer (guarded by the settings version). The CLI names the operator organization in the `organization_id` query.
- `ugc broadcast`: `+audience`, `+list`, `+get`; `+create` and `+update` write a draft (all or some private channels, direct messages, public channels, personas); `+send`, `+schedule`, `+retry`, `+withdraw` and `+discard` take `--yes`; `+unschedule`. Files are attached in the browser.
- `ugc reminder`: `+get`, `+update` (the Campaign's own reminder policy; `inherit` falls back to the organization's; guarded by `expected_updated_at`), and for MuseOn staff `+test` (`--yes`) and `+subscribe`. `ugc reminder-delegation +create` / `+cancel` (`--yes`, staff). `ugc auto-nudge +get` / `+update` (`--yes`): which creator checks trigger an automatic Discord nudge, on which days and at what time; `--off` stops it.
- Commands that send something or cannot be undone take `--yes`; without it they fail with `confirmation_required` and carry their dry run (what would be sent, to whom, and anything blocking it) as `preview`, so the Agent can show the user before asking. `--dry-run` returns the same preview as a success.

### Day-to-day UGC operations (coverage batch 2)

Run a UGC campaign day to day: the task center, the roster, creator messages, content review and counting, recruiting. Every command calls the route the web calls, with its compare-and-set and idempotency inputs. Agent Skill: `museon-content-workflow-campaign-monitor` → `references/ugc-operations.md`.

- Tasks: `ugc task +claim`, `+release`, `+comment`, `+set-due`, `+set-assignees`, `+defer-reminder`, and `+run-action` (any of the task's own actions: approve, reject, attach, skip, resend, send...; fills the attribution card version and application revision like the web; other inputs in `--fields-json`).
- Roster: `ugc enrollment +approve`, `+reject` (`--note` goes to the creator, `--ban`), `+admit` (`--warmup-not-ready`), `+pause`, `+resume`, `+remove` (up to 1000), `+set-persona` (up to 200), `+set-payscale`, `+graduate-trial`. Each reads the roster row first and compare-and-sets on its status / `updated_at`; the web's remove, admission and graduation blockers refuse before any write.
- Creator messages: `ugc enrollment +nudge`, `+bulk-nudge` (preview counts creators per check), `ugc message +send` (project conversation, or `--creative-id` for a message about a video pushed to Discord), `+resend-card`, `+retry`. Messages carry an idempotency key; the CLI makes one when left out and returns it for a safe retry.
- Content review and counting: `ugc creative +review`, `+set-counting`, `+merge`; `ugc post +stop-counting` (up to 100), `+split`; `ugc feedback-thread +create`, `+reply`, `+set-status`.
- Recruiting: `ugc recruit-link +list`, `+create` (invite or `--kind discover`), `+update`, `+revoke`; `ugc invitation +list`, `+create`, `+resend`, `+revoke`.
- Anything that reaches the creator or cannot be undone from the CLI is `destructive` and needs `--yes`. A command whose dry run reads live state (`dry_run_reads_server`) now answers a missing `--yes` with `confirmation_required` plus `preview` (its dry run's `data`, `warnings` and `next_steps`) instead of a bare refusal; `ugc assignment +withdraw`, `media collection +delete` / `+remove` and the `ugc` Campaign setup commands that need `--yes` get the same preview.

## 1.0.1

Know which version runs and how to upgrade it.

- Every command's JSON carries `_notice.update` while a newer stable release exists that this installation did not install: `{current, latest, install_method, upgrade_command, changelog_url, message}`. `message` is one sentence for the Agent to pass on, e.g. "Museon CLI 1.0.1 is outdated (latest 1.1.0). Tell the user to run: …". An interactive terminal also gets one stderr line, at most once a day: `Museon CLI 1.0.1 → 1.1.0 available. Upgrade: <command>  Changes: <url>`. Pipes, CI and `MUSEONCLI_UPDATE_CHECK=0` get no line; the JSON notice stays unless checks are disabled.
- After the CLI upgrades itself, the next output carries `_notice.updated {from, to, changelog_url, highlights}` once, and a terminal gets `Museon CLI upgraded 1.0.0 → 1.0.1. Changes: <url>` once.
- The CLI names how it was installed (`install_method`): `uv_tool` (official; upgrades itself), `pipx`, `uv_pip`, `pip` or `other` (notice with the matching upgrade command), `source` and `managed` (a source checkout or a host runtime such as Mel's sandbox: no notices, their owner updates them).
- Installs that cannot upgrade themselves now learn the latest release too, without ever making a command wait: commands read a cache, and when it is older than 15 minutes a detached background process refreshes it, so the notice appears from the next command on. `version` and `upgrade` ask GitHub directly. A failed check never fails a command. The uv tool check is unchanged.
- pip, pipx and other non-uv installs used to count as host-managed. They no longer do, so Agent Skills that `museoncli setup` installed for them are now kept in sync like the uv tool's (`_notice.skills`).
- `museoncli version` adds `current`, `latest`, `install_method`, `upgrade_command`, `changelog_url` and `update_status` (`data.update` is unchanged).
- New `museoncli upgrade`: an official uv tool install verifies and installs the latest release (also when `MUSEONCLI_UPDATE_CHECK=0`) and reports `status: upgraded`; other installs get `status: manual` with the command to run; `current` and `managed_externally` say so. A release check that cannot reach GitHub is `network_error` (retryable).
- Command contract 1.0.1: `catalog.cli` lists `version` and `upgrade`, and `schemas` has their entries (`museoncli schema version`), including the `_notice` shape. Domain commands are unchanged.
- The base Skill tells Agents to relay `_notice.update` once after the task and offer `museoncli upgrade`. The `cli_outdated` (HTTP 426) fallback hint points at `museoncli upgrade`.

## 1.0.0

Organizations only. MuseOn addresses organizations; workspaces are internal storage and are gone from the CLI. This release removes the workspace aliases that 0.25 kept and makes every request outside `agentic-campaign` and `hireaicreator` address the organization alone. It has no backward compatibility with the workspace surface.

### Breaking changes

| Before (0.25 and earlier) | Now (1.0.0) |
| --- | --- |
| `museoncli workspace list` | `museoncli org list` |
| `museoncli workspace current` | `museoncli org current` |
| `museoncli workspace select --id <workspace-id>` | `museoncli org select --id <organization-id>` (or `--name <exact name>`) |
| `--workspace-id <workspace-id>` on a command | drop it; `--organization-id <organization-id>` addresses another organization for one call |
| `workspace_id` in `--args-json` / `--args-file` | drop it |
| envelope `.workspace` | envelope `.organization` (`{id, name}` or `null`) |
| `auth status` / `auth login` / `auth finish` `.workspace` | `.organization` |
| `whoami` `.workspaces`, `.default_workspace_id`, `.default_workspace_name` | `.organizations`, `.default_organization_id`, `.default_organization_name` |
| `ai-slideshow asset +list --scope workspace` | `--scope organization` |
| `cloud-phone recovery +preview` / `recovery-job +create` `--scope workspace` | `--scope organization` |
| contract `authorization.workspace_bound` | `authorization.organization_bound` |
| contract `schema_version: 2` | `schema_version: 3` |

- `museoncli workspace ...` and `--workspace-id` are unknown: a usage error (exit 2). A `workspace_id` key in structured input is refused before any request (`invalid_input`).
- No request from these commands carries `workspace_id` (query, JSON body or upload form) or a workspace header; each carries `X-Organization-Id` for the selected organization or `--organization-id`. This covers every domain except the two below: `ai-slideshow`, `artifacts`, `campaign-monitor` (including the payments reads), `cloud-phone`, `content-analysis`, `media`, `publish`, `research`, `routines`, `skills`, `social-account`, `staff-ops` and `ugc`.
- `ugc campaign +list` always reads the organization's UGC campaigns; the `/ugc/workspaces/{id}/campaigns` route is no longer used.
- `media +upload --media-type file` and `media +generate` no longer require a `workspace_id` in the server's receipt; a receipt is proven by its artifact, task and media ids.
- `social-account +connect-adb`: the ADB relay renews the phone lease in the organization the command addressed (`--organization-id` when given), not in a workspace.
- Config: a pre-0.25 `workspace` block still migrates to its organization when it names one, and is then dropped from `~/.museoncli/config.json`; the CLI no longer writes it. A 0.22-era block without an organization selects nothing: run `museoncli org select`.
- Command contract: no input schema outside the two groups declares `workspace_id`, no output schema declares `workspace`, and `workspace_bound` is gone from their `authorization`.

### Unchanged: agentic-campaign and hireaicreator

These two groups keep their 0.25 behaviour until they move to organizations. hireaicreator commands still take the deprecated `--workspace-id` (and `workspace_id` input), send it when given and print the stderr notice; both groups' envelopes keep the `workspace` key; their contract entries are byte-for-byte the 0.25 ones. `org list` rows keep the server's `default_workspace_id`, which `hireaicreator actor +preview-assign --target-workspace-id` reads. All of it lives in `museoncli/domains/_legacy_workspace.py`.

### Server compatibility

- Requires the Museon API whose Agent CLI routes are organization-only and ignore `workspace_id` (Museon-AI/museon). Commands that still need a workspace on the server side are listed in the release PR.
- Once that API is live it rejects CLIs older than 1.0.0 with HTTP 426 `cli_outdated` and the upgrade command; upgrade with `uv tool upgrade museoncli`.

## 0.25.0

MuseOn has organizations only: your organization role and Campaign scope decide what you can see and change. The CLI now addresses an organization instead of a workspace.

- New `museoncli org list | current | select --id <organization-id> | --name <name>`. `org list` returns each organization with your `role` (owner/admin/operator/member), `campaign_scope` (all/chosen) and `is_default`. The selection is stored in `~/.museoncli/config.json` as `organization {id, name}`.
- Every API request (`/api/v1` and `/api/v2`, uploads and downloads included) carries `X-Organization-Id` for the selected organization. Any domain command takes `--organization-id` to address another organization for one call. The CLI no longer picks a workspace: the server resolves it from the organization. `X-Museon-Workspace-Id` is no longer sent; `X-Museon-Organization-Id` (usage attribution) is unchanged.
- `whoami` adds `organizations[]`, `default_organization_id` and `default_organization_name`; against an older server the CLI derives them from `workspaces[]`. `auth login` / `auth start` request the selected organization (`requested_organization_id`) and store the approved one.
- `ugc campaign +list` reads the organization's UGC campaigns across all its workspaces (`/ugc/organizations/{id}/campaigns?campaign_type=ugc`; `--status archived` lists archived ones instead of live ones); `--workspace-id` keeps the workspace route. `campaign-monitor payment +list` and `payment-summary +get` address the organization through the header alone.
- Output envelopes gain an `organization` key next to `workspace`. `workspace` stays until 1.0 but is only set when `--workspace-id` was given.
- HTTP 426 `cli_outdated` reads the same on every route (agent-cli, `/api/v2`, uploads): `reason: cli_outdated`, a message with the minimum version, and `error.hint` with the upgrade command. HTTP 409 `organization_workspace_mismatch` is explained in `error.message`.
- Command contract: `authorization.organization_bound` (with a deprecated `workspace_bound` mirror), roles `organization_member` / `organization_admin_or_staff`, resource policy `server_evaluated_organization_and_resource_access`. Every input schema that has `workspace_id` marks it deprecated and adds an optional `organization_id`.

### Migration

| Before (0.24 and earlier) | Now |
| --- | --- |
| `museoncli workspace list` | `museoncli org list` |
| `museoncli workspace current` | `museoncli org current` |
| `museoncli workspace select --id <workspace-id>` | `museoncli org select --id <organization-id>` |
| `--workspace-id <workspace-id>` on a command | drop it, or `--organization-id <organization-id>` |
| envelope `.workspace` | envelope `.organization` |

- `workspace list | current | select` and `--workspace-id` keep working as deprecated aliases until 1.0. Each use prints a one-line notice on stderr and adds it to `warnings`. `workspace select` selects that workspace's organization.
- The selected workspace is no longer a default. A script that relied on it now acts in the selected organization; pass `--workspace-id` only to keep the old addressing during the transition. A workspace from another organization than the addressed one is refused with 409 `organization_workspace_mismatch` (exit 5).
- Existing configs migrate on read: a 0.23/0.24 `workspace` block selects its organization. The block itself is left untouched so an older CLI can still read the file, but it is never used to address requests. A config written by 0.25 stays readable by 0.22–0.24, which ignore `organization`.
- Requires the Museon API that accepts `X-Organization-Id` and resolves workspaces from organizations (Museon-AI/museon, organization phase 1). Against an older API, `/agent-cli` commands fall back to the key's default workspace as before; `/api/v2` commands (agentic-campaign, hireaicreator, ugc) need the new API or an explicit `--workspace-id`.

## 0.24.0

- 自动升级同样覆盖 `setup` 装过的 Agent Skills：发现本机为 Codex / Claude Code / Cursor 安装的 Museon Skills 与当前 CLI 自带版本不一致（含 CLI 自动升级后）时自动同步，并在该次命令的 JSON（成功、失败和大结果清单）里带 `_notice.skills.updated`，提醒 Agent 重读 Skill。同步失败或 `MUSEONCLI_UPDATE_CHECK=0` 时不写入，改为每条命令带 `_notice.skills.command` 提示手动运行 `museoncli setup`。没跑过 setup 的 Agent 不处理；托管 runtime 和源码环境不检查。

## 0.23.0

- 官方 `uv tool` 安装默认在执行命令前检查稳定版并自动升级，校验官方 wheel 的 SHA-256，再用新版继续原命令。普通检查缓存 15 分钟，`version` 强制检查并报告状态；并行命令共享升级锁。源码和托管 runtime 由各自发布流程更新。
- `MUSEONCLI_UPDATE_CHECK=0` 保留固定版本/离线用法；检查不可用时明确提示，已发现新版但升级失败时停止业务命令。升级不修改登录或 workspace，不会重复执行写操作。
- 修复 `hireaicreator video +list --publishing-account-ids a,b,c` 静默返回空的问题。共用解析器的 ID 数组 flag 支持 CSV、重复和混合输入，拆分后仍执行原数量/元素校验；JSON 数组保持原语义。

## 0.22.3

- `social-account +create-connect-link --platform youtube` creates a YouTube self-authorization link. The Museon API already accepts `youtube`; the CLI's platform list did not.
- `publish post +schedule` help no longer cites a 2-per-day, 120-minute limit; the Museon API applies neither to manually scheduled media.

## 0.22.2

- `social-account +connect-adb` (alias `+adb-connect`) waits for a cold cloud phone: when the Museon API answers `CLOUD_PHONE_BOOTING`, it backs off and asks again for up to 110 seconds in total, without starting the phone twice. After that it returns the same error, still `retryable`. Requires the Museon API change that introduces the code (Museon-AI/museon#6973); against an older API it behaves as before.

## 0.22.1

- `campaign-monitor payment +list` and `payment-summary +get` accept `--workspace-id`, like every other workspace command; they read the selected workspace only before.
- Payments are the Agency team's: the Brand View has no Payments page, and these two commands now answer the team only (with the Museon API change that removes Brand access).

## 0.22.0

- New `ugc` domain lets an operator's agent read and edit UGC briefs through the UGC workbench (`/api/v2/ugc`), with the operator's own API key and the same workspace role as the web app:
  - Reads: `ugc campaign +list`, `ugc enrollment +list`, `ugc brief +list/+get/+progress`, `ugc creative +list` (`--brief-id none` lists creatives with no brief).
  - Writes: `ugc creative +set-brief/+apply-default-briefs`, `ugc brief +update/+upload-media`, `ugc assignment +create/+update-terms/+withdraw`.
- Human in the loop: the workbench never asks for confirmation, so the agent does. A new `CommandSpec.dry_run_reads_server` field makes `--dry-run` run the executor, which reads live state (what changes, how many creators are working on the brief, whether the caption rule changes), writes nothing, and returns `warnings` and `next_steps` telling the agent what to ask the user. `brief +update --notify` asks the server to send each creator on a live assignment a "Your brief was updated" card.
- The campaign-monitor skill and the base skill's routing table gain the `ugc` command map.
- Requires the Museon API with Museon-AI/museon#6687 (the `notify` field and `POST /campaigns/{id}/creatives/default-briefs`) deployed.

## 0.21.0

- New Campaign Dashboard reads under `campaign-monitor`, each calling the route the web Dashboard calls for the same figures, so a login reads exactly what it sees in the browser:
  - Both views: `campaign +get`, `video +list` / `+get` (UGC videos with their review status; detail, summary, daily and insights), `roster +list` (By Creator), `format +list`, `format-post +list`, `report +get --widget cumulative-views|content-tiers|creator-countries`, `creator-tag +list`, `audience +get` (by day), `payment +list`, `payment-summary +get`.
  - Agency team only: `agency-campaign +list [--with-progress]`, `agency-analytics +get`, `audience +get --by period`, `settlement +get`, `payout +list`, `activity +list`, `enrollment +list`, `assignment +list`, `creator-check +get` / `+list`.
- `--id` is the campaign as `campaign-monitor +list` returns it; UGC routes resolve the UGC campaign with one read, Agency-wide reads take the caller's Agency from `/ugc/agency/me`. These commands are not bound to the selected workspace.
- The campaign-monitor skill gains the Dashboard command map (`references/dashboard.md`).
- No API change is required to call them. The Museon API change that holds Brand members, read grants and share links out of the Agency-only routes, and holds CLI keys to their approved workspaces, ships separately.

## 0.20.0

- Campaign summaries and post lists now accept `--timezone`, so daily reports use one publication calendar across summaries, breakdowns and post drilldown.
- Post lists now expose `--brief-id`, `--persona-id`, `--ugc-creator-id` and `--review-status approved|awaiting-review` for UGC fulfillment drilldown.
- The Campaign workflow explains fulfillment identity, approval buckets, observation coverage and the distinction between local publication dates and UTC observed snapshot deltas.

## 0.19.0

- New `campaign-monitor +get-breakdown --id --by brief|persona|tag|creator-tag [--link-status linked] [--date-from] [--date-to] [--platform] [--timezone]`: groups a campaign's counted posts by one dimension, from `GET /agent-cli/campaign-monitors/{id}/breakdown`. The campaign type decides the menu and the default (`ugc`: brief; others: creator-tag). Rows are value / unassigned / awaiting_review with posts, creators, measured_posts, metric sums and median_views; tags overlap.
- The flag is kebab-case (`creator-tag`); the API takes the dimension as `+list-dimensions` names it (`creator_tag`).
- The campaign-monitor skill's analysis order gains the breakdown step: report unassigned and awaiting_review before per-brief numbers, compare on median.
- Requires the Museon API with `GET /agent-cli/campaign-monitors/{id}/breakdown` deployed.

## 0.18.0

- New `campaign-monitor +list-dimensions`: the campaign's type, its post scopes, and its dimensions (`ugc`: brief with its persona, persona, tag; other types: `creator_tag`), from `GET /agent-cli/campaign-monitors/{id}/dimensions`.
- New `--link-status linked` on `campaign-monitor +list-content` and `+list-creators`, matching the Campaign page's Approved scope.
- The campaign-monitor skill gains the analysis order: dimensions first, then the scope, coverage before per-brief numbers, tags overlap.
- Requires the Museon API with `GET /agent-cli/campaign-monitors/{id}/dimensions` deployed.

## 0.17.1

- `hireaicreator video +create-from-upload` documents `scheduled_at`: omit it or pass null and the video stays `approved` and never publishes until `video +bulk-schedule` gives it a time. There is no publish-now value; pass a time a few minutes ahead to publish soon. The command now warns and lists the video IDs it left unscheduled.
- No API change is required.

## 0.17.0

- New staff commands for social app versions on cloud phones:
  - `cloud-phone app +list` reads installed and team-pinned versions of YouTube, Facebook, Instagram and TikTok live from up to 50 phones (`--phone-id`) or accounts (`--account-id`). Each app reports `current`, `outdated`, `ahead`, `installing`, `missing` or `unpinned`.
  - `cloud-phone app-upgrade +preview` shows which phones an upgrade would move up to the team's pinned version and why others are skipped; nothing changes.
  - `cloud-phone app-upgrade +create` upgrades outdated apps to the pinned version in the background (never downgrades or installs a missing app). It needs `--yes` and an idempotency key; a retry with the same key never upgrades a phone twice. Follow progress by rerunning `cloud-phone app +list`.
- `publish job +list` and `+get` return each job's `delivery`: `stage` (`verifying` means the publishing service already reported and Museon is confirming the post on the platform until `verification.deadline_at`), the service's own report as `upstream`, and `verification`. It is null for older jobs.
- Requires the Museon API with `GET /agent-cli/cloud-phones/apps`, `POST /agent-cli/cloud-phones/app-upgrades/preview`, `POST /agent-cli/cloud-phones/app-upgrades`, and `delivery` on publish jobs.

## 0.16.0

- `social-account +connect-adb` routes ADB through a local relay. Museon now shuts down a cloud phone whose lease nobody renews; the relay renews it at most once a minute while ADB traffic flows and exits after 15 minutes without ADB traffic, so a phone stays on while a script or agent operates it and shuts down about 15 minutes after the last ADB command. An open but idle ADB connection sends no traffic and does not keep the phone on. The returned serial is the relay's local address (`127.0.0.1:<port>`); a later `+connect-adb` for the same account reuses it.
- New `social-account +renew-phone-lease`: keeps an account's cloud phone on for 15 more minutes. The relay runs it; scripts that hold ADB some other way can run it themselves.
- Requires the Museon API with `POST /agent-cli/social-accounts/{account_id}/phone-lease`.

## 0.15.0

- 新增员工云机与 IP 管理：查询、批量添加、检测、分组、供应商、换 IP、待处理事项及资源回收。
- 连接凭据仅导出至受保护的本地文件；批量操作保留逐项失败，查询显示数据更新时间。

## 0.14.0

- `publish post +schedule` takes an optional `music_url` per item: a TikTok post link (`/video/<id>` or `/photo/<id>`) whose sound the cloud phone reuses as the post's background music, like "use this sound". Sound pages (`/music/...`), short links and bare IDs are rejected before any upload. Accounts not on a cloud phone publish without it; an item without it keeps the cloud phone's random sound.
- Uses the existing `bgm_config.ref_video_id` of `POST /api/v2/pool-accounts/publish`; no new API is required.

## 0.13.0

- `publish post +schedule` publishes TikTok photo sets: an item takes `image_files` (local images, uploaded in order) or `image_media_ids` (1-30 images; the first is the cover) instead of a video `file` / `media_id`. Photo sets publish to TikTok accounts on a GeeLark cloud phone; `product_id` stays video-only. Retries reuse each uploaded image under the same idempotency key.
- Requires the Museon API that accepts `image_media_ids` on `POST /api/v2/pool-accounts/publish`.

## 0.12.0

- New `publish` domain: publish finished videos to the social accounts bound to a workspace, without HireAICreator campaigns.
  - `publish account +list` lists the workspace's bound accounts (filter by platform and device kind).
  - `publish post +schedule` uploads local videos (or reuses media IDs) and schedules each on the chosen accounts with a caption, at a scheduled time or `now=true`. It sends an idempotency key: a retry reuses uploads and the server returns the batch it already accepted instead of posting twice. Resend the same input unchanged when retrying.
  - `publish job +list`, `+get` and `+cancel` read and cancel the resulting publish jobs.

## 0.11.0

- Breaking: `hireaicreator video +publish-local` and `hireaicreator video +create-from-upload` require `campaign_id`. Uploaded videos without a campaign published but never reached the Campaign dashboard or Campaign sync, and a campaign cannot be assigned after creation. Requests without one are rejected before any network call; look the id up with `workspace select --id <workspace>` followed by `agentic-campaign +list --all`.
- `video +publish-local` binds the campaign to the idempotency key. Receipts written by earlier versions stay readable, and a batch submitted before this change whose outcome is unknown is replayed with its original request first.

## 0.9.1

- `hireaicreator plan +create` accepts optional `generation_options` in structured JSON, including `compshare-h3`, video duration, audio, image settings, and Actor reference image media IDs.
- Provider model IDs retain their original spelling when sent to the API.

## 0.8.2

- `hireaicreator account +list` takes a repeatable `--tags` to filter by workspace account tags (any match); tags must not contain commas.

## 0.8.1

- Fix: `--all` now works on commands whose records sit one level deeper (`data.data.<records>`), e.g. `campaign-monitor +list-creators`.
- Fix: a usage error for a missing required flag now names its `command` and points at that command's `--help`.

## 0.8.0

- Errors: every failure carries `command` and an `error` object (`code`, `message`, `server_code`, `http_status`, `retryable`, `hint`); `reason` is always a category. Usage errors are JSON on stdout. New exit codes: 3 not found, 4 authentication required, 5 conflict.
- Paged reads add a normalized `page_info`; read commands with `--page` take `--all`.
- Every flag has help and every command shows a runnable example; `schema` accepts CLI paths.
- HireAICreator actions are now a verb or a verb with its object (51 renames, e.g. `video +from-upload` → `+create-from-upload`, `test-group +accounts-set` → `+set-accounts`, `warmup +journeys` → `+list-journeys`). Old names keep working, hidden from help, and return a deprecation warning; `schema` lists them under `deprecated_aliases`.
- The same rule now covers every other domain (70 renames, e.g. `research +web-research` → `+search-web`, `social-account +connect-link-create` → `+create-connect-link`, `campaign-monitor +creator-list` → `+list-creators`, `ai-slideshow publish +schedule-plan-batch` → `+submit-schedule-plan`, `routines +memory-get` → `+get-memory`). Old names keep working the same way.
- Fix: `ai-slideshow generation +create` returns its run and frontend links again.

## 0.7.3

- 新增 `hireaicreator actor +resolve`：一次最多读取 200 个 Actor 及其参考图 URL。
- 新增 `hireaicreator product +list`：一次读取工作区产品的描述、卖点、目标人群和全部图片素材。
- 新增 `hireaicreator video +from-upload`：把 `media +upload` 上传的外部成片登记为发布任务，带文案和排期，支持幂等重试。
- 新增外部生成视频上传与排期发布的 best practice（HireAICreator skill 参考文档），要求每条视频只发给同一个 Actor 名下的账号。

## 0.7.2

- Add `campaign-monitor +period-performance` for frontend-aligned period-end snapshot comparisons.
- Clarify that `campaign-monitor +summary` reports daily content-trend totals rather than Period Performance snapshots.

## 0.7.1

- 新增 Actor 批量权限与锁诊断、跨工作区复制和移动，以及实时操作预览。
- 执行需要明确确认、匹配的预览与幂等键；保留服务端冲突，防止自动覆盖变化或重复复制。
- 更新 Mel 工作流，说明共享编辑锁的复制解决方式与目标工作区回读。

## 0.7.0

- Add staff-only, read-only operational commands for deployed API code, bounded
  Supabase queries, Cloud Logging, and the Agents per-turn timeline.

## 0.6.3

- Add complete HireAICreator Test Group, warmup, video review and scheduling, Format, and Clip operations for Codex and Mel.
- Preserve workspace authorization, optimistic concurrency, explicit confirmations, and endpoint-supported idempotency.
- Treat successful HTTP 204 deletion responses as success.
- Include manual Actor video creation and publish matching workflow skills and command discovery.

## 0.6.2

- Added HireAICreator account Actor and Persona binding commands with publish asset readback, workspace selection, and dry-run validation.

## 0.6.1

- Removed the low-level `hireaicreator test-plan +ensure` command and made Test Group listing work without a Plan ID.
- Added Persona-based Actor creation and generation batch commands, including candidate selection.

## 0.6.0

- Replaced the former AI Hook public domain with `hireaicreator`, exposing 45 commands including read-only item and batch history queries.
- Added `media` upload, import, read, generation, and status commands with explicit idempotency and billing boundaries.
- Added `ai-slideshow` with 32 asset, generation, publish configuration, version, scheduling, and batch publishing commands.
- Kept 13 selected `social-account` commands and retired the former account-operation, account-publish, asset, generation, product, evaluator, and agentic-campaign top-level domains.
- Consolidated the public Agent Skills into five packages: base, research, HireAICreator, AI Slideshow, and campaign monitor.
- Kept artifacts, routines, content analysis, media, and social-account atomic guidance under the base Skill, while preserving research and campaign monitoring as separate workflows.
