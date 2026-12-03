"""Authorized mailbox registry mapping Project Lazarus domain addresses to Z-codes."""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Mapping

from ..models import AlertCategory, Urgency


@dataclass(frozen=True)
class MailboxTarget:
    """Resolved internal mailbox destination for an inbound SMTP recipient."""

    address: str
    z_code: str
    pseudonym: str
    default_category: AlertCategory
    default_urgency: Urgency


# Official Project Lazarus Z-code & pseudonym aliases (zero real names)
DEFAULT_MEMBER_ALIASES: dict[str, tuple[str, tuple[str, ...], AlertCategory]] = {
    "Z77": ("Elías Ferro", ("z77", "elias.ferro", "elias", "arch"), AlertCategory.OPERATIONS),
    "Z7": ("Julián Soler", ("z7", "julian.soler", "julian", "ai"), AlertCategory.AI_RESEARCH),
    "Z6": ("Lucio Fernández", ("z6", "lucio.fernandez", "lucio", "nlp"), AlertCategory.NLP_ECOSYSTEM),
    "Z1": ("Iker Salas", ("z1", "iker.salas", "iker", "ops"), AlertCategory.OPERATIONS),
    "Z2": ("Sebastián Quintero", ("z2", "sebastian.quintero", "sebastian", "platform"), AlertCategory.PLATFORM_FULLSTACK),
    "Z3": ("Nico Arce", ("z3", "nico.arce", "nico", "lab"), AlertCategory.INNOVATION),
    "Z4": ("Darío Méndez", ("z4", "dario.mendez", "dario", "integrations"), AlertCategory.INTEGRATIONS),
    "Z5": ("Mateo Varga", ("z5", "mateo.varga", "mateo", "security", "sec"), AlertCategory.SECURITY),
}

# Shared functional mailboxes routed to the corresponding Z-code owner
DEFAULT_ROLE_MAILBOXES: dict[str, tuple[str, AlertCategory, Urgency]] = {
    "contact": ("Z77", AlertCategory.GENERAL, Urgency.P2_MEDIUM),
    "contacto": ("Z77", AlertCategory.GENERAL, Urgency.P2_MEDIUM),
    "scyfa": ("Z77", AlertCategory.B2B_SCYFA, Urgency.P1_HIGH),
    "studio": ("Z77", AlertCategory.B2B_SCYFA, Urgency.P1_HIGH),
    "postmaster": ("Z77", AlertCategory.OPERATIONS, Urgency.P2_MEDIUM),
    "abuse": ("Z5", AlertCategory.SECURITY, Urgency.P1_HIGH),
}


def strip_angle_brackets(raw: str) -> str:
    value = raw.strip()
    if value.startswith("<") and value.endswith(">"):
        value = value[1:-1].strip()
    return value


class MailboxRegistry:
    """Strict domain & recipient whitelist to prevent open-relay abuse."""

    def __init__(self, domain: str) -> None:
        clean_domain = domain.strip().lower().lstrip("@")
        if not clean_domain or "." not in clean_domain:
            raise ValueError(f"Invalid mail domain: {domain!r}")
        self.domain = clean_domain
        self._local_map: dict[str, MailboxTarget] = {}

        for z_code, (pseudonym, aliases, category) in DEFAULT_MEMBER_ALIASES.items():
            for alias in aliases:
                addr = f"{alias}@{self.domain}"
                self._local_map[alias] = MailboxTarget(
                    address=addr,
                    z_code=z_code,
                    pseudonym=pseudonym,
                    default_category=category,
                    default_urgency=Urgency.P2_MEDIUM,
                )

        for role_alias, (z_code, category, urgency) in DEFAULT_ROLE_MAILBOXES.items():
            pseudonym = DEFAULT_MEMBER_ALIASES[z_code][0]
            addr = f"{role_alias}@{self.domain}"
            self._local_map[role_alias] = MailboxTarget(
                address=addr,
                z_code=z_code,
                pseudonym=pseudonym,
                default_category=category,
                default_urgency=urgency,
            )

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> MailboxRegistry:
        source = env if env is not None else os.environ
        domain = source.get("LAZZARUS_MAIL_DOMAIN", "lazzarus.local").strip()
        return cls(domain or "lazzarus.local")

    def resolve_recipient(self, raw_rcpt: str) -> MailboxTarget | None:
        """Return MailboxTarget if recipient is an authorized local mailbox, else None.

        Supports RFC-5233 subaddressing (`z77+alerts@domain` -> `z77`).
        Never accepts external domains (strict anti-open-relay).
        """
        cleaned = strip_angle_brackets(raw_rcpt).lower()
        if "@" not in cleaned:
            return None
        local_part, _, domain_part = cleaned.partition("@")
        if domain_part != self.domain:
            return None
        base_local = local_part.split("+", 1)[0].strip()
        return self._local_map.get(base_local)

    def list_primary_addresses(self) -> list[tuple[str, str, str]]:
        """Return [(z_code, primary_z_email, pseudonym_email)] for all 8 members."""
        rows: list[tuple[str, str, str]] = []
        for z_code, (_pseudo, aliases, _cat) in DEFAULT_MEMBER_ALIASES.items():
            z_addr = f"{aliases[0]}@{self.domain}"
            pseudo_addr = f"{aliases[1]}@{self.domain}"
            rows.append((z_code, z_addr, pseudo_addr))
        return rows
