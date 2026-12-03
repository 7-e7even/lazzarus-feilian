"""End-to-end integration tests for the custom Project Lazarus Inbound SMTP server."""

from __future__ import annotations

import asyncio
import smtplib
import tempfile
import threading
import unittest
from email.message import EmailMessage

from lazzarus_dispatch import (
    DryRunTransport,
    InboundSmtpConfig,
    LazarusDispatcher,
    LazarusSmtpServer,
    LocalMailboxStore,
    MailboxRegistry,
    ZDirectory,
)


class InboundSmtpServerTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.store = LocalMailboxStore(self._tmpdir.name)
        self.registry = MailboxRegistry("lazzarus.test")
        self.alert_transport = DryRunTransport()
        self.alert_transport.name = "mock-forward-smtp"

        self.dispatcher = LazarusDispatcher(
            directory=ZDirectory(
                {
                    "Z77": "z77@external.test",
                    "Z5": "z5@external.test",
                    "Z1": "z1@external.test",
                }
            ),
            transport=self.alert_transport,
            sender_email="dispatch@lazzarus.test",
        )

        self.config = InboundSmtpConfig(
            host="127.0.0.1",
            port=0,
            hostname="mail.lazzarus.test",
            max_message_bytes=4096,
            forward_alerts=True,
        )
        self.server = LazarusSmtpServer(
            registry=self.registry,
            store=self.store,
            config=self.config,
            dispatcher=self.dispatcher,
        )

        self._loop = asyncio.new_event_loop()
        self._ready = threading.Event()
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()
        self._ready.wait(timeout=5.0)
        self.port = self.server.bound_port

    def _run_loop(self) -> None:
        asyncio.set_event_loop(self._loop)
        self._loop.run_until_complete(self.server.start())
        self._ready.set()
        self._loop.run_forever()

    def tearDown(self) -> None:
        fut = asyncio.run_coroutine_threadsafe(self.server.stop(), self._loop)
        fut.result(timeout=5.0)
        self._loop.call_soon_threadsafe(self._loop.stop)
        self._thread.join(timeout=5.0)
        self._loop.close()
        self._tmpdir.cleanup()

    def test_valid_member_delivery_storage_and_alert_forwarding(self) -> None:
        msg = EmailMessage()
        msg["From"] = "cliente@empresa.example"
        msg["To"] = "mateo.varga@lazzarus.test, z77+piloto@lazzarus.test"
        msg["Subject"] = "Revision urgente de seguridad"
        msg.set_content("Detectamos un reporte de vulnerabilidad que requiere revision.")

        with smtplib.SMTP("127.0.0.1", self.port, timeout=5) as client:
            client.ehlo("remote.empresa.example")
            client.send_message(msg)

        # Stored in both Z5 (mateo.varga) and Z77 (z77+piloto) local Maildir boxes
        z5_inbox = self.store.list_messages("Z5")
        z77_inbox = self.store.list_messages("Z77")
        self.assertEqual(len(z5_inbox), 1)
        self.assertEqual(len(z77_inbox), 1)
        self.assertEqual(z5_inbox[0].subject, "Revision urgente de seguridad")
        self.assertIn("vulnerabilidad", z5_inbox[0].preview)

        # Verify raw .eml file is readable on disk
        raw_eml = self.store.read_raw_eml("Z5", z5_inbox[0].message_id)
        self.assertIn(b"Revision urgente de seguridad", raw_eml)

        # Forwarded real-time urgency alerts triggered via LazarusDispatcher
        self.assertEqual(len(self.alert_transport.sent), 2)
        self.assertIn("[P0 // CRITICO]", self.alert_transport.sent[0].subject)

    def test_open_relay_and_unknown_mailbox_rejected(self) -> None:
        with smtplib.SMTP("127.0.0.1", self.port, timeout=5) as client:
            client.ehlo("scanner.example")
            client.mail("attacker@spam.example")

            # External domain -> 550 Relaying denied
            code_relay, resp_relay = client.rcpt("victim@gmail.com")
            self.assertEqual(code_relay, 550)
            self.assertIn(b"Relaying denied", resp_relay)

            # Unknown local user -> 550 Mailbox does not exist
            code_unknown, resp_unknown = client.rcpt("inexistente@lazzarus.test")
            self.assertEqual(code_unknown, 550)
            self.assertIn(b"does not exist", resp_unknown)

    def test_oversized_message_rejected_with_552(self) -> None:
        big_msg = EmailMessage()
        big_msg["From"] = "sender@example.com"
        big_msg["To"] = "z77@lazzarus.test"
        big_msg["Subject"] = "Payload gigante"
        big_msg.set_content("A" * 8192)

        with smtplib.SMTP("127.0.0.1", self.port, timeout=5) as client:
            client.ehlo("sender.example")
            with self.assertRaises(smtplib.SMTPDataError) as ctx:
                client.send_message(big_msg)
            self.assertEqual(ctx.exception.smtp_code, 552)

        self.assertEqual(len(self.store.list_messages("Z77")), 0)


if __name__ == "__main__":
    unittest.main()
