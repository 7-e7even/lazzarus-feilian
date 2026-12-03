"""In-memory dry-run transport for safe testing and LEVEL_0_DRAFT_ONLY staging."""

from __future__ import annotations

from ..models import RenderedEmail


class DryRunTransport:
    """Captures rendered envelopes in memory instead of transmitting via SMTP."""

    name = "dry-run"

    def __init__(self) -> None:
        self.sent: list[RenderedEmail] = []

    def send(self, email: RenderedEmail) -> None:
        self.sent.append(email)
