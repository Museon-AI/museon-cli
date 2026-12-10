<!-- Canonical source for https://www.museon.ai/cli/install.md. Keep the Web copy byte-for-byte identical. -->

# Set up Museon CLI

This is the canonical onboarding guide for an AI Agent that can run shell
commands. Carry out the steps below in the Agent's own environment. Do not
merely explain the commands unless an approval or missing prerequisite blocks
you.

During onboarding, do not create, change, schedule, publish, or delete any
social-media resource.

## Completion criteria

Onboarding is complete only when all of the following are true:

- `museoncli version` succeeds.
- The Museon CLI Skill is installed for the current Agent.
- If the host requires a restart to load the Skill, the user has been told and
  the Agent does not claim that the current session is ready.
- Browser authorization has completed.
- An active Museon organization is selected.
- `museoncli whoami` and `museoncli schema` succeed (`museoncli schema` with no
  argument returns a short index of the command domains).

`museon` is an equivalent alias for `museoncli`, but use `museoncli` in the
steps below for consistency.

## 1. Check the environment

First, check whether Museon CLI is already available:

```bash
museoncli version
```

`museoncli version` checks the latest stable release on every call (an official
`uv tool` installation installs it first; a pinned one does not check). It reports `current`, `latest`,
`install_method` (`uv_tool`, `pipx`, `uv_pip`, `pip`, `other`, `source` or
`managed`), `upgrade_command`, `changelog_url` and `update_status`;
`data.update` keeps the raw result of the check.

If the output has no `data.update`, the installed CLI predates automatic
upgrades: reinstall it once with the official wheel command below plus `--force`,
then run `museoncli version` again. A command that runs is not proof that the
CLI is current.

If the command is unavailable:

1. Confirm that Python 3.11+ and `uv` are available, then install the exact
   reviewed wheel from the official GitHub release:

   ```bash
   uv tool install "https://github.com/Museon-AI/museon-cli/releases/download/v3.13.0/museoncli-3.13.0-py3-none-any.whl"
   ```

   Do not clone the repository, install from a mutable branch, or substitute a
   different package source.
2. If Python 3.11+ or `uv` is unavailable, report the missing prerequisite
   instead of replacing the host's runtime without approval.
3. Verify the installation with `museoncli version`. Do not claim success
   until it works.

### How the CLI stays current

- The official `uv tool` installation checks for a newer stable release before
  a command runs (at most every 15 minutes) and upgrades itself. It installs
  only the official GitHub release wheel whose SHA-256 matches. After an
  upgrade, the command continues on the new version with the same login and
  organization, and the next JSON output carries `_notice.updated` once (`from`,
  `to`, `changelog_url`, `highlights`).
- If GitHub cannot be reached, the command runs on the installed version and
  stderr says the check did not complete. If a newer release is found but
  cannot be installed, the command also runs on the installed version, and its
  JSON carries `_notice.update` with `reason: upgrade_failed` and
  `upgrade_command`; tell the user after finishing the task. Upgrade logs go to
  stderr; stdout stays JSON.
- Installed with pip, pipx or another installer, the CLI cannot replace itself.
  Once a newer release is known, every command's JSON carries `_notice.update`
  (with `upgrade_command` and `message`). These installs never wait on the
  network: a background process refreshes the check, so the notice starts with
  a later command. `museoncli upgrade` prints the command to run.
- An interactive terminal also gets one stderr line (the newer-release line at
  most once a day); pipes, CI and `MUSEONCLI_UPDATE_CHECK=0` get none.
- `museoncli upgrade --to <version>` installs that release and pins it: the
  CLI stops upgrading itself until a plain `museoncli upgrade`. Set
  `MUSEONCLI_UPDATE_CHECK=0` to keep a fixed version or to work fully
  offline. Source checkouts and Museon-hosted Agent runtimes are updated by
  their owners; automatic upgrades never modify them.

## 2. Install the Museon Agent Skills

For Codex, Claude Code, or Cursor, install the Skills bundled with the CLI:

```bash
museoncli setup --agent auto
```

If automatic detection fails, choose the current host explicitly:

```bash
museoncli setup --agent codex
museoncli setup --agent claude-code
museoncli setup --agent cursor
```

Run only the command matching the current Agent. A successful result reports
each bundled workflow Skill as `installed` or `current` and includes its
destination path.

While a login is active, installed Skills stay in step with the CLI. When a
command syncs them, its
JSON carries `_notice.skills.updated`; re-read the Skill you are using. A Skill
the user edited is never overwritten: setup and the sync keep it, and
`_notice.skills.modified` names it. Ask the user before running
`museoncli setup --agent <agent> --force`, which replaces their edits. With
`MUSEONCLI_UPDATE_CHECK=0`, Skills are not synced; every command carries
`_notice.skills.command` with the setup command to run instead.

For another Agent that supports Skills, use that Agent's native Skill installer
to install the workflow Skill folders:

https://github.com/Museon-AI/museon-cli/tree/v3.13.0/skills/museon-content-workflow-base
https://github.com/Museon-AI/museon-cli/tree/v3.13.0/skills/museon-research
https://github.com/Museon-AI/museon-cli/tree/v3.13.0/skills/museon-content-workflow-ai-slideshow
https://github.com/Museon-AI/museon-cli/tree/v3.13.0/skills/museon-content-workflow-campaigns

Do not invent a Skill directory for an unsupported host. If the Agent has no
native Skill installation mechanism, finish the CLI authorization steps and
tell the user that persistent Skill installation is the remaining limitation.

Some Agent hosts load newly installed Skills only after a restart. Complete the
remaining onboarding steps, then clearly report whether a restart is required.

## 3. Complete browser authorization

Check the current authorization state:

```bash
museoncli auth status
```

If it is already authenticated, continue to organization selection. Otherwise,
start a browser authorization:

```bash
museoncli auth start
```

Give the user the returned `verification_uri_complete` exactly as returned.
Never expose the device code, access token, API key, or other credentials.

In the same turn, wait for completion:

```bash
museoncli auth finish --wait --timeout 60 --poll-interval 2
```

If the command times out while waiting for the user, keep the same verification
URL visible and run `museoncli auth finish` again after the user approves. Start
a new authorization only when the current one is expired, denied, or already
used.

The authorization must happen in the same environment where the Agent will run
Museon CLI. Do not ask the user to authenticate a different installation.

## 4. Confirm the active organization

Read the authenticated identity and current organization:

```bash
museoncli whoami
museoncli org current
```

If no organization is selected, list the organizations this login can act in
(each entry has `role`, `campaign_scope` and `is_default`):

```bash
museoncli org list
```

When exactly one valid organization is available, select it. When several are
plausible, ask the user which one to use instead of guessing.

```bash
museoncli org select --id <organization-id>
```

Use the exact organization ID returned by the CLI (`--name <exact name>` also works).
To address another organization for a single call, pass `--organization-id <uuid>` to that
domain command.

MuseOn has organizations only: your role in the organization and your Campaign
scope decide what you can see and change. There is no workspace command or
`--workspace-id` flag.

## 5. Discover Business Skills

Business Skills belong to the selected organization. List the strategy and
operations playbooks available in it:

```bash
museoncli skills +list
```

Read directly relevant entries with `museoncli skills +get --name <name>` before
strategy, research, audit, review, onboarding, or operating-plan work.

## 6. Verify Museon is ready

Run the final checks:

```bash
museoncli version
museoncli auth status
museoncli whoami
museoncli schema
```

`museoncli schema` without an argument returns only the index of command
domains; do not request the full catalog during onboarding.

Do not paste large raw JSON responses into the conversation. Report a concise
summary containing:

- CLI version
- Skill status and whether a restart is required
- authenticated Museon identity
- active organization
- whether the command schema is available

If any completion criterion is still missing, state the exact blocker and the
next action. If a restart is required, report setup as complete with restart
pending; do not say that the current Agent session is ready.

## After onboarding

Use the installed Museon CLI Skill for future tasks. Find the commands for a task
with `museoncli guide` (`museoncli guide --search <words>` matches the user's own
words, `museoncli guide <task-id>` gives the ordered steps), and read one command's
inputs with `museoncli schema <command>`; do not rely on remembered command names or
flags. The same task guide is published at https://www.museon.ai/cli/guide.md
(index: https://www.museon.ai/cli/llms.txt). Read-only work may run when it directly serves the user's request.
Creating, changing, scheduling, publishing, or deleting anything requires the
approval policy defined by the Skill and the command schema.

Repository: https://github.com/Museon-AI/museon-cli
