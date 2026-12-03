"""Production Google / Gmail SMTP transport using Python stdlib (zero dependencies)."""

from __future__ import annotations

import os
import smtplib
import ssl
from dataclasses import dataclass
from email.message import EmailMessage
from email.utils import formataddr
from typing import Mapping

from ..models import RenderedEmail
from .base import TransportError


@dataclass(frozen=True)
class SmtpConfig:
    host: str = "smtp.gmail.com"
    port: int = 465
    use_ssl: bool = True
    username: str = ""
    app_password: str = ""
    timeout_seconds: float = 15.0

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> SmtpConfig:
        source = env if env is not None else os.environ
        port_raw = source.get("LAZZARUS_SMTP_PORT", "465").strip() or "465"
        use_ssl_raw = source.get("LAZZARUS_SMTP_USE_SSL", "true").strip().lower()
        return cls(
            host=source.get("LAZZARUS_SMTP_HOST", "smtp.gmail.com").strip()
            or "smtp.gmail.com",
            port=int(port_raw),
            use_ssl=use_ssl_raw not in ("0", "false", "no"),
            username=source.get("LAZZARUS_SMTP_USER", "").strip(),
            app_password=source.get("LAZZARUS_SMTP_APP_PASSWORD", "").strip(),
        )


def build_mime_message(envelope: RenderedEmail) -> EmailMessage:
    """Serialize a RenderedEmail into a RFC-5322 multipart/alternative EmailMessage."""
    msg = EmailMessage()
    msg["From"] = formataddr((envelope.sender_name, envelope.sender_email))
    msg["To"] = ", ".join(envelope.to_emails)
    if envelope.cc_emails:
        msg["Cc"] = ", ".join(envelope.cc_emails)
    if envelope.reply_to:
        msg["Reply-To"] = envelope.reply_to
    msg["Subject"] = envelope.subject
    msg["X-Lazarus-Message-ID"] = envelope.message_id
    msg["X-Lazarus-Mode"] = envelope.mode.value
    msg["X-Lazarus-Urgency"] = envelope.urgency.name

    msg.set_content(envelope.text_body, subtype="plain", charset="utf-8")
    msg.add_alternative(envelope.html_body, subtype="html", charset="utf-8")
    return msg


class GmailSmtpTransport:
    """Sends emails through Google / Gmail SMTP using TLS and an App Password."""

    name = "gmail-smtp"

    def __init__(self, config: SmtpConfig) -> None:
        self._config = config

    def _validate_credentials(self) -> None:
        if not self._config.username or not self._config.app_password:
            raise TransportError(
                "LAZZARUS_SMTP_USER and LAZZARUS_SMTP_APP_PASSWORD must be configured for Gmail SMTP."
            )

    def verify_connection(self) -> bool:
        """Perform an authenticated SMTP NOOP handshake without sending an email."""
        self._validate_credentials()
        context = ssl.create_default_context()
        try:
            if self._config.use_ssl:
                with smtplib.SMTP_SSL(
                    self._config.host,
                    self._config.port,
                    timeout=self._config.timeout_seconds,
                    context=context,
                ) as server:
                    server.login(self._config.username, self._config.app_password)
                    status, _ = server.noop()
                    return status == 250
            with smtplib.SMTP(
                self._config.host,
                self._config.port,
                timeout=self._config.timeout_seconds,
            ) as server:
                server.ehlo()
                server.starttls(context=context)
                server.ehlo()
                server.login(self._config.username, self._config.app_password)
                status, _ = server.noop()
                return status == 250
        except (smtplib.SMTPException, OSError) as exc:
            raise TransportError(f"SMTP verification failed: {exc}") from exc

    def send(self, email: RenderedEmail) -> None:
        self._validate_credentials()
        if not email.to_emails:
            raise TransportError("Cannot send email without at least one recipient.")

        mime_msg = build_mime_message(email)
        all_recipients = list(email.to_emails) + list(email.cc_emails)
        context = ssl.create_default_context()

        try:
            if self._config.use_ssl:
                with smtplib.SMTP_SSL(
                    self._config.host,
                    self._config.port,
                    timeout=self._config.timeout_seconds,
                    context=context,
                ) as server:
                    server.login(self._config.username, self._config.app_password)
                    server.send_message(
                        mime_msg,
                        from_addr=self._config.username,
                        to_addrs=all_recipients,
                    )
                return

            with smtplib.SMTP(
                self._config.host,
                self._config.port,
                timeout=self._config.timeout_seconds,
            ) as server:
                server.ehlo()
                server.starttls(context=context)
                server.ehlo()
                server.login(self._config.username, self._config.app_password)
                server.send_message(
                    mime_msg,
                    from_addr=self._config.username,
                    to_addrs=all_recipients,
                )
        except (smtplib.SMTPException, OSError) as exc:
            raise TransportError(f"Gmail SMTP delivery failed: {exc}") from exc
