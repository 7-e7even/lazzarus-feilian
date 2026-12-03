"""Environment-only Z-code to email directory (Zero hardcoded personal emails)."""

from __future__ import annotations

import json
import os
import re
from typing import Iterable, Mapping

OFFICIAL_Z_CODES: tuple[str, ...] = (
    "Z77",
    "Z7",
    "Z6",
    "Z1",
    "Z2",
    "Z3",
    "Z4",
    "Z5",
)

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class DirectoryError(ValueError):
    """Raised when Z-code recipient configuration is invalid or missing."""


def is_valid_email(value: str) -> bool:
    return bool(_EMAIL_RE.match(value.strip()))


class ZDirectory:
    """Resolves Project Lazarus Z-codes into email addresses exclusively from env/runtime config."""

    def __init__(self, mapping: Mapping[str, str] | None = None) -> None:
        self._entries: dict[str, str] = {}
        if mapping:
            for code, email in mapping.items():
                normalized_code = code.strip().upper()
                normalized_email = email.strip()
                if not normalized_code or not normalized_email:
                    continue
                if not is_valid_email(normalized_email):
                    raise DirectoryError(
                        f"Invalid email address configured for {normalized_code}."
                    )
                self._entries[normalized_code] = normalized_email

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> ZDirectory:
        source = env if env is not None else os.environ
        merged: dict[str, str] = {}

        raw_json = source.get("LAZZARUS_DIRECTORY_JSON", "").strip()
        if raw_json:
            try:
                parsed = json.loads(raw_json)
            except json.JSONDecodeError as exc:
                raise DirectoryError(
                    "LAZZARUS_DIRECTORY_JSON is not valid JSON."
                ) from exc
            if not isinstance(parsed, dict):
                raise DirectoryError("LAZZARUS_DIRECTORY_JSON must be a JSON object.")
            for key, val in parsed.items():
                if isinstance(key, str) and isinstance(val, str) and val.strip():
                    merged[key.strip().upper()] = val.strip()

        # Individual env vars override JSON map (e.g. LAZZARUS_EMAIL_Z77)
        prefix = "LAZZARUS_EMAIL_"
        for env_key, env_val in source.items():
            if env_key.startswith(prefix) and env_val.strip():
                z_code = env_key[len(prefix) :].strip().upper()
                merged[z_code] = env_val.strip()

        return cls(merged)

    def configured_codes(self) -> tuple[str, ...]:
        return tuple(sorted(self._entries.keys()))

    def resolve_one(self, z_code: str) -> str | None:
        return self._entries.get(z_code.strip().upper())

    def resolve_many(
        self,
        z_codes: Iterable[str],
        *,
        fallback_code: str = "Z77",
    ) -> tuple[tuple[str, ...], tuple[str, ...]]:
        """Resolve Z-codes into deduplicated (resolved_codes, resolved_emails).

        Falls back to `fallback_code` (Z77) if none of the target specialist codes
        currently have an address configured, preventing dropped alerts.
        """
        resolved_codes: list[str] = []
        resolved_emails: list[str] = []
        seen_emails: set[str] = set()

        for raw_code in z_codes:
            code = raw_code.strip().upper()
            email = self._entries.get(code)
            if email and email.lower() not in seen_emails:
                seen_emails.add(email.lower())
                resolved_codes.append(code)
                resolved_emails.append(email)

        if not resolved_emails and fallback_code:
            fallback_email = self._entries.get(fallback_code.upper())
            if fallback_email:
                resolved_codes.append(fallback_code.upper())
                resolved_emails.append(fallback_email)

        return tuple(resolved_codes), tuple(resolved_emails)
