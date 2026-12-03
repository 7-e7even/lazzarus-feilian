"""Clean, XSS-safe HTML and plaintext email renderers for Project Lazarus."""

from __future__ import annotations

import html
import json
from typing import Any, Mapping

from .models import AlertCategory, CallerContext, Urgency


def _escape(value: str) -> str:
    return html.escape(value, quote=True)


def _format_metadata_lines(metadata: Mapping[str, Any]) -> list[str]:
    lines: list[str] = []
    for key, val in metadata.items():
        if isinstance(val, (dict, list)):
            rendered_val = json.dumps(val, ensure_ascii=False)
        else:
            rendered_val = str(val)
        lines.append(f"{key}: {rendered_val}")
    return lines


def render_internal_alert(
    *,
    message_id: str,
    title: str,
    body: str,
    urgency: Urgency,
    category: AlertCategory,
    caller: CallerContext,
    routed_z_codes: tuple[str, ...],
    metadata: Mapping[str, Any],
) -> tuple[str, str, str]:
    """Return (subject, text_body, html_body) for internal developer alerts."""
    subject = f"[{urgency.label}] [{category.value.upper()}] {title.strip()}"
    targets = ", ".join(routed_z_codes) if routed_z_codes else "Z77"
    meta_lines = _format_metadata_lines(metadata)

    text_parts = [
        "PROJECT LAZARUS // INTERNAL DISPATCH",
        f"ID: {message_id}",
        f"Urgencia: {urgency.label}",
        f"Categoria: {category.value}",
        f"Origen: {caller.caller_id} ({caller.source_system} / {caller.permission_level.name})",
        f"Destinatarios Z: {targets}",
        "-" * 56,
        body.strip(),
    ]
    if meta_lines:
        text_parts.extend(["", "Metadatos:", *meta_lines])
    text_body = "\n".join(text_parts)

    accent = "#EF4444" if urgency == Urgency.P0_CRITICAL else "#38BDF8"
    meta_html = ""
    if meta_lines:
        rows = "".join(
            f"<tr><td style='padding:4px 8px;border-bottom:1px solid #1E2430;color:#8E96A4;font-family:monospace;font-size:12px;'>{_escape(k)}</td>"
            f"<td style='padding:4px 8px;border-bottom:1px solid #1E2430;color:#F2F4F8;font-family:monospace;font-size:12px;'>{_escape(str(v))}</td></tr>"
            for k, v in metadata.items()
        )
        meta_html = (
            "<table style='width:100%;border-collapse:collapse;margin-top:18px;border:1px solid #1E2430;'>"
            f"{rows}</table>"
        )

    body_html = _escape(body.strip()).replace("\n", "<br/>")
    html_body = (
        "<!doctype html><html><body style='margin:0;padding:24px;background:#07080A;color:#F2F4F8;font-family:Inter,Arial,sans-serif;'>"
        "<div style='max-width:640px;margin:0 auto;background:#0B0D10;border:1px solid #1E2430;padding:24px;'>"
        f"<div style='font-family:monospace;font-size:11px;letter-spacing:0.14em;color:{accent};'>PROJECT LAZARUS // { _escape(urgency.label) }</div>"
        f"<h2 style='margin:10px 0 14px;font-size:19px;color:#F2F4F8;'>{_escape(title.strip())}</h2>"
        "<div style='font-family:monospace;font-size:11px;color:#8E96A4;margin-bottom:16px;padding-bottom:12px;border-bottom:1px solid #1E2430;'>"
        f"ID: {_escape(message_id)} &middot; CAT: {_escape(category.value)} &middot; CALLER: {_escape(caller.caller_id)} &middot; NODES: {_escape(targets)}"
        "</div>"
        f"<div style='font-size:14px;line-height:1.65;color:#E2E8F0;'>{body_html}</div>"
        f"{meta_html}"
        "</div></body></html>"
    )

    return subject, text_body, html_body


def render_external_on_behalf(
    *,
    message_id: str,
    subject: str,
    body: str,
    recipient_name: str | None,
    sender_name: str,
    caller: CallerContext,
) -> tuple[str, str, str]:
    """Return (subject, text_body, html_body) for branded B2B outbound messages on behalf of lazZarus."""
    clean_subject = subject.strip()
    greeting = f"Hola {recipient_name.strip()}," if recipient_name else "Hola,"

    text_body = "\n".join(
        [
            greeting,
            "",
            body.strip(),
            "",
            "--",
            f"{sender_name} (lazZarus)",
            "Software con IA, construido sin atajos.",
            f"Referencia: {message_id}",
        ]
    )

    body_html = _escape(body.strip()).replace("\n", "<br/>")
    html_body = (
        "<!doctype html><html><body style='margin:0;padding:24px;background:#07080A;color:#F2F4F8;font-family:Inter,Arial,sans-serif;'>"
        "<div style='max-width:620px;margin:0 auto;background:#0B0D10;border:1px solid #1E2430;padding:28px;'>"
        "<div style='font-family:monospace;font-size:11px;letter-spacing:0.16em;color:#38BDF8;margin-bottom:16px;'>PROJECT LAZARUS // LAZZARUS</div>"
        f"<p style='margin:0 0 14px;font-size:14px;color:#F2F4F8;'>{_escape(greeting)}</p>"
        f"<div style='font-size:14px;line-height:1.7;color:#D8DEE9;'>{body_html}</div>"
        "<div style='margin-top:26px;padding-top:14px;border-top:1px solid #1E2430;font-family:monospace;font-size:11px;color:#8E96A4;'>"
        f"<strong style='color:#F2F4F8;'>{_escape(sender_name)}</strong> &middot; Software con IA, construido sin atajos.<br/>"
        f"REF: {_escape(message_id)} &middot; DISPATCH: {_escape(caller.source_system)}"
        "</div></div></body></html>"
    )

    return clean_subject, text_body, html_body
