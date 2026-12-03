"""Main LazarusDispatcher facade coordinating RBAC, HITL, routing, templates, and SMTP."""

from __future__ import annotations

import os
import secrets
from typing import Any, Mapping

from .directory import DirectoryError, ZDirectory, is_valid_email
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
from .permissions import HitlTokenManager, PermissionDeniedError, PermissionPolicy
from .router import UrgencyRouter
from .templates import render_external_on_behalf, render_internal_alert
from .transports import DryRunTransport, EmailTransport, GmailSmtpTransport, SmtpConfig

_WEBSITE_TOPIC_MAP: dict[str, tuple[AlertCategory, Urgency]] = {
    "evaluación técnica de scyfa": (AlertCategory.B2B_SCYFA, Urgency.P1_HIGH),
    "arquitectura multiagente a medida": (AlertCategory.AI_RESEARCH, Urgency.P2_MEDIUM),
    "procesamiento local e ia corporativa": (AlertCategory.AI_RESEARCH, Urgency.P2_MEDIUM),
    "consulta general de negocio": (AlertCategory.GENERAL, Urgency.P3_LOW),
}


def _new_message_id(prefix: str) -> str:
    return f"LZ-{prefix}-{secrets.token_hex(4).upper()}"


class LazarusDispatcher:
    """Modular dispatch engine usable from Python multi-agent systems, CLI, or HTTP bridge."""

    def __init__(
        self,
        *,
        directory: ZDirectory,
        transport: EmailTransport,
        sender_email: str,
        sender_name: str = "Project Lazarus",
        default_reply_to: str | None = None,
        router: UrgencyRouter | None = None,
        hitl_manager: HitlTokenManager | None = None,
        draft_transport: DryRunTransport | None = None,
    ) -> None:
        self.directory = directory
        self.transport = transport
        self.sender_email = sender_email.strip()
        self.sender_name = sender_name.strip() or "Project Lazarus"
        self.default_reply_to = default_reply_to.strip() if default_reply_to else None
        self.router = router or UrgencyRouter()
        self.hitl_manager = hitl_manager
        self.policy = PermissionPolicy(hitl_manager=hitl_manager)
        self.draft_transport = draft_transport or DryRunTransport()

    @classmethod
    def from_env(
        cls,
        env: Mapping[str, str] | None = None,
        *,
        dry_run: bool = False,
    ) -> LazarusDispatcher:
        source = env if env is not None else os.environ
        directory = ZDirectory.from_env(source)
        smtp_config = SmtpConfig.from_env(source)

        hitl_secret = source.get("LAZZARUS_HITL_SECRET", "").strip()
        hitl_manager = (
            HitlTokenManager(hitl_secret) if len(hitl_secret) >= 16 else None
        )

        transport: EmailTransport = (
            DryRunTransport() if dry_run else GmailSmtpTransport(smtp_config)
        )
        sender_email = (
            smtp_config.username
            or directory.resolve_one("Z77")
            or "dispatch@lazzarus.local"
        )
        return cls(
            directory=directory,
            transport=transport,
            sender_email=sender_email,
            sender_name=source.get("LAZZARUS_SENDER_NAME", "Project Lazarus"),
            default_reply_to=source.get("LAZZARUS_REPLY_TO") or sender_email,
            hitl_manager=hitl_manager,
        )

    def mint_hitl_approval(
        self,
        caller: CallerContext,
        *,
        recipient_email: str,
        subject: str,
        ttl_seconds: int = 900,
    ) -> str:
        """Mint a Human-in-the-Loop approval token (strictly LEVEL_4_ADMIN only)."""
        if caller.permission_level < PermissionLevel.LEVEL_4_ADMIN:
            raise PermissionDeniedError(
                f"Caller '{caller.caller_id}' cannot mint Human-in-the-Loop tokens (requires LEVEL_4_ADMIN)."
            )
        if self.hitl_manager is None:
            raise ValueError(
                "Cannot mint HITL token without a configured HitlTokenManager (LAZZARUS_HITL_SECRET)."
            )
        if not is_valid_email(recipient_email):
            raise ValueError(f"Invalid recipient email: {recipient_email}")
        return self.hitl_manager.mint(
            recipient_email=recipient_email,
            subject=subject,
            ttl_seconds=ttl_seconds,
        )

    def send_dev_alert(
        self,
        caller: CallerContext,
        request: DevAlertRequest,
        *,
        mode: MessageMode = MessageMode.INTERNAL_DEV_ALERT,
    ) -> DispatchResult:
        """Route and deliver an internal alert to Project Lazarus developers by urgency."""
        allow_live = self.policy.authorize_internal_alert(
            caller,
            request.urgency,
            mode=mode,
        )

        decision = self.router.route(
            request.urgency,
            request.category,
            explicit_z_codes=request.explicit_z_codes,
        )
        resolved_codes, resolved_emails = self.directory.resolve_many(
            decision.target_z_codes,
            fallback_code="Z77",
        )
        if not resolved_emails:
            raise DirectoryError(
                f"No recipient email configured for routed Z-codes: {decision.target_z_codes}."
            )

        message_id = _new_message_id("ALERT")
        subject, text_body, html_body = render_internal_alert(
            message_id=message_id,
            title=request.title,
            body=request.body,
            urgency=decision.urgency,
            category=decision.category,
            caller=caller,
            routed_z_codes=resolved_codes,
            metadata=request.metadata,
        )

        envelope = RenderedEmail(
            message_id=message_id,
            sender_name=f"{self.sender_name} Dispatch",
            sender_email=self.sender_email,
            to_emails=resolved_emails,
            cc_emails=(),
            reply_to=request.reply_to or self.default_reply_to,
            subject=subject,
            text_body=text_body,
            html_body=html_body,
            mode=mode,
            urgency=decision.urgency,
            routed_z_codes=resolved_codes,
        )

        active_transport = self.transport if allow_live else self.draft_transport
        active_transport.send(envelope)

        return DispatchResult(
            ok=True,
            message_id=message_id,
            mode=mode,
            urgency=decision.urgency,
            caller_id=caller.caller_id,
            routed_z_codes=resolved_codes,
            delivered_to=resolved_emails,
            transport=active_transport.name,
            dry_run=(active_transport.name == "dry-run"),
            detail=decision.reason if allow_live else f"DRAFT_ONLY: {decision.reason}",
        )

    def send_on_behalf_of_lazzarus(
        self,
        caller: CallerContext,
        request: ExternalMessageRequest,
    ) -> DispatchResult:
        """Send a branded email on behalf of Project Lazarus with strict RBAC + HITL enforcement."""
        if not is_valid_email(request.to_email):
            raise ValueError(f"Invalid external recipient email: {request.to_email}")

        allow_live = self.policy.authorize_external_message(
            caller,
            recipient_email=request.to_email,
            subject=request.subject,
            hitl_token=request.hitl_approval_token,
        )

        cc_codes, cc_emails = self.directory.resolve_many(
            request.cc_z_codes,
            fallback_code="",
        )

        message_id = _new_message_id("EXT")
        subject, text_body, html_body = render_external_on_behalf(
            message_id=message_id,
            subject=request.subject,
            body=request.body,
            recipient_name=request.recipient_name,
            sender_name=self.sender_name,
            caller=caller,
        )

        envelope = RenderedEmail(
            message_id=message_id,
            sender_name=self.sender_name,
            sender_email=self.sender_email,
            to_emails=(request.to_email.strip(),),
            cc_emails=cc_emails,
            reply_to=request.reply_to or self.default_reply_to,
            subject=subject,
            text_body=text_body,
            html_body=html_body,
            mode=MessageMode.EXTERNAL_ON_BEHALF,
            urgency=Urgency.P1_HIGH,
            routed_z_codes=cc_codes,
        )

        active_transport = self.transport if allow_live else self.draft_transport
        active_transport.send(envelope)

        return DispatchResult(
            ok=True,
            message_id=message_id,
            mode=MessageMode.EXTERNAL_ON_BEHALF,
            urgency=Urgency.P1_HIGH,
            caller_id=caller.caller_id,
            routed_z_codes=cc_codes,
            delivered_to=(request.to_email.strip(), *cc_emails),
            transport=active_transport.name,
            dry_run=(active_transport.name == "dry-run"),
            detail=(
                "External message dispatched on behalf of Project Lazarus"
                if allow_live
                else "DRAFT_ONLY: External message staged without SMTP transmission"
            ),
        )

    def handle_website_contact(
        self,
        caller: CallerContext,
        *,
        name: str,
        reply_channel: str,
        topic: str,
        message: str,
        organization: str = "",
        extra_metadata: Mapping[str, Any] | None = None,
    ) -> DispatchResult:
        """Bridge for `lazzarus_website` (/api/contact): maps website topic to Z-code urgency."""
        category, base_urgency = _WEBSITE_TOPIC_MAP.get(
            topic.strip().lower(),
            (AlertCategory.GENERAL, Urgency.P3_LOW),
        )
        inferred = self.router.infer_urgency(
            f"{topic} {message}",
            base_urgency=base_urgency,
        )

        # Website ingress is never allowed to self-escalate to P0_CRITICAL directly
        if (
            caller.permission_level == PermissionLevel.LEVEL_1_WEBSITE_INGRESS
            and inferred == Urgency.P0_CRITICAL
        ):
            inferred = Urgency.P1_HIGH

        reply_to = reply_channel if is_valid_email(reply_channel) else None
        metadata: dict[str, Any] = {
            "remitente": name.strip(),
            "organizacion": organization.strip() or "[NO ESPECIFICADA]",
            "canal_respuesta": reply_channel.strip(),
            "asunto_web": topic.strip(),
        }
        if extra_metadata:
            metadata.update(extra_metadata)

        return self.send_dev_alert(
            caller,
            DevAlertRequest(
                title=f"Contacto web: {topic.strip()}",
                body=message.strip(),
                urgency=inferred,
                category=category,
                metadata=metadata,
                reply_to=reply_to,
            ),
            mode=MessageMode.WEBSITE_CONTACT,
        )
