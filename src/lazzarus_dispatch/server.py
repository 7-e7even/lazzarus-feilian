"""Optional zero-dependency HTTP JSON bridge for non-Python callers (Next.js website, C++ Scyfa)."""

from __future__ import annotations

import hmac
import json
import os
from dataclasses import asdict
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Mapping

from .directory import DirectoryError
from .dispatcher import LazarusDispatcher
from .models import (
    AlertCategory,
    CallerContext,
    DevAlertRequest,
    ExternalMessageRequest,
    PermissionLevel,
    Urgency,
)
from .permissions import HitlApprovalRequiredError, PermissionDeniedError
from .transports import TransportError

MAX_BODY_BYTES = 65_536


def load_caller_registry(
    env: Mapping[str, str] | None = None,
) -> dict[str, CallerContext]:
    """Load bearer API key -> CallerContext map from LAZZARUS_CALLER_KEYS_JSON."""
    source = env if env is not None else os.environ
    raw = source.get("LAZZARUS_CALLER_KEYS_JSON", "").strip()
    if not raw:
        return {}
    parsed = json.loads(raw)
    if not isinstance(parsed, dict):
        raise ValueError("LAZZARUS_CALLER_KEYS_JSON must be a JSON object.")

    registry: dict[str, CallerContext] = {}
    for api_key, descriptor in parsed.items():
        if not isinstance(api_key, str) or not isinstance(descriptor, dict):
            continue
        level_name = str(descriptor.get("level", "LEVEL_0_DRAFT_ONLY"))
        level = PermissionLevel[level_name]
        registry[api_key] = CallerContext(
            caller_id=str(descriptor.get("caller_id", "unknown-caller")),
            permission_level=level,
            source_system=str(descriptor.get("source_system", "http-bridge")),
            operator_code=descriptor.get("operator_code"),
        )
    return registry


def _authenticate_bearer(
    auth_header: str | None,
    registry: Mapping[str, CallerContext],
) -> CallerContext | None:
    if not auth_header or not auth_header.startswith("Bearer "):
        return None
    candidate = auth_header[len("Bearer ") :].strip()
    if not candidate:
        return None
    for valid_key, caller in registry.items():
        if hmac.compare_digest(candidate, valid_key):
            return caller
    return None


def create_http_server(
    dispatcher: LazarusDispatcher,
    caller_registry: Mapping[str, CallerContext],
    *,
    host: str = "127.0.0.1",
    port: int = 8770,
) -> ThreadingHTTPServer:
    """Create a ThreadingHTTPServer exposing authenticated JSON dispatch endpoints."""

    class DispatchHandler(BaseHTTPRequestHandler):
        server_version = "LazarusDispatch/0.1"

        def log_message(self, format: str, *args: Any) -> None:
            # Keep stdout quiet in library/embedded usage
            return

        def _send_json(self, status: int, payload: dict[str, Any]) -> None:
            encoded = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(encoded)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(encoded)

        def _read_json_body(self) -> dict[str, Any] | None:
            length_raw = self.headers.get("Content-Length", "0")
            try:
                length = int(length_raw)
            except ValueError:
                self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "Invalid Content-Length."})
                return None
            if length <= 0 or length > MAX_BODY_BYTES:
                self._send_json(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"ok": False, "error": "Payload size out of bounds."})
                return None
            raw = self.rfile.read(length)
            try:
                parsed = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "Malformed JSON body."})
                return None
            if not isinstance(parsed, dict):
                self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "JSON body must be an object."})
                return None
            return parsed

        def do_GET(self) -> None:
            if self.path == "/health":
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "ok": True,
                        "service": "lazzarus-dispatch",
                        "transport": dispatcher.transport.name,
                    },
                )
                return
            self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "Not found."})

        def do_POST(self) -> None:
            caller = _authenticate_bearer(
                self.headers.get("Authorization"),
                caller_registry,
            )
            if caller is None:
                self._send_json(
                    HTTPStatus.UNAUTHORIZED,
                    {"ok": False, "error": "Invalid or missing Bearer token."},
                )
                return

            body = self._read_json_body()
            if body is None:
                return

            try:
                if self.path == "/v1/alerts":
                    urgency = Urgency[str(body.get("urgency", "P2_MEDIUM"))]
                    category = AlertCategory(str(body.get("category", "general")))
                    explicit = tuple(body.get("explicit_z_codes", []) or [])
                    result = dispatcher.send_dev_alert(
                        caller,
                        DevAlertRequest(
                            title=str(body["title"]),
                            body=str(body["body"]),
                            urgency=urgency,
                            category=category,
                            explicit_z_codes=explicit,
                            metadata=dict(body.get("metadata", {}) or {}),
                            reply_to=body.get("reply_to"),
                        ),
                    )
                    self._send_json(HTTPStatus.OK, asdict(result))
                    return

                if self.path == "/v1/website-contact":
                    result = dispatcher.handle_website_contact(
                        caller,
                        name=str(body["name"]),
                        reply_channel=str(body["reply_channel"]),
                        topic=str(body["topic"]),
                        message=str(body["message"]),
                        organization=str(body.get("organization", "")),
                    )
                    self._send_json(HTTPStatus.OK, asdict(result))
                    return

                if self.path == "/v1/external":
                    cc_codes = tuple(body.get("cc_z_codes", ["Z77"]) or [])
                    result = dispatcher.send_on_behalf_of_lazzarus(
                        caller,
                        ExternalMessageRequest(
                            to_email=str(body["to_email"]),
                            subject=str(body["subject"]),
                            body=str(body["body"]),
                            recipient_name=body.get("recipient_name"),
                            cc_z_codes=cc_codes,
                            reply_to=body.get("reply_to"),
                            hitl_approval_token=body.get("hitl_approval_token"),
                        ),
                    )
                    self._send_json(HTTPStatus.OK, asdict(result))
                    return

                if self.path == "/v1/hitl/mint":
                    token = dispatcher.mint_hitl_approval(
                        caller,
                        recipient_email=str(body["recipient_email"]),
                        subject=str(body["subject"]),
                        ttl_seconds=int(body.get("ttl_seconds", 900)),
                    )
                    self._send_json(HTTPStatus.OK, {"ok": True, "hitl_approval_token": token})
                    return

                self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "Unknown endpoint."})
            except (HitlApprovalRequiredError, PermissionDeniedError) as exc:
                self._send_json(HTTPStatus.FORBIDDEN, {"ok": False, "error": str(exc)})
            except (KeyError, ValueError, DirectoryError) as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(exc)})
            except TransportError as exc:
                self._send_json(HTTPStatus.BAD_GATEWAY, {"ok": False, "error": str(exc)})

    return ThreadingHTTPServer((host, port), DispatchHandler)
