"""Deterministic urgency and domain routing engine for Project Lazarus Z-codes."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping

from .models import AlertCategory, Urgency

DEFAULT_CATEGORY_SPECIALISTS: dict[AlertCategory, tuple[str, ...]] = {
    AlertCategory.SECURITY: ("Z5", "Z77", "Z1"),
    AlertCategory.B2B_SCYFA: ("Z77", "Z1", "Z6"),
    AlertCategory.AI_RESEARCH: ("Z7", "Z77", "Z6"),
    AlertCategory.NLP_ECOSYSTEM: ("Z6", "Z7", "Z77"),
    AlertCategory.OPERATIONS: ("Z1", "Z77"),
    AlertCategory.PLATFORM_FULLSTACK: ("Z2", "Z77"),
    AlertCategory.INNOVATION: ("Z3", "Z77"),
    AlertCategory.INTEGRATIONS: ("Z4", "Z77"),
    AlertCategory.GENERAL: ("Z77",),
}

# Keywords that automatically escalate urgency when classifying free-form events
_CRITICAL_KEYWORDS: tuple[str, ...] = (
    "breach",
    "cve",
    "exploit",
    "outage",
    "downtime",
    "intrusion",
    "seguridad critica",
    "vulnerabilidad",
    "caida total",
)

_HIGH_KEYWORDS: tuple[str, ...] = (
    "scyfa",
    "enterprise",
    "evaluacion",
    "piloto",
    "contrato",
    "urgente",
    "produccion",
    "demo",
)


@dataclass(frozen=True)
class RoutingDecision:
    urgency: Urgency
    category: AlertCategory
    target_z_codes: tuple[str, ...]
    reason: str


class UrgencyRouter:
    """Determines target Z-codes based on urgency hierarchy (P0..P3) and domain category."""

    def __init__(
        self,
        category_map: Mapping[AlertCategory, tuple[str, ...]] | None = None,
    ) -> None:
        self._category_map: dict[AlertCategory, tuple[str, ...]] = dict(
            DEFAULT_CATEGORY_SPECIALISTS
        )
        if category_map:
            self._category_map.update(category_map)

    @staticmethod
    def infer_urgency(
        text: str,
        *,
        base_urgency: Urgency = Urgency.P3_LOW,
    ) -> Urgency:
        """Deterministically elevates urgency when critical/high keywords appear."""
        lowered = text.lower()
        if any(token in lowered for token in _CRITICAL_KEYWORDS):
            return Urgency(min(int(base_urgency), int(Urgency.P0_CRITICAL)))
        if any(token in lowered for token in _HIGH_KEYWORDS):
            return Urgency(min(int(base_urgency), int(Urgency.P1_HIGH)))
        return base_urgency

    def route(
        self,
        urgency: Urgency,
        category: AlertCategory,
        *,
        explicit_z_codes: tuple[str, ...] = (),
    ) -> RoutingDecision:
        """Compute deduplicated target Z-codes honoring the urgency hierarchy."""
        ordered: list[str] = []

        def add_unique(*codes: str) -> None:
            for code in codes:
                norm = code.strip().upper()
                if norm and norm not in ordered:
                    ordered.append(norm)

        specialists = self._category_map.get(category, ("Z77",))

        if urgency == Urgency.P0_CRITICAL:
            # P0 always escalates to Architecture (Z77), AppSec (Z5), Operations (Z1), plus domain leads
            add_unique("Z77", "Z5", "Z1", *specialists)
            reason = f"P0_CRITICAL escalation ({category.value})"
        elif urgency == Urgency.P1_HIGH:
            # P1 notifies Architecture (Z77), Operations (Z1), and domain specialists
            add_unique("Z77", "Z1", *specialists)
            reason = f"P1_HIGH priority routing ({category.value})"
        elif urgency == Urgency.P2_MEDIUM:
            # P2 routes directly to domain specialists (includes Z77 oversight)
            add_unique(*specialists)
            reason = f"P2_MEDIUM specialist routing ({category.value})"
        else:
            # P3 routes minimally to avoid interrupting the whole team
            primary = specialists[0] if category != AlertCategory.GENERAL else "Z77"
            add_unique("Z77", primary)
            reason = f"P3_LOW low-noise routing ({category.value})"

        if explicit_z_codes:
            add_unique(*explicit_z_codes)
            reason = f"{reason} + explicit targets"

        return RoutingDecision(
            urgency=urgency,
            category=category,
            target_z_codes=tuple(ordered),
            reason=reason,
        )
