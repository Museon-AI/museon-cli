# Contributing

Thanks for helping improve Museon CLI.

Participation is subject to the repository's [Code of Conduct](CODE_OF_CONDUCT.md).

## Set up

Museon CLI uses Python 3.11 or newer and [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/Museon-AI/museon-cli.git
cd museon-cli
uv sync --frozen --all-groups
```

## Before opening a pull request

```bash
uv run ruff check .
uv run pytest -q
uv run python scripts/gen_command_docs.py --check
uv run python scripts/gen_command_contract.py --check
uv run python scripts/gen_command_routes.py --check
uv run python scripts/gen_task_index.py --check
uv build --wheel
uv run python scripts/verify_public_artifacts.py
uv run python scripts/smoke_install.py
```

When adding or changing a command:

1. Keep its definition in the appropriate module under `museoncli/domains/`.
2. Declare its input and output schema, risk level, execution mode, and examples.
3. Add focused parser, payload, execution, and organization-scope tests.
4. Place it in the task guide: add it as a step of the right task in
   `contracts/task-index.yaml` (with a one-line gotcha when there is one), or list it
   under `unlisted` with the reason. `tests/test_task_index.py` fails until you do.
5. Regenerate the generated artifacts:

   ```bash
   uv run python scripts/gen_command_docs.py
   uv run python scripts/gen_command_contract.py
   uv run python scripts/gen_task_index.py
   ```

6. Declare who may run it: `required_roles` in the spec for staff (`staff`) and
   owner/admin (`organization_admin_or_staff`) commands, `OPERATOR_COMMANDS` in
   `museoncli/domains/_roles.py` when its routes need more than read. The Museon API
   checks the declaration against the routes `scripts/gen_command_routes.py` records;
   `--check` fails when the probe cannot reach a command's write: give it input in
   `PROBE_INPUT`.
7. Do not add Museon service credentials, private host prompts, customer data,
   internal runbooks, or server implementation code to this repository.

## Pull requests

Keep changes focused and explain the user-visible behavior. Include tests for a
behavior change. Breaking command-contract changes must call out migration
impact and should be released with an appropriate version bump.
