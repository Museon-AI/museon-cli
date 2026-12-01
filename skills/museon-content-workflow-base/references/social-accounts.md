# Retained account state & unified account selection

`+list` resolves canonical account IDs; `+get` verifies one account. A connection link is only an
authorization request until `+get-connect-link` reports its terminal result. `+connect-adb` and
`+get-stream-url` address the phone already bound to that account and do not change its business ownership.

## Selecting available accounts (unified rule)

Every Agent choosing accounts across MuseOn workflows follows this one rule so results stay consistent:

1. **Always scope by organization, never by workspace.** Operate in the target organization (`museoncli org current`, or pass `--organization-id <org>`). `social-account +list` and `publish account +list` already cover every reachable workspace in that organization plus shared-in accounts. Always pass `--all` (and verify `page_info.complete: true`) or exact `--search-term` (max 100) before choosing or counting; never treat page 1 as the full pool.
2. **Choose the base pool by task intent:**
   - **Pick unused / idle accounts** (new campaigns, Test Groups, Slideshow/Agentic plans, cross-org handover, or general "find available accounts"):
     ```bash
     museoncli social-account +list --allocation-status available \
       [--platform tiktok|instagram|youtube|facebook] [--tag <tag>] \
       [--has-device | --without-device] [--public-only] [--oauth-status active] --all
     ```
     `--allocation-status available` is the single ground truth for availability: it returns active accounts that are idle by live business occupancy (not held by an active Campaign, Test Group, Agentic Campaign, Slideshow schedule, active failover lease, or customer share-out). **Classification folders (`folder +list` / `folder +assign`) are organizational labels only and never block availability.**
   - **Pick accounts to publish / schedule posts on right now** (including already-assigned accounts owned by or operator-shared into the organization):
     ```bash
     museoncli publish account +list \
       [--platform tiktok|instagram|youtube|facebook] [--device-kind cloud-phone|real-device] --all
     ```
     Verify `is_active: true` and `open_issues: []`. For OAuth-routed accounts verify `auth_status: "active"`; for `cloud_phone` accounts `auth_status` may be `null` and does not disqualify the account.
   - **Cloud-phone red line (in-house matrix & failover replacements):** Never replace or assign an in-house matrix account using an external OAuth account (`inventory_device_kind: null` / `has_device: false`, such as UGC Creator OAuth accounts). Always require `--has-device` (or `--device-kind cloud-phone`) and pick replacements from `museoncli social-account ready +supply-summary` (verified GeeLark cloud phones in the newest registration batches, sorted by `warmup_valid_days DESC`), then record every swap natively with `museoncli social-account ready +record-swap` and inspect audit/stock via `ready +history` and `ready +supply-summary`.
3. **Warmup & health are optional filters, NEVER a mandatory gate.** Many active accounts have not started cloud-phone warmup yet (so `social-account ready +list` may return `0` while thousands of accounts are available). Never reject or stall account selection just because warmup has not started or `ready +list` is empty.
   - **Default (user did not ask for warmed-only accounts):** start from step 2. Only exclude accounts that are inactive (`is_active: false`), carry blocking `open_issues`, or have an explicit negative health/readiness state in `social-account health +list` / `health +get` (`health_status` in `unhealthy | blocked`, or `readiness_status` in `quarantined | retired | reserved | in_use`). Accounts with **no warmup/health record yet** remain eligible.
   - **Self-filtering / soft preference (when the task benefits from warmed accounts, or user says "prefer warmed / healthier"):** cross-reference step 2 with `museoncli social-account health +list [--platform <p>] [--niche-tag <tag>] --all` (and optionally `social-account ready +list --platform <p>`) and rank candidates in order:
     1. `readiness_status=ready` (warmed/nurtured and healthy)
     2. `readiness_status=warming` with `health_status=healthy` (sorted by `warmup_valid_days` and `health_score` descending)
     3. Active idle accounts with no warmup/health record yet
     Report the breakdown by tier (e.g., ready / warming / unwarmed) so the user sees what was chosen.
   - **Strict warmup-ready only (ONLY when the user explicitly requires warmed/ready-only accounts, or during publish failover):** query `museoncli social-account ready +list --platform <p> [--niche-tag <tag>] [--tier warmed|nurtured] [--min-score <n>]` (or `health +list --readiness-status ready`). If empty, report `data.diagnostics` (`ready_count`, `warming_count`, `degraded_need_probe_count`) and offer to fall back to idle accounts from `social-account +list --allocation-status available` instead of claiming no accounts exist.
4. **Staff classification & cross-org handover (staff only):**
   - `museoncli social-account folder +list` shows live ownership/occupancy totals alongside editable classification folders; `folder +create` / `folder +assign` organize folders without changing occupancy.
   - `museoncli social-account handover +preview` → `+commit --preview-token <token> [--folder <path>] --yes` transfers ownership across organizations while clearing prior failover leases and carrying over warmup readiness.

## Cloud phones & performance

`+connect-adb` waits up to about two minutes for a cold phone by itself. If it still ends with
`server_code: CLOUD_PHONE_BOOTING`, the phone is booting and stays on: run the same command again once
before reporting it as a blocker. A repeat does not start the phone twice.

Performance responses carry provenance. Relay whether data came from official/managed analytics or
public fallback, and do not turn a missing page into a claim that the account has no history.

HireAICreator account assignment, plan capacity, generation, scheduling, and delivery are owned by `hireaicreator`.

## Tags

Tags are the organization's own labels on an account; `social-account +list --tag <tag>` filters by
one. Owner, admin or operator can change them:

```bash
museoncli social-account tag +add --id <account_id> --tag warmup --dry-run   # before/after, no write
museoncli social-account tag +add --id <account_id> --tag warmup
museoncli social-account tag +remove --id <account_id> --tag warmup
museoncli social-account tag +set --id <account_id> --tag us --tag beauty     # exact set; --clear empties
```

`+add` and `+remove` read the current tags and write the whole set back; there is no version check,
so a change someone makes in between is overwritten. Staff pool allocation stays in the web app.

## Sync and unbind

Owner, admin or operator. Both work with the selected organization alone:

```bash
museoncli social-account +sync --profile-id <late_profile_id>   # one profile's accounts, safe to repeat
museoncli social-account +sync-all                               # your landing workspace in this organization only
museoncli social-account +unbind --account-id <id> --dry-run     # validates and echoes the id only; look it up in +list first, then --yes
museoncli social-account +unbind --account-id <id> --yes
```

`--profile-id` is the Late profile id of a bound account, not a MuseOn UUID. `+sync-all` syncs only your
landing workspace in the organization; use `+sync` for a profile held elsewhere. `+unbind --account-id`
is the bound-account row's id (`late_social_accounts`), not a pool account id; it disconnects the account
from the platform and cannot be undone from the CLI (connect it again with `+create-connect-link`).
`--dry-run` reads nothing from the server (it only validates and echoes the id), so confirm which
account the id is before asking the user. Without `--yes` it returns `confirmation_required`.
