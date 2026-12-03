"""Unit tests for lazzarus-dispatch RBAC, HITL tokens, urgency routing, and HTTP bridge."""

from __future__ import annotations

import json
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from lazzarus_dispatch import (
    AlertCategory,
    CallerContext,
    DevAlertRequest,
    DryRunTransport,
    ExternalMessageRequest,
    HitlApprovalRequiredError,
    HitlTokenManager,
    LazarusDispatcher,
    PermissionDeniedError,
    PermissionLevel,
    Urgency,
    ZDirectory,
)
from lazzarus_dispatch.server import create_http_server
from lazzarus_dispatch.transports import build_mime_message


class LazarusDispatchTests(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = ZDirectory(
            {
                "Z77": "z77@lazzarus.test",
                "Z7": "z7@lazzarus.test",
                "Z6": "z6@lazzarus.test",
                "Z5": "z5@lazzarus.test",
                "Z4": "z4@lazzarus.test",
                "Z3": "z3@lazzarus.test",
                "Z2": "z2@lazzarus.test",
                "Z1": "z1@lazzarus.test",
            }
        )
        self.live_transport = DryRunTransport()
        self.live_transport.name = "mock-smtp"
        self.draft_transport = DryRunTransport()
        self.hitl = HitlTokenManager("test-secret-key-0123456789abcdef")
        self.dispatcher = LazarusDispatcher(
            directory=self.directory,
            transport=self.live_transport,
            draft_transport=self.draft_transport,
            sender_email="dispatch@lazzarus.test",
            hitl_manager=self.hitl,
        )

    def test_urgency_hierarchy_routing(self) -> None:
        agent = CallerContext("scyfa-core", PermissionLevel.LEVEL_2_AGENT_INTERNAL)

        # P0 Critical escalates to Z77, Z5, Z1 + category specialists
        p0 = self.dispatcher.send_dev_alert(
            agent,
            DevAlertRequest(
                title="Critical security anomaly",
                body="Detected repeated auth failures.",
                urgency=Urgency.P0_CRITICAL,
                category=AlertCategory.INTEGRATIONS,
            ),
        )
        self.assertEqual(p0.routed_z_codes, ("Z77", "Z5", "Z1", "Z4"))
        self.assertEqual(len(self.live_transport.sent), 1)
        self.assertIn("[P0 // CRITICO]", self.live_transport.sent[0].subject)

        # P3 Low minimizes noise
        p3 = self.dispatcher.send_dev_alert(
            agent,
            DevAlertRequest(
                title="Daily heartbeat",
                body="All local edge nodes healthy.",
                urgency=Urgency.P3_LOW,
                category=AlertCategory.GENERAL,
            ),
        )
        self.assertEqual(p3.routed_z_codes, ("Z77",))

    def test_website_ingress_permissions_and_capping(self) -> None:
        website = CallerContext("lazzarus-website", PermissionLevel.LEVEL_1_WEBSITE_INGRESS)

        # Website cannot directly fire P0_CRITICAL dev alerts
        with self.assertRaises(PermissionDeniedError):
            self.dispatcher.send_dev_alert(
                website,
                DevAlertRequest(
                    title="Fake P0",
                    body="Should be blocked",
                    urgency=Urgency.P0_CRITICAL,
                ),
            )

        # Website cannot send arbitrary external emails
        with self.assertRaises(PermissionDeniedError):
            self.dispatcher.send_on_behalf_of_lazzarus(
                website,
                ExternalMessageRequest(
                    to_email="victim@external.test",
                    subject="Unauthorized",
                    body="Blocked",
                ),
            )

        # Website contact with critical keyword is safely capped at P1_HIGH
        res = self.dispatcher.handle_website_contact(
            website,
            name="Enterprise Lead",
            organization="Org",
            reply_channel="lead@org.test",
            topic="Evaluación técnica de Scyfa",
            message="Queremos evaluar Scyfa para evitar cualquier vulnerabilidad y outage.",
        )
        self.assertEqual(res.urgency, Urgency.P1_HIGH)
        self.assertEqual(res.routed_z_codes, ("Z77", "Z1", "Z6"))

    def test_draft_only_agent_never_hits_live_transport(self) -> None:
        draft_agent = CallerContext("sandbox-agent", PermissionLevel.LEVEL_0_DRAFT_ONLY)
        res = self.dispatcher.send_on_behalf_of_lazzarus(
            draft_agent,
            ExternalMessageRequest(
                to_email="client@corp.test",
                subject="Draft proposal",
                body="Needs human review before dispatch.",
            ),
        )
        self.assertTrue(res.dry_run)
        self.assertEqual(len(self.live_transport.sent), 0)
        self.assertEqual(len(self.draft_transport.sent), 1)

    def test_external_hitl_enforcement_and_binding(self) -> None:
        agent_ext = CallerContext(
            "scyfa-executive",
            PermissionLevel.LEVEL_3_AGENT_EXTERNAL_HITL,
            source_system="scyfa-multiagent",
        )
        admin = CallerContext("z77-admin", PermissionLevel.LEVEL_4_ADMIN, operator_code="Z77")

        # Missing token -> rejected
        with self.assertRaises(HitlApprovalRequiredError):
            self.dispatcher.send_on_behalf_of_lazzarus(
                agent_ext,
                ExternalMessageRequest(
                    to_email="cto@client.test",
                    subject="Propuesta piloto Scyfa",
                    body="Contenido del correo.",
                ),
            )

        # Mint valid HITL token bound to (recipient, subject)
        token = self.dispatcher.mint_hitl_approval(
            admin,
            recipient_email="cto@client.test",
            subject="Propuesta piloto Scyfa",
            ttl_seconds=600,
        )

        # Tampering with recipient -> rejected
        with self.assertRaises(HitlApprovalRequiredError):
            self.dispatcher.send_on_behalf_of_lazzarus(
                agent_ext,
                ExternalMessageRequest(
                    to_email="other@client.test",
                    subject="Propuesta piloto Scyfa",
                    body="Contenido del correo.",
                    hitl_approval_token=token,
                ),
            )

        # Exact match -> succeeds and includes Z77 CC
        res = self.dispatcher.send_on_behalf_of_lazzarus(
            agent_ext,
            ExternalMessageRequest(
                to_email="cto@client.test",
                recipient_name="Equipo Directivo",
                subject="Propuesta piloto Scyfa",
                body="Enviamos resumen tecnico acordado.",
                cc_z_codes=("Z77",),
                hitl_approval_token=token,
            ),
        )
        self.assertTrue(res.ok)
        self.assertEqual(res.delivered_to, ("cto@client.test", "z77@lazzarus.test"))

        # Verify MIME message builds cleanly with HTML + plain parts
        mime = build_mime_message(self.live_transport.sent[-1])
        self.assertEqual(mime["Subject"], "Propuesta piloto Scyfa")
        self.assertEqual(mime["X-Lazarus-Mode"], "external_on_behalf")

    def test_http_bridge_auth_and_routing(self) -> None:
        registry = {
            "tok_agent": CallerContext("multiagent-1", PermissionLevel.LEVEL_2_AGENT_INTERNAL),
            "tok_web": CallerContext("website-1", PermissionLevel.LEVEL_1_WEBSITE_INGRESS),
        }
        server = create_http_server(self.dispatcher, registry, host="127.0.0.1", port=0)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            # 1) Unauthenticated request -> 401
            req_no_auth = Request(
                f"http://127.0.0.1:{port}/v1/alerts",
                data=b'{"title":"x","body":"y"}',
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with self.assertRaises(HTTPError) as ctx:
                urlopen(req_no_auth)
            self.assertEqual(ctx.exception.code, 401)

            # 2) Valid agent alert -> 200
            payload = json.dumps(
                {
                    "title": "Inference latency spike",
                    "body": "Edge latency exceeded budget on node 2.",
                    "urgency": "P1_HIGH",
                    "category": "ai_research",
                }
            ).encode("utf-8")
            req_ok = Request(
                f"http://127.0.0.1:{port}/v1/alerts",
                data=payload,
                headers={
                    "Content-Type": "application/json",
                    "Authorization": "Bearer tok_agent",
                },
                method="POST",
            )
            with urlopen(req_ok) as resp:
                self.assertEqual(resp.status, 200)
                data = json.loads(resp.read().decode("utf-8"))
                self.assertTrue(data["ok"])
                self.assertEqual(data["routed_z_codes"], ["Z77", "Z1", "Z7", "Z6"])

            # 3) Website trying external send -> 403
            req_forbidden = Request(
                f"http://127.0.0.1:{port}/v1/external",
                data=json.dumps(
                    {
                        "to_email": "someone@example.com",
                        "subject": "No",
                        "body": "No",
                    }
                ).encode("utf-8"),
                headers={
                    "Content-Type": "application/json",
                    "Authorization": "Bearer tok_web",
                },
                method="POST",
            )
            with self.assertRaises(HTTPError) as ctx2:
                urlopen(req_forbidden)
            self.assertEqual(ctx2.exception.code, 403)
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
