"""Abstract email transport contract for swappable delivery backends."""

from __future__ import annotations

from typing import Protocol

from ..models import RenderedEmail


class TransportError(RuntimeError):
    """Raised when an email transport fails to deliver an envelope."""


class EmailTransport(Protocol):
    """Swappable transport interface (Gmail SMTP, AWS SES, DryRun/Memory, etc.)."""

    name: str

    def send(self, email: RenderedEmail) -> None:
        """Deliver a rendered email envelope."""
        ...
