"""Local Maildir-inspired persistent storage for inbound Project Lazarus member mail."""

from __future__ import annotations

import json
import os
import re
import secrets
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from email import policy
from email.parser import BytesParser
from pathlib import Path

_SAFE_CODE_RE = re.compile(r"^[A-Z0-9_-]{1,16}$")


@dataclass(frozen=True)
class StoredMailRecord:
    message_id: str
    z_code: str
    recipient: str
    mail_from: str
    subject: str
    received_at: str
    size_bytes: int
    eml_path: str
    preview: str


class LocalMailboxStore:
    """Stores raw .eml messages and JSONL metadata indexes per Z-code safely on disk."""

    def __init__(self, root_dir: str | Path) -> None:
        self.root_dir = Path(root_dir).expanduser().resolve()
        self.root_dir.mkdir(parents=True, exist_ok=True)

    @classmethod
    def from_env(cls) -> LocalMailboxStore:
        raw_path = os.environ.get("LAZZARUS_MAILDIR_PATH", "~/lazzarus-state/mail").strip()
        return cls(raw_path or "~/lazzarus-state/mail")

    def _member_dir(self, z_code: str) -> Path:
        clean = z_code.strip().upper()
        if not _SAFE_CODE_RE.match(clean):
            raise ValueError(f"Unsafe mailbox Z-code: {z_code!r}")
        target = (self.root_dir / clean).resolve()
        if self.root_dir not in target.parents:
            raise ValueError("Resolved mailbox path escapes storage root.")
        target.mkdir(parents=True, exist_ok=True)
        return target

    @staticmethod
    def _extract_subject_and_preview(raw_bytes: bytes) -> tuple[str, str]:
        parsed = BytesParser(policy=policy.default).parsebytes(raw_bytes)
        subject = str(parsed.get("subject", "(Sin asunto)")).strip() or "(Sin asunto)"

        body_text = ""
        if parsed.is_multipart():
            for part in parsed.walk():
                if part.get_content_type() == "text/plain" and not part.get_filename():
                    try:
                        body_text = part.get_content()
                        break
                    except Exception:
                        continue
        else:
            try:
                content = parsed.get_content()
                body_text = content if isinstance(content, str) else ""
            except Exception:
                body_text = ""

        preview = " ".join(body_text.split())[:240]
        return subject, preview

    def store(
        self,
        *,
        z_code: str,
        recipient: str,
        mail_from: str,
        raw_bytes: bytes,
    ) -> StoredMailRecord:
        member_dir = self._member_dir(z_code)
        now = datetime.now(timezone.utc)
        stamp = now.strftime("%Y%m%dT%H%M%SZ")
        msg_id = f"IN-{stamp}-{secrets.token_hex(4).upper()}"
        eml_file = member_dir / f"{msg_id}.eml"
        tmp_file = member_dir / f".{msg_id}.tmp"

        # Atomic write so partially received files never appear in inbox
        tmp_file.write_bytes(raw_bytes)
        tmp_file.replace(eml_file)

        subject, preview = self._extract_subject_and_preview(raw_bytes)
        record = StoredMailRecord(
            message_id=msg_id,
            z_code=z_code.strip().upper(),
            recipient=recipient,
            mail_from=mail_from,
            subject=subject,
            received_at=now.isoformat(),
            size_bytes=len(raw_bytes),
            eml_path=str(eml_file),
            preview=preview,
        )

        index_file = member_dir / "index.jsonl"
        with index_file.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(asdict(record), ensure_ascii=False) + "\n")

        return record

    def list_messages(self, z_code: str, *, limit: int = 25) -> list[StoredMailRecord]:
        member_dir = self._member_dir(z_code)
        index_file = member_dir / "index.jsonl"
        if not index_file.exists():
            return []

        records: list[StoredMailRecord] = []
        for line in index_file.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                data = json.loads(line)
                records.append(StoredMailRecord(**data))
            except Exception:
                continue

        records.reverse()
        return records[:limit]

    def read_raw_eml(self, z_code: str, message_id: str) -> bytes:
        member_dir = self._member_dir(z_code)
        if not re.match(r"^[A-Z0-9_-]{6,64}$", message_id):
            raise ValueError("Invalid message_id format.")
        eml_file = (member_dir / f"{message_id}.eml").resolve()
        if eml_file.parent != member_dir or not eml_file.exists():
            raise FileNotFoundError(f"Message {message_id} not found for {z_code}.")
        return eml_file.read_bytes()
