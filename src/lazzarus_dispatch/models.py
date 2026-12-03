"""Core domain models, enums, and value objects for lazzarus-dispatch."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import IntEnum, StrEnum
from typing import Any


class Urgency(IntEnum):
    """Operational urgency hierarchy (lower integer = higher urgency)."""

    P0_CRITICAL = 0
    P1_HIGH = 1
    P2_MEDIUM = 2
    P3_LOW = 3

    @property
    def label(self) -> str:
        return {
            Urgency.P0_CRITICAL: "P0 // CRITICO",
            Urgency.P1_HIGH: "P1 // ALTA",
            Urgency.P2_MEDIUM: "P2 // MEDIA",
            Urgency.P3_LOW: "P3 // BAJA",
        }[self]


class AlertCategory(StrEnum):
    """Functional routing domains mapped to Project Lazarus Z-code specialists."""

    SECURITY = "security"
    B2B_SCYFA = "b2b_scyfa"
    AI_RESEARCH = "ai_research"
    NLP_ECOSYSTEM = "nlp_ecosystem"
    OPERATIONS = "operations"
    PLATFORM_FULLSTACK = "platform_fullstack"
    INNOVATION = "innovation"
    INTEGRATIONS = "integrations"
    GENERAL = "general"


class PermissionLevel(IntEnum):
    """Strict RBAC tiers governing what each caller (website, agent, admin) may execute."""

    LEVEL_0_DRAFT_ONLY = 0
    LEVEL_1_WEBSITE_INGRESS = 1
    LEVEL_2_AGENT_INTERNAL = 2
    LEVEL_3_AGENT_EXTERNAL_HITL = 3
    LEVEL_4_ADMIN = 4


class MessageMode(StrEnum):
    """Distinguishes internal developer alerts from branded external communications."""

    INTERNAL_DEV_ALERT = "internal_dev_alert"
    EXTERNAL_ON_BEHALF = "external_on_behalf"
    WEBSITE_CONTACT = "website_contact"


@dataclass(frozen=True)
class CallerContext:
    """Authenticated caller identity passed into every dispatch operation."""

    caller_id: str
    permission_level: PermissionLevel
    source_system: str = "python-sdk"
    operator_code: str | None = None


@dataclass(frozen=True)
class DevAlertRequest:
    """Internal alert routed to Project Lazarus Z-code developers by urgency and category."""

    title: str
    body: str
    urgency: Urgency = Urgency.P2_MEDIUM
    category: AlertCategory = AlertCategory.GENERAL
    explicit_z_codes: tuple[str, ...] = ()
    metadata: dict[str, Any] = field(default_factory=dict)
    reply_to: str | None = None


@dataclass(frozen=True)
class ExternalMessageRequest:
    """Branded outbound message sent on behalf of Project Lazarus to an external recipient."""

    to_email: str
    subject: str
    body: str
    recipient_name: str | None = None
    cc_z_codes: tuple[str, ...] = ("Z77",)
    reply_to: str | None = None
    hitl_approval_token: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class RenderedEmail:
    """Transport-ready email envelope produced by the template engine."""

    message_id: str
    sender_name: str
    sender_email: str
    to_emails: tuple[str, ...]
    cc_emails: tuple[str, ...]
    reply_to: str | None
    subject: str
    text_body: str
    html_body: str
    mode: MessageMode
    urgency: Urgency
    routed_z_codes: tuple[str, ...] = ()
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )


@dataclass(frozen=True)
class DispatchResult:
    """Structured audit record returned after every dispatch attempt."""

    ok: bool
    message_id: str
    mode: MessageMode
    urgency: Urgency
    caller_id: str
    routed_z_codes: tuple[str, ...]
    delivered_to: tuple[str, ...]
    transport: str
    dry_run: bool
    detail: str
