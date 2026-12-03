"""Transport adapters for lazzarus-dispatch."""

from .base import EmailTransport, TransportError
from .dry_run import DryRunTransport
from .gmail_smtp import GmailSmtpTransport, SmtpConfig, build_mime_message

__all__ = [
    "EmailTransport",
    "TransportError",
    "DryRunTransport",
    "GmailSmtpTransport",
    "SmtpConfig",
    "build_mime_message",
]
