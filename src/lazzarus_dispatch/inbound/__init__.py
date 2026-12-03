"""Inbound SMTP mail server subsystem for Project Lazarus member mailboxes."""

from .mailboxes import (
    DEFAULT_MEMBER_ALIASES,
    DEFAULT_ROLE_MAILBOXES,
    MailboxRegistry,
    MailboxTarget,
)
from .smtp_server import InboundSmtpConfig, LazarusSmtpServer
from .storage import LocalMailboxStore, StoredMailRecord

__all__ = [
    "DEFAULT_MEMBER_ALIASES",
    "DEFAULT_ROLE_MAILBOXES",
    "InboundSmtpConfig",
    "LazarusSmtpServer",
    "LocalMailboxStore",
    "MailboxRegistry",
    "MailboxTarget",
    "StoredMailRecord",
]
