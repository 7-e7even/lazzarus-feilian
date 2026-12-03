"""Public Python SDK exports for lazzarus-dispatch."""

from .directory import OFFICIAL_Z_CODES, DirectoryError, ZDirectory, is_valid_email
from .dispatcher import LazarusDispatcher
from .inbound import (
    InboundSmtpConfig,
    LazarusSmtpServer,
    LocalMailboxStore,
    MailboxRegistry,
    MailboxTarget,
    StoredMailRecord,
)
from .models import (
    AlertCategory,
    CallerContext,
    DevAlertRequest,
    DispatchResult,
    ExternalMessageRequest,
    MessageMode,
    PermissionLevel,
    RenderedEmail,
    Urgency,
)
from .permissions import (
    HitlApprovalRequiredError,
    HitlTokenManager,
    PermissionDeniedError,
    PermissionPolicy,
)
from .router import DEFAULT_CATEGORY_SPECIALISTS, RoutingDecision, UrgencyRouter
from .transports import (
    DryRunTransport,
    EmailTransport,
    GmailSmtpTransport,
    SmtpConfig,
    TransportError,
)

__all__ = [
    "AlertCategory",
    "CallerContext",
    "DEFAULT_CATEGORY_SPECIALISTS",
    "DevAlertRequest",
    "DirectoryError",
    "DispatchResult",
    "DryRunTransport",
    "EmailTransport",
    "ExternalMessageRequest",
    "GmailSmtpTransport",
    "HitlApprovalRequiredError",
    "HitlTokenManager",
    "InboundSmtpConfig",
    "LazarusDispatcher",
    "LazarusSmtpServer",
    "LocalMailboxStore",
    "MailboxRegistry",
    "MailboxTarget",
    "MessageMode",
    "OFFICIAL_Z_CODES",
    "PermissionDeniedError",
    "PermissionLevel",
    "PermissionPolicy",
    "RenderedEmail",
    "RoutingDecision",
    "SmtpConfig",
    "StoredMailRecord",
    "TransportError",
    "Urgency",
    "UrgencyRouter",
    "ZDirectory",
    "is_valid_email",
]
