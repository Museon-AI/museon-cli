"""Command specification shared by every domain module."""

from __future__ import annotations

import argparse
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from enum import Enum
from typing import Any, Literal


RiskLevel = Literal["read", "write", "destructive"]


ExecutionMode = Literal["direct", "async_run"]


AdapterType = Literal[
    "internal_tool",
    "run_status",
]


Stability = Literal["stable", "preview"]


Transport = Literal["agent_cli_api", "local_process"]


Audience = Literal["tenant", "staff"]


STAFF_OR_HOSTED_AGENT_POLICY = "staff_or_museon_hosted_agent"
"""A staff command the server also serves to a Museon-hosted agent (agent capability)."""

_HOSTED_AGENT_CALLER: ContextVar[bool] = ContextVar("museoncli_hosted_agent_caller", default=False)


def is_hosted_agent_caller() -> bool:
    """True while the current command runs for a Museon-hosted agent (see hosted_agent_caller)."""
    return _HOSTED_AGENT_CALLER.get()


@contextmanager
def hosted_agent_caller(enabled: bool) -> Iterator[None]:
    """While active, commands on STAFF_OR_HOSTED_AGENT_POLICY stay visible to a non-staff caller."""
    token = _HOSTED_AGENT_CALLER.set(enabled)
    try:
        yield
    finally:
        _HOSTED_AGENT_CALLER.reset(token)


ROUTINES_DOMAIN = "routines"


class Domain(str, Enum):
    RESEARCH = "research"
    CONTENT_ANALYSIS = "content-analysis"
    ARTIFACTS = "artifacts"
    MEDIA = "media"
    SOCIAL_ACCOUNT = "social-account"
    HIRE_AI_CREATOR = "hireaicreator"
    PUBLISH = "publish"
    CLOUD_PHONE = "cloud-phone"
    AI_SLIDESHOW = "ai-slideshow"
    AGENTIC_CAMPAIGN = "agentic-campaign"
    CAMPAIGN = "campaign"
    UGC = "ugc"
    SKILLS = "skills"
    STAFF_OPS = "staff-ops"
    ANALYTICS = "analytics"
    ORGANIZATION = "organization"
    HTML_DOCUMENTS = "html-documents"
    ROUTINES = ROUTINES_DOMAIN


@dataclass(frozen=True, slots=True)
class CommandSpec:
    domain: Domain
    shortcut: str
    summary: str
    risk_level: RiskLevel
    execution: ExecutionMode
    adapter_tool_name: str
    input_schema: dict[str, Any]
    output_schema: dict[str, Any]
    examples: list[str]
    add_arguments: Callable[[argparse.ArgumentParser], None]
    build_arguments: Callable[[argparse.Namespace], dict[str, Any]]
    resource: str | None = None
    legacy_shortcuts: tuple[str, ...] = ()
    discoverable: bool = True
    adapter_type: AdapterType = "internal_tool"
    supports_dry_run: bool = False
    dry_run_reads_server: bool = False
    """--dry-run runs the executor, which reads live state and writes nothing,
    instead of the generic local echo of the arguments."""
    requires_confirmation: bool = False
    confirm_if: Callable[[dict[str, Any]], bool] | None = None
    """Asks for --yes only for these built arguments (for example --public), while
    requires_confirmation stays False because the command's other uses need none."""
    confirmation_reason: str = ""
    """What the command does that needs --yes, in a few words; the refusal hint names it."""
    authentication_required: bool = True
    required_scopes: tuple[str, ...] = ("agent_cli.access",)
    required_roles: tuple[str, ...] = ("organization_member",)
    organization_bound: bool = True
    """The command acts inside one organization (X-Organization-Id)."""
    resource_policy: str = "server_evaluated_organization_and_resource_access"
    stability: Stability = "stable"
    transport: Transport = "agent_cli_api"

    @property
    def schema_name(self) -> str:
        action = self.shortcut.removeprefix("+")
        if self.resource:
            return f"{self.domain.value}.{self.resource}-{action}"
        return f"{self.domain.value}.{action}"

    @property
    def cli_path(self) -> str:
        """The exact argv that invokes this command, without flags."""

        parts = ["museoncli", self.domain.value]
        if self.resource:
            parts.append(self.resource)
        parts.append(self.shortcut)
        return " ".join(parts)

    @property
    def legacy_schema_names(self) -> tuple[str, ...]:
        """Capability keys this command answered to before a rename."""

        return tuple(
            f"{self.domain.value}.{self.resource}-{legacy.removeprefix('+')}"
            if self.resource
            else f"{self.domain.value}.{legacy.removeprefix('+')}"
            for legacy in self.legacy_shortcuts
        )

    def legacy_cli_path(self, legacy_shortcut: str) -> str:
        parts = ["museoncli", self.domain.value]
        if self.resource:
            parts.append(self.resource)
        parts.append(legacy_shortcut)
        return " ".join(parts)

    @property
    def capability_key(self) -> str:
        """Stable capability identifier shared by discovery and API contracts."""

        return self.schema_name

    def needs_confirmation(self, arguments: dict[str, Any]) -> bool:
        """True when running with these built arguments asks for --yes."""

        return self.requires_confirmation or (
            self.confirm_if is not None and self.confirm_if(arguments)
        )

    @property
    def is_staff_only(self) -> bool:
        """True when only platform staff may see or invoke this command."""

        return self.required_roles == ("staff",)

    def hidden_from(self, *, include_staff: bool) -> bool:
        """True when help, guide and schema hide this command from the current caller."""

        if include_staff or not self.is_staff_only:
            return False
        return not (
            self.resource_policy == STAFF_OR_HOSTED_AGENT_POLICY and _HOSTED_AGENT_CALLER.get()
        )

    @property
    def audience(self) -> Audience:
        """Target capability audience for CLI visibility and future MCP dispatch."""

        return "staff" if self.is_staff_only else "tenant"
