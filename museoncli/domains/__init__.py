"""Domain command registry, parser wiring and schema discovery."""

from __future__ import annotations

import argparse
from typing import Any

from museoncli.cli_commands import CLI_COMMANDS, cli_command, cli_command_summary
from museoncli.domains._model import (
    ROUTINES_DOMAIN,
    AdapterType,
    Audience,
    CommandSpec,
    Domain,
    ExecutionMode,
    RiskLevel,
    Stability,
    Transport,
)
from museoncli.domains._discovery import (
    DOMAIN_HELP,
    command_examples,
    fill_flag_help,
    one_line,
    resource_help,
)
from museoncli.domains._legacy_workspace import legacy_workspace_spec
from museoncli.domains._removed import removed_schema_name
from museoncli.domains._shared import (
    _spec_schema_payload,
    _spec_summary_payload,
)
from museoncli.domains.routines import ROUTINE_INSTRUCTION_MAX_LENGTH
from museoncli.paging import MAX_ALL_ITEMS, MAX_ALL_PAGES
from museoncli.domains import (
    research,
    content_analysis,
    artifacts,
    media,
    social_account,
    hireaicreator,
    publish,
    cloud_phone,
    ai_slideshow,
    campaign_lifecycle,
    campaign_data,
    campaign_store,
    agentic_campaign,
    ugc,
    campaign_dashboard,
    ugc_task_actions,
    ugc_enrollment_actions,
    ugc_review_actions,
    ugc_messaging,
    ugc_discord_messages,
    ugc_recruiting,
    ugc_campaign_settings_write,
    ugc_briefs,
    ugc_personas,
    skills,
    staff_ops,
    routines,
    artifacts_manage,
    media_collections,
    social_account_housekeeping,
    social_account_credential_identity,
    social_account_registration,
    social_account_warmup,
    product_cta,
    ugc_broadcasts,
    ugc_reminders,
    client_reports_write,
    boards_write,
    social_account_sync,
    ai_slideshow_review,
    ai_slideshow_publish_actions,
    ugc_tasks,
    ugc_campaign_setup,
    ugc_conversations,
    ugc_creators,
    ugc_creator_sourcing,
    ugc_client_reports,
    analytics_boards,
    organization_settings,
    html_documents,
)


_DOMAIN_MODULES = (
    research,
    content_analysis,
    artifacts,
    media,
    social_account,
    hireaicreator,
    publish,
    cloud_phone,
    ai_slideshow,
    campaign_lifecycle,
    campaign_data,
    campaign_store,
    agentic_campaign,
    ugc,
    campaign_dashboard,
    ugc_task_actions,
    ugc_enrollment_actions,
    ugc_review_actions,
    ugc_messaging,
    ugc_discord_messages,
    ugc_recruiting,
    ugc_campaign_settings_write,
    ugc_briefs,
    ugc_personas,
    skills,
    staff_ops,
    routines,
    artifacts_manage,
    media_collections,
    social_account_housekeeping,
    social_account_credential_identity,
    social_account_registration,
    social_account_warmup,
    product_cta,
    ugc_broadcasts,
    ugc_reminders,
    client_reports_write,
    boards_write,
    social_account_sync,
    ai_slideshow_review,
    ai_slideshow_publish_actions,
    ugc_tasks,
    ugc_campaign_setup,
    ugc_conversations,
    ugc_creators,
    ugc_creator_sourcing,
    ugc_client_reports,
    analytics_boards,
    organization_settings,
    html_documents,
)


def command_specs() -> list[CommandSpec]:
    specs: list[CommandSpec] = []
    for module in _DOMAIN_MODULES:
        specs.extend(legacy_workspace_spec(spec) for spec in module.specs())
    return specs


def discoverable_command_specs(*, include_staff: bool = True) -> list[CommandSpec]:
    return [
        spec
        for spec in command_specs()
        if spec.discoverable and not spec.hidden_from(include_staff=include_staff)
    ]


def command_executors() -> "dict[str, Any]":
    merged: dict[str, Any] = {}
    for module in _DOMAIN_MODULES:
        merged.update(getattr(module, "EXECUTORS", {}))
    return merged


def command_executor(schema_name: str):
    executor = command_executors().get(schema_name)
    if executor is None:
        raise RuntimeError(f"no executor registered for {schema_name}")
    return executor


def fixed_domain_values(*, include_staff: bool = True) -> list[str]:
    return [*specs_by_domain(include_staff=include_staff)]


def specs_by_domain(*, include_staff: bool = True) -> dict[str, list[CommandSpec]]:
    grouped: dict[str, list[CommandSpec]] = {}
    for spec in command_specs():
        if spec.hidden_from(include_staff=include_staff):
            continue
        grouped.setdefault(spec.domain.value, []).append(spec)
    return grouped


def get_command_spec(schema_name: str, *, include_staff: bool = True) -> CommandSpec:
    tokens = schema_name.split()
    if tokens and tokens[0] == "museoncli":
        tokens = tokens[1:]
    if len(tokens) > 1:
        # A CLI path: "<domain> +<action>" or "<domain> <resource> +<action>".
        domain, *resource, action = tokens
        shortcut = action if action.startswith("+") else f"+{action}"
        for spec in command_specs():
            if spec.hidden_from(include_staff=include_staff):
                continue
            if (
                spec.domain.value == domain
                and shortcut in (spec.shortcut, *spec.legacy_shortcuts)
                and (spec.resource or None) == (resource[0] if resource else None)
                and len(resource) <= 1
            ):
                return spec
        raise removed_schema_name(schema_name) or ValueError(
            f"Unknown command schema: {schema_name}"
        )
    normalized = schema_name.replace(".+", ".")
    for spec in command_specs():
        if spec.hidden_from(include_staff=include_staff):
            continue
        if spec.schema_name == normalized:
            return spec
    for spec in command_specs():
        if spec.hidden_from(include_staff=include_staff):
            continue
        if normalized in spec.legacy_schema_names:
            return spec
    raise removed_schema_name(schema_name) or ValueError(f"Unknown command schema: {schema_name}")


def _hide_choices(
    subparsers: argparse._SubParsersAction[argparse.ArgumentParser],
    hidden: set[str],
) -> None:
    """Keep deprecated or staff-only choices callable while hiding them from help/usage."""
    if not hidden:
        return
    subparsers._choices_actions = [
        action for action in subparsers._choices_actions if action.dest not in hidden
    ]
    visible = [name for name in subparsers.choices if name not in hidden]
    subparsers.metavar = "{" + ",".join(visible) + "}"


_hide_legacy_choices = _hide_choices


def add_domain_command_parsers(
    subparsers: argparse._SubParsersAction[argparse.ArgumentParser],
    *,
    include_staff: bool = True,
) -> None:
    hidden_domains: set[str] = set()
    for domain, specs in specs_by_domain(include_staff=True).items():
        if not specs:
            continue
        domain_hidden = all(spec.hidden_from(include_staff=include_staff) for spec in specs)
        if domain_hidden:
            hidden_domains.add(domain)
        domain_parser = subparsers.add_parser(
            domain,
            help=argparse.SUPPRESS if domain_hidden else DOMAIN_HELP.get(domain),
            description=DOMAIN_HELP.get(domain),
            epilog="Which command for a task: museoncli guide --search <words>",
        )
        shortcut_subparsers = domain_parser.add_subparsers(dest="shortcut", required=True)

        def add_command_parser(
            parser: argparse._SubParsersAction[argparse.ArgumentParser],
            spec: CommandSpec,
            shortcut: str,
            *,
            hidden: bool = False,
            legacy: bool = False,
        ) -> None:
            examples = "\n".join(f"  {example}" for example in command_examples(spec))
            shortcut_parser = parser.add_parser(
                shortcut,
                help=argparse.SUPPRESS if hidden else one_line(spec.summary).replace("%", "%%"),
                description=spec.summary,
                epilog=f"Examples:\n{examples}" if examples else None,
                formatter_class=argparse.RawDescriptionHelpFormatter,
            )
            spec.add_arguments(shortcut_parser)
            flags = {
                option for action in shortcut_parser._actions for option in action.option_strings
            }
            if (
                spec.organization_bound
                and spec.transport == "agent_cli_api"
                and "--organization-id" not in flags
            ):
                shortcut_parser.add_argument("--organization-id", dest="organization_id")
            if (
                spec.organization_bound
                and spec.transport == "agent_cli_api"
                and "--org" not in flags
            ):
                shortcut_parser.add_argument("--org", dest="organization")
            if spec.risk_level == "read" and {"--page", "--page-size"} <= flags:
                shortcut_parser.add_argument(
                    "--all",
                    action="store_true",
                    help=(
                        "Fetch every page from --page on and merge the records "
                        f"(stops at {MAX_ALL_PAGES} pages or {MAX_ALL_ITEMS} records)."
                    ),
                )
            fill_flag_help(spec, shortcut_parser)
            shortcut_parser.set_defaults(
                domain_command=spec.schema_name,
                legacy_invocation=spec.legacy_cli_path(shortcut) if legacy else None,
            )

        resource_specs: dict[str, list[CommandSpec]] = {}
        domain_hidden_choices: set[str] = {
            legacy for spec in specs if spec.resource is None for legacy in spec.legacy_shortcuts
        }
        for spec in specs:
            if spec.resource is None:
                is_hidden = spec.hidden_from(include_staff=include_staff)
                if is_hidden:
                    domain_hidden_choices.add(spec.shortcut)
                add_command_parser(shortcut_subparsers, spec, spec.shortcut, hidden=is_hidden)
                # A renamed command keeps answering to its old name, hidden from help.
                for legacy_shortcut in spec.legacy_shortcuts:
                    add_command_parser(
                        shortcut_subparsers, spec, legacy_shortcut, hidden=True, legacy=True
                    )
                continue
            resource_specs.setdefault(spec.resource, []).append(spec)

        for resource, grouped_specs in resource_specs.items():
            resource_hidden = all(
                spec.hidden_from(include_staff=include_staff) for spec in grouped_specs
            )
            if resource_hidden:
                domain_hidden_choices.add(resource)
            resource_parser = shortcut_subparsers.add_parser(
                resource,
                help=argparse.SUPPRESS if resource_hidden else resource_help(grouped_specs),
            )
            action_subparsers = resource_parser.add_subparsers(
                dest="resource_action", required=True
            )
            action_hidden_choices: set[str] = {
                legacy for spec in grouped_specs for legacy in spec.legacy_shortcuts
            }
            for spec in grouped_specs:
                is_hidden = spec.hidden_from(include_staff=include_staff)
                if is_hidden:
                    action_hidden_choices.add(spec.shortcut)
                add_command_parser(action_subparsers, spec, spec.shortcut, hidden=is_hidden)
            for spec in grouped_specs:
                for legacy_shortcut in spec.legacy_shortcuts:
                    add_command_parser(
                        action_subparsers, spec, legacy_shortcut, hidden=True, legacy=True
                    )
            _hide_choices(action_subparsers, action_hidden_choices)
        _hide_choices(shortcut_subparsers, domain_hidden_choices)
    _hide_choices(subparsers, hidden_domains)


def schema_payload(schema_name: str | None = None, *, include_staff: bool = True) -> dict[str, Any]:
    if schema_name:
        normalized = schema_name.replace(".+", ".").strip()
        normalized = normalized.removeprefix("museoncli ").strip()
        cli_entry = cli_command(normalized)
        if cli_entry is not None:
            return cli_entry
        domain_specs = specs_by_domain(include_staff=include_staff).get(normalized)
        if domain_specs is not None:
            return _domain_schema_payload(normalized, domain_specs)
        return _spec_schema_payload(get_command_spec(schema_name, include_staff=include_staff))
    commands = {}
    for domain, specs in specs_by_domain(include_staff=include_staff).items():
        visible = [spec for spec in specs if spec.discoverable]
        if visible:
            commands[domain] = [_spec_summary_payload(spec) for spec in visible]
    return {
        "domains": fixed_domain_values(include_staff=include_staff),
        "commands": commands,
        # Commands about the CLI installation itself (no domain, no login).
        "cli": [cli_command_summary(entry) for entry in CLI_COMMANDS],
    }


def schema_index(*, include_staff: bool = True) -> dict[str, Any]:
    """`museoncli schema` with no name: the domains, not every command's schema.

    The full catalog runs to hundreds of kilobytes; `schema --full` still returns it.
    """
    groups = []
    for domain, specs in specs_by_domain(include_staff=include_staff).items():
        visible = [spec for spec in specs if spec.discoverable]
        if visible:
            groups.append(
                {"domain": domain, "summary": DOMAIN_HELP.get(domain), "commands": len(visible)}
            )
    return {
        # Same list as `schema --full`, so readers of `domains` keep working.
        "domains": fixed_domain_values(include_staff=include_staff),
        "groups": groups,
        "cli": [cli_command_summary(entry) for entry in CLI_COMMANDS],
        "next_steps": [
            "museoncli guide --search <words>: the commands for a task, in order.",
            "museoncli schema <domain> --compact: one domain's commands.",
            "museoncli schema <command>: one command's inputs and outputs.",
            "museoncli schema --full: every command's full schema (large).",
        ],
    }


def _domain_schema_payload(domain: str, specs: list[CommandSpec]) -> dict[str, Any]:
    return {
        "domain": domain,
        "commands": [_spec_summary_payload(spec) for spec in specs if spec.discoverable],
    }


def command_payload(args: argparse.Namespace) -> dict[str, Any]:
    return get_command_spec(args.domain_command).build_arguments(args)


__all__ = [
    "command_executor",
    "command_executors",
    "ROUTINES_DOMAIN",
    "AdapterType",
    "Audience",
    "CommandSpec",
    "Domain",
    "ExecutionMode",
    "RiskLevel",
    "Stability",
    "Transport",
    "ROUTINE_INSTRUCTION_MAX_LENGTH",
    "add_domain_command_parsers",
    "command_payload",
    "command_specs",
    "discoverable_command_specs",
    "fixed_domain_values",
    "get_command_spec",
    "schema_index",
    "schema_payload",
    "specs_by_domain",
]
