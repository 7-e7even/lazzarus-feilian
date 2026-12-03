"""RBAC permission policy engine and Human-in-the-Loop (HITL) HMAC approval tokens."""

from __future__ import annotations

import hashlib
import hmac
import time

from .models import CallerContext, MessageMode, PermissionLevel, Urgency


class PermissionDeniedError(PermissionError):
    """Raised when a caller attempts an action beyond its RBAC tier."""


class HitlApprovalRequiredError(PermissionDeniedError):
    """Raised when an external outbound email lacks a valid Human-in-the-Loop token."""


class HitlTokenManager:
    """Mints and verifies time-bound HMAC-SHA256 Human-in-the-Loop approval tokens.

    Tokens are cryptographically bound to (recipient_email, subject, expiration) so an
    approved draft cannot be repurposed by an agent to email someone else.
    """

    def __init__(self, secret: str) -> None:
        if len(secret.strip()) < 16:
            raise ValueError(
                "HITL secret must be at least 16 characters long."
            )
        self._secret = secret.strip().encode("utf-8")

    def _sign(self, recipient_email: str, subject: str, expires_at: int) -> str:
        canonical = (
            f"{recipient_email.strip().lower()}|{subject.strip()}|{expires_at}"
        ).encode("utf-8")
        return hmac.new(self._secret, canonical, hashlib.sha256).hexdigest()

    def mint(
        self,
        *,
        recipient_email: str,
        subject: str,
        ttl_seconds: int = 900,
        now: int | None = None,
    ) -> str:
        """Create a signed token valid for `ttl_seconds` (default 15 minutes)."""
        if ttl_seconds <= 0:
            raise ValueError("ttl_seconds must be positive.")
        current = int(time.time()) if now is None else now
        expires_at = current + ttl_seconds
        signature = self._sign(recipient_email, subject, expires_at)
        return f"hitl1.{expires_at}.{signature}"

    def verify(
        self,
        token: str | None,
        *,
        recipient_email: str,
        subject: str,
        now: int | None = None,
    ) -> bool:
        if not token or not token.startswith("hitl1."):
            return False
        parts = token.split(".")
        if len(parts) != 3:
            return False
        _, exp_raw, provided_sig = parts
        try:
            expires_at = int(exp_raw)
        except ValueError:
            return False

        current = int(time.time()) if now is None else now
        if expires_at < current:
            return False

        expected_sig = self._sign(recipient_email, subject, expires_at)
        return hmac.compare_digest(provided_sig, expected_sig)


class PermissionPolicy:
    """Evaluates RBAC rules for websites, multi-agent systems, and human operators."""

    def __init__(self, hitl_manager: HitlTokenManager | None = None) -> None:
        self._hitl = hitl_manager

    def authorize_internal_alert(
        self,
        caller: CallerContext,
        urgency: Urgency,
        *,
        mode: MessageMode = MessageMode.INTERNAL_DEV_ALERT,
    ) -> bool:
        """Return True if real delivery is permitted, False if forced to draft-only.

        Raises PermissionDeniedError when the caller lacks privilege for the requested urgency.
        """
        level = caller.permission_level

        if level == PermissionLevel.LEVEL_0_DRAFT_ONLY:
            return False

        if level == PermissionLevel.LEVEL_1_WEBSITE_INGRESS:
            if mode == MessageMode.INTERNAL_DEV_ALERT and urgency == Urgency.P0_CRITICAL:
                raise PermissionDeniedError(
                    f"Caller '{caller.caller_id}' (LEVEL_1_WEBSITE_INGRESS) cannot trigger P0_CRITICAL alerts."
                )
            return True

        if level >= PermissionLevel.LEVEL_2_AGENT_INTERNAL:
            return True

        raise PermissionDeniedError(
            f"Unsupported permission level for caller '{caller.caller_id}'."
        )

    def authorize_external_message(
        self,
        caller: CallerContext,
        *,
        recipient_email: str,
        subject: str,
        hitl_token: str | None,
    ) -> bool:
        """Return True if real external send is allowed, False if forced to draft-only.

        Enforces mandatory Human-in-the-Loop verification for LEVEL_3_AGENT_EXTERNAL_HITL.
        """
        level = caller.permission_level

        if level == PermissionLevel.LEVEL_0_DRAFT_ONLY:
            return False

        if level < PermissionLevel.LEVEL_3_AGENT_EXTERNAL_HITL:
            raise PermissionDeniedError(
                f"Caller '{caller.caller_id}' ({level.name}) is not permitted to send external emails on behalf of Project Lazarus."
            )

        if level == PermissionLevel.LEVEL_4_ADMIN:
            return True

        # LEVEL_3_AGENT_EXTERNAL_HITL strictly requires a verified HITL token
        if self._hitl is None:
            raise HitlApprovalRequiredError(
                "HITL token verification is required for LEVEL_3_AGENT_EXTERNAL_HITL, but no LAZZARUS_HITL_SECRET is configured."
            )

        if not self._hitl.verify(
            hitl_token,
            recipient_email=recipient_email,
            subject=subject,
        ):
            raise HitlApprovalRequiredError(
                f"Caller '{caller.caller_id}' requires a valid, unexpired Human-in-the-Loop approval token bound to recipient and subject."
            )

        return True
