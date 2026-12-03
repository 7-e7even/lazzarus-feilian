"""Zero-dependency asyncio RFC-5321 Inbound SMTP server for Project Lazarus mailboxes.

Runs on any always-on Linux/macOS/Windows machine to receive mail for each member's
@<domain> address (e.g. z77@lazzarus.dev, elias.ferro@lazzarus.dev, z5@lazzarus.dev),
store it safely in local Maildir/JSONL storage, and optionally forward real-time
urgency alerts via LazarusDispatcher.
"""

from __future__ import annotations

import asyncio
import ssl
import time
from dataclasses import dataclass
from typing import Callable

from ..dispatcher import LazarusDispatcher
from ..models import CallerContext, DevAlertRequest, PermissionLevel
from .mailboxes import MailboxRegistry, MailboxTarget, strip_angle_brackets
from .storage import LocalMailboxStore, StoredMailRecord


@dataclass(frozen=True)
class InboundSmtpConfig:
    host: str = "0.0.0.0"
    port: int = 2525
    hostname: str = "mail.lazzarus.local"
    max_message_bytes: int = 10 * 1024 * 1024  # 10 MB
    max_recipients_per_tx: int = 10
    command_timeout_seconds: float = 60.0
    max_messages_per_ip_per_hour: int = 60
    tls_certfile: str | None = None
    tls_keyfile: str | None = None
    forward_alerts: bool = False


class _IpRateLimiter:
    def __init__(self, max_per_hour: int) -> None:
        self._max = max_per_hour
        self._buckets: dict[str, tuple[int, float]] = {}

    def allow(self, ip: str) -> bool:
        now = time.monotonic()
        if len(self._buckets) > 4096:
            self._buckets = {k: v for k, v in self._buckets.items() if v[1] > now}
        count, reset_at = self._buckets.get(ip, (0, now + 3600.0))
        if reset_at <= now:
            self._buckets[ip] = (1, now + 3600.0)
            return True
        if count >= self._max:
            return False
        self._buckets[ip] = (count + 1, reset_at)
        return True


def _extract_address_arg(arg: str, prefix: str) -> str | None:
    upper = arg.upper()
    if not upper.startswith(prefix):
        return None
    rest = arg[len(prefix) :].strip()
    # Strip optional ESMTP parameters (e.g. SIZE=1234 BODY=8BITMIME)
    addr_token = rest.split(" ", 1)[0].strip()
    if addr_token == "<>":
        return ""
    cleaned = strip_angle_brackets(addr_token)
    return cleaned if "@" in cleaned else None


class LazarusSmtpServer:
    """Async RFC-5321 Inbound SMTP server with strict anti-open-relay and local mailbox storage."""

    def __init__(
        self,
        *,
        registry: MailboxRegistry,
        store: LocalMailboxStore,
        config: InboundSmtpConfig | None = None,
        dispatcher: LazarusDispatcher | None = None,
        on_stored: Callable[[StoredMailRecord], None] | None = None,
    ) -> None:
        self.registry = registry
        self.store = store
        self.config = config or InboundSmtpConfig(hostname=f"mail.{registry.domain}")
        self.dispatcher = dispatcher
        self.on_stored = on_stored
        self._rate_limiter = _IpRateLimiter(self.config.max_messages_per_ip_per_hour)
        self._ssl_context: ssl.SSLContext | None = None
        if self.config.tls_certfile and self.config.tls_keyfile:
            ctx = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
            ctx.load_cert_chain(
                certfile=self.config.tls_certfile,
                keyfile=self.config.tls_keyfile,
            )
            self._ssl_context = ctx
        self._server: asyncio.AbstractServer | None = None

    @property
    def bound_port(self) -> int:
        if not self._server or not self._server.sockets:
            return self.config.port
        return int(self._server.sockets[0].getsockname()[1])

    async def start(self) -> None:
        self._server = await asyncio.start_server(
            self._handle_client,
            host=self.config.host,
            port=self.config.port,
        )

    async def stop(self) -> None:
        if self._server is not None:
            self._server.close()
            await self._server.wait_closed()
            self._server = None

    async def serve_forever(self) -> None:
        await self.start()
        assert self._server is not None
        async with self._server:
            await self._server.serve_forever()

    def _forward_if_enabled(
        self,
        target: MailboxTarget,
        record: StoredMailRecord,
    ) -> None:
        if not self.config.forward_alerts or self.dispatcher is None:
            return
        caller = CallerContext(
            caller_id="lazzarus-inbound-smtp",
            permission_level=PermissionLevel.LEVEL_2_AGENT_INTERNAL,
            source_system=f"smtp:{self.registry.domain}",
        )
        inferred = self.dispatcher.router.infer_urgency(
            f"{record.subject} {record.preview}",
            base_urgency=target.default_urgency,
        )
        try:
            self.dispatcher.send_dev_alert(
                caller,
                DevAlertRequest(
                    title=f"[INBOX {target.z_code}] {record.subject}",
                    body=(
                        f"Nuevo correo recibido en {target.address}\n"
                        f"De: {record.mail_from or '<>'}\n"
                        f"Archivo local: {record.eml_path}\n\n"
                        f"Vista previa:\n{record.preview}"
                    ),
                    urgency=inferred,
                    category=target.default_category,
                    explicit_z_codes=(target.z_code,),
                    metadata={
                        "inbound_id": record.message_id,
                        "mailbox": target.address,
                        "mail_from": record.mail_from,
                        "size_bytes": record.size_bytes,
                    },
                    reply_to=record.mail_from or None,
                ),
            )
        except Exception:
            # Never fail SMTP acceptance if optional outbound notification fails
            return

    async def _send_line(self, writer: asyncio.StreamWriter, line: str) -> None:
        writer.write(f"{line}\r\n".encode("utf-8"))
        await writer.drain()

    async def _handle_client(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
    ) -> None:
        peer = writer.get_extra_info("peername")
        peer_ip = str(peer[0]) if peer else "unknown"

        mail_from: str | None = None
        recipients: list[MailboxTarget] = []
        greeted = False
        tls_active = False

        try:
            await self._send_line(
                writer,
                f"220 {self.config.hostname} ESMTP LazarusMail Ready",
            )

            while True:
                try:
                    raw_line = await asyncio.wait_for(
                        reader.readline(),
                        timeout=self.config.command_timeout_seconds,
                    )
                except asyncio.TimeoutError:
                    await self._send_line(writer, "421 4.4.2 Idle timeout exceeded")
                    break

                if not raw_line:
                    break

                line = raw_line.decode("utf-8", errors="replace").strip()
                if not line:
                    continue

                parts = line.split(" ", 1)
                cmd = parts[0].upper()
                arg = parts[1].strip() if len(parts) > 1 else ""

                if cmd == "HELO":
                    greeted = True
                    mail_from = None
                    recipients.clear()
                    await self._send_line(writer, f"250 {self.config.hostname}")

                elif cmd == "EHLO":
                    greeted = True
                    mail_from = None
                    recipients.clear()
                    caps = [
                        f"250-{self.config.hostname}",
                        f"250-SIZE {self.config.max_message_bytes}",
                        "250-8BITMIME",
                        "250-SMTPUTF8",
                    ]
                    if self._ssl_context is not None and not tls_active:
                        caps.append("250-STARTTLS")
                    caps.append("250 HELP")
                    for cap in caps:
                        await self._send_line(writer, cap)

                elif cmd == "STARTTLS":
                    if self._ssl_context is None or tls_active:
                        await self._send_line(writer, "454 4.7.0 TLS not available")
                        continue
                    await self._send_line(writer, "220 2.0.0 Ready to start TLS")
                    await writer.start_tls(self._ssl_context)
                    tls_active = True
                    greeted = False
                    mail_from = None
                    recipients.clear()

                elif cmd == "NOOP":
                    await self._send_line(writer, "250 2.0.0 OK")

                elif cmd == "RSET":
                    mail_from = None
                    recipients.clear()
                    await self._send_line(writer, "250 2.0.0 Reset OK")

                elif cmd == "VRFY":
                    # Anti-enumeration best practice
                    await self._send_line(
                        writer,
                        "252 2.5.2 Cannot VRFY user, but will accept message if valid",
                    )

                elif cmd == "QUIT":
                    await self._send_line(writer, f"221 2.0.0 {self.config.hostname} closing connection")
                    break

                elif cmd == "MAIL":
                    if not greeted:
                        await self._send_line(writer, "503 5.5.1 Send EHLO/HELO first")
                        continue
                    parsed_from = _extract_address_arg(arg, "FROM:")
                    if parsed_from is None:
                        await self._send_line(writer, "501 5.1.7 Bad sender address syntax")
                        continue
                    mail_from = parsed_from
                    recipients.clear()
                    await self._send_line(writer, "250 2.1.0 Originator OK")

                elif cmd == "RCPT":
                    if mail_from is None:
                        await self._send_line(writer, "503 5.5.1 Need MAIL command first")
                        continue
                    if len(recipients) >= self.config.max_recipients_per_tx:
                        await self._send_line(writer, "452 4.5.3 Too many recipients")
                        continue
                    parsed_to = _extract_address_arg(arg, "TO:")
                    if not parsed_to:
                        await self._send_line(writer, "501 5.1.3 Bad recipient address syntax")
                        continue
                    target = self.registry.resolve_recipient(parsed_to)
                    if target is None:
                        # Distinguish external open-relay attempt vs unknown local mailbox
                        if parsed_to.lower().endswith(f"@{self.registry.domain}"):
                            await self._send_line(writer, "550 5.1.1 Mailbox does not exist")
                        else:
                            await self._send_line(writer, "550 5.7.1 Relaying denied")
                        continue
                    recipients.append(target)
                    await self._send_line(writer, f"250 2.1.5 Recipient {target.z_code} OK")

                elif cmd == "DATA":
                    if mail_from is None or not recipients:
                        await self._send_line(writer, "503 5.5.1 Need valid MAIL and RCPT first")
                        continue
                    if not self._rate_limiter.allow(peer_ip):
                        await self._send_line(writer, "421 4.7.0 Rate limit exceeded")
                        break

                    await self._send_line(writer, "354 End data with <CR><LF>.<CR><LF>")
                    chunks: list[bytes] = []
                    total_bytes = 0
                    oversized = False

                    while True:
                        try:
                            data_line = await asyncio.wait_for(
                                reader.readline(),
                                timeout=self.config.command_timeout_seconds,
                            )
                        except asyncio.TimeoutError:
                            await self._send_line(writer, "421 4.4.2 Data timeout")
                            return
                        if not data_line:
                            return
                        if data_line in (b".\r\n", b".\n"):
                            break
                        # RFC-5321 Section 4.5.2 dot-unstuffing
                        if data_line.startswith(b".."):
                            data_line = data_line[1:]
                        total_bytes += len(data_line)
                        if total_bytes > self.config.max_message_bytes:
                            oversized = True
                        elif not oversized:
                            chunks.append(data_line)

                    if oversized:
                        mail_from = None
                        recipients.clear()
                        await self._send_line(
                            writer,
                            "552 5.3.4 Message size exceeds fixed maximum limit",
                        )
                        continue

                    raw_email = b"".join(chunks)
                    stored_ids: list[str] = []
                    seen_codes: set[str] = set()
                    for target in recipients:
                        if target.z_code in seen_codes:
                            continue
                        seen_codes.add(target.z_code)
                        record = self.store.store(
                            z_code=target.z_code,
                            recipient=target.address,
                            mail_from=mail_from,
                            raw_bytes=raw_email,
                        )
                        stored_ids.append(record.message_id)
                        if self.on_stored:
                            self.on_stored(record)
                        self._forward_if_enabled(target, record)

                    mail_from = None
                    recipients.clear()
                    await self._send_line(
                        writer,
                        f"250 2.0.0 Queued ({', '.join(stored_ids)})",
                    )

                else:
                    await self._send_line(writer, "502 5.5.1 Command not implemented")
        finally:
            try:
                writer.close()
                await writer.wait_closed()
            except Exception:
                pass
