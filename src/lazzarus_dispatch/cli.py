"""Command-line interface for lazzarus-dispatch (outbound SMTP, HITL, HTTP bridge, and inbound SMTP server)."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from dataclasses import asdict

from .dispatcher import LazarusDispatcher
from .inbound import (
    InboundSmtpConfig,
    LazarusSmtpServer,
    LocalMailboxStore,
    MailboxRegistry,
)
from .models import (
    AlertCategory,
    CallerContext,
    DevAlertRequest,
    PermissionLevel,
    Urgency,
)
from .server import create_http_server, load_caller_registry
from .transports import GmailSmtpTransport, SmtpConfig


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="lazzarus-dispatch",
        description="Project Lazarus modular mail dispatch, RBAC, HITL, and custom inbound SMTP CLI.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # verify-smtp
    sub.add_parser("verify-smtp", help="Verify outbound Google / Gmail SMTP credentials via NOOP.")

    # mint-hitl
    mint_p = sub.add_parser(
        "mint-hitl",
        help="Mint a signed Human-in-the-Loop token for an agent external email.",
    )
    mint_p.add_argument("--to", required=True, help="External recipient email.")
    mint_p.add_argument("--subject", required=True, help="Exact approved email subject.")
    mint_p.add_argument("--ttl", type=int, default=900, help="Token lifetime in seconds.")

    # send-alert
    alert_p = sub.add_parser(
        "send-alert",
        help="Dispatch an internal developer alert routed by urgency and category.",
    )
    alert_p.add_argument("--title", required=True)
    alert_p.add_argument("--body", required=True)
    alert_p.add_argument(
        "--urgency",
        default="P2_MEDIUM",
        choices=[u.name for u in Urgency],
    )
    alert_p.add_argument(
        "--category",
        default="general",
        choices=[c.value for c in AlertCategory],
    )
    alert_p.add_argument("--dry-run", action="store_true")

    # serve (HTTP JSON bridge)
    serve_p = sub.add_parser(
        "serve",
        help="Start the authenticated HTTP JSON bridge for website / non-Python callers.",
    )
    serve_p.add_argument("--host", default=os.environ.get("LAZZARUS_HTTP_HOST", "127.0.0.1"))
    serve_p.add_argument(
        "--port",
        type=int,
        default=int(os.environ.get("LAZZARUS_HTTP_PORT", "8770")),
    )
    serve_p.add_argument("--dry-run", action="store_true")

    # smtp-serve (Own RFC-5321 Inbound SMTP Server)
    smtp_p = sub.add_parser(
        "smtp-serve",
        help="Run the custom Project Lazarus Inbound SMTP server for @<domain> member mailboxes.",
    )
    smtp_p.add_argument(
        "--domain",
        default=os.environ.get("LAZZARUS_MAIL_DOMAIN", "lazzarus.local"),
        help="Domain accepted by this server (e.g. lazzarus.dev).",
    )
    smtp_p.add_argument(
        "--host",
        default=os.environ.get("LAZZARUS_INBOUND_HOST", "0.0.0.0"),
    )
    smtp_p.add_argument(
        "--port",
        type=int,
        default=int(os.environ.get("LAZZARUS_INBOUND_PORT", "2525")),
        help="TCP port to bind (use 25 or redirect 25 -> 2525 for internet MX delivery).",
    )
    smtp_p.add_argument(
        "--maildir",
        default=os.environ.get("LAZZARUS_MAILDIR_PATH", "~/lazzarus-state/mail"),
        help="Directory where incoming .eml messages and JSONL indexes are stored (outside git; /srv/lazzarus/mail on nodes).",
    )
    smtp_p.add_argument(
        "--forward-alerts",
        action="store_true",
        help="Forward urgency alerts via outbound Gmail SMTP when mail arrives.",
    )

    # mailboxes (List configured addresses for all 8 members)
    mb_p = sub.add_parser(
        "mailboxes",
        help="Print all authorized Project Lazarus member email addresses for a domain.",
    )
    mb_p.add_argument(
        "--domain",
        default=os.environ.get("LAZZARUS_MAIL_DOMAIN", "lazzarus.local"),
    )

    # inbox (Inspect stored messages for a Z-code)
    inbox_p = sub.add_parser(
        "inbox",
        help="List received messages stored locally for a Project Lazarus Z-code.",
    )
    inbox_p.add_argument("--code", required=True, help="Member Z-code (e.g. Z77, Z5).")
    inbox_p.add_argument(
        "--maildir",
        default=os.environ.get("LAZZARUS_MAILDIR_PATH", "~/lazzarus-state/mail"),
    )
    inbox_p.add_argument("--limit", type=int, default=20)

    args = parser.parse_args(argv)

    if args.command == "verify-smtp":
        transport = GmailSmtpTransport(SmtpConfig.from_env())
        ok = transport.verify_connection()
        print(json.dumps({"ok": ok, "transport": transport.name}))
        return 0 if ok else 1

    if args.command == "mint-hitl":
        dispatcher = LazarusDispatcher.from_env(dry_run=True)
        admin = CallerContext(
            caller_id="cli-operator",
            permission_level=PermissionLevel.LEVEL_4_ADMIN,
            source_system="cli",
            operator_code="Z77",
        )
        token = dispatcher.mint_hitl_approval(
            admin,
            recipient_email=args.to,
            subject=args.subject,
            ttl_seconds=args.ttl,
        )
        print(token)
        return 0

    if args.command == "send-alert":
        dispatcher = LazarusDispatcher.from_env(dry_run=args.dry_run)
        admin = CallerContext(
            caller_id="cli-operator",
            permission_level=PermissionLevel.LEVEL_4_ADMIN,
            source_system="cli",
            operator_code="Z77",
        )
        result = dispatcher.send_dev_alert(
            admin,
            DevAlertRequest(
                title=args.title,
                body=args.body,
                urgency=Urgency[args.urgency],
                category=AlertCategory(args.category),
            ),
        )
        print(json.dumps(asdict(result), ensure_ascii=False, indent=2))
        return 0

    if args.command == "serve":
        dispatcher = LazarusDispatcher.from_env(dry_run=args.dry_run)
        registry = load_caller_registry()
        server = create_http_server(
            dispatcher,
            registry,
            host=args.host,
            port=args.port,
        )
        print(
            f"[lazzarus-dispatch] HTTP bridge listening on http://{args.host}:{args.port} "
            f"(transport={dispatcher.transport.name}, callers={len(registry)})",
            file=sys.stderr,
        )
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            server.server_close()
        return 0

    if args.command == "mailboxes":
        registry = MailboxRegistry(args.domain)
        for z_code, z_addr, pseudo_addr in registry.list_primary_addresses():
            print(f"{z_code:<4} | {z_addr:<30} | {pseudo_addr}")
        return 0

    if args.command == "inbox":
        store = LocalMailboxStore(args.maildir)
        records = store.list_messages(args.code, limit=args.limit)
        print(json.dumps([asdict(r) for r in records], ensure_ascii=False, indent=2))
        return 0

    if args.command == "smtp-serve":
        registry = MailboxRegistry(args.domain)
        store = LocalMailboxStore(args.maildir)
        dispatcher = LazarusDispatcher.from_env() if args.forward_alerts else None
        config = InboundSmtpConfig(
            host=args.host,
            port=args.port,
            hostname=f"mail.{registry.domain}",
            tls_certfile=os.environ.get("LAZZARUS_TLS_CERT") or None,
            tls_keyfile=os.environ.get("LAZZARUS_TLS_KEY") or None,
            forward_alerts=args.forward_alerts,
        )

        def log_received(rec) -> None:
            print(
                f"[lazzarus-smtp] stored {rec.message_id} -> {rec.z_code} "
                f"({rec.recipient}) from={rec.mail_from} subject={rec.subject!r}",
                file=sys.stderr,
            )

        smtp_server = LazarusSmtpServer(
            registry=registry,
            store=store,
            config=config,
            dispatcher=dispatcher,
            on_stored=log_received,
        )
        print(
            f"[lazzarus-smtp] Inbound SMTP listening on {args.host}:{args.port} "
            f"for domain @{registry.domain} (maildir={store.root_dir}, "
            f"forward_alerts={args.forward_alerts})",
            file=sys.stderr,
        )
        try:
            asyncio.run(smtp_server.serve_forever())
        except KeyboardInterrupt:
            pass
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
