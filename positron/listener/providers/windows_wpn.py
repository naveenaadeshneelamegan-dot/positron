"""Windows 11 notification provider using read-only inspection of wpndatabase.db.

Limitations (documented honestly):
- Windows Push Notification User Service (WpnUserService) owns wpndatabase.db.
- Depending on OS ACLs or file locks, direct read access may be denied unless
  running in the user's normal desktop session with read access.
- Toast payload XML schemas vary by app; WhatsApp Desktop notifications are
  extracted best-effort from <text> nodes when present.
"""

from __future__ import annotations

import os
import platform
import shutil
import sqlite3
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

from positron.core.events import NotificationEvent
from positron.listener.providers.base import NotificationProvider, ProviderCapabilities
from positron.security.validation import sanitize_untrusted_text


class WindowsWpnNotificationProvider(NotificationProvider):
    def __init__(self, db_path: Path | None = None) -> None:
        local_appdata = os.environ.get("LOCALAPPDATA", "")
        self._db_path = db_path or (
            Path(local_appdata) / "Microsoft" / "Windows" / "Notifications" / "wpndatabase.db"
        )
        self._last_seen_rowid: int = 0
        self._available: bool = False
        self._status_detail: str = "Not initialized"

    def capabilities(self) -> ProviderCapabilities:
        return ProviderCapabilities(
            name="windows_wpn_db",
            is_real_windows_backend=True,
            supports_third_party_body=self._available,
            detail=self._status_detail,
        )

    def initialize(self) -> None:
        if platform.system() != "Windows":
            self._available = False
            self._status_detail = "Unsupported on non-Windows OS."
            return
        if not self._db_path.exists():
            self._available = False
            self._status_detail = f"Notification database not found at {self._db_path}."
            return
        try:
            with open(self._db_path, "rb") as fh:
                fh.read(16)
            self._available = True
            self._status_detail = f"Initialized read-only access to {self._db_path}."
            # Seed last_seen_rowid so startup doesn't replay historical notifications
            rows = self._query_rows(limit=1, only_new=False)
            if rows:
                self._last_seen_rowid = max(r[0] for r in rows)
        except OSError as exc:
            self._available = False
            self._status_detail = f"Access denied or locked ({exc})."

    def _query_rows(self, limit: int = 20, only_new: bool = True) -> list[tuple[int, str, bytes | str]]:
        if not self._available:
            return []
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_db = Path(tmpdir) / "wpn_copy.db"
            shutil.copy2(self._db_path, tmp_db)
            conn = sqlite3.connect(f"file:{tmp_db}?mode=ro", uri=True)
            try:
                cur = conn.cursor()
                if only_new:
                    cur.execute(
                        "SELECT n.Id, COALESCE(h.PrimaryId, 'unknown'), n.Payload "
                        "FROM Notification n "
                        "LEFT JOIN NotificationHandler h ON n.HandlerId = h.RecordId "
                        "WHERE n.Id > ? ORDER BY n.Id ASC LIMIT ?",
                        (self._last_seen_rowid, limit),
                    )
                else:
                    cur.execute(
                        "SELECT n.Id, COALESCE(h.PrimaryId, 'unknown'), n.Payload "
                        "FROM Notification n "
                        "LEFT JOIN NotificationHandler h ON n.HandlerId = h.RecordId "
                        "ORDER BY n.Id DESC LIMIT ?",
                        (limit,),
                    )
                return cur.fetchall()
            finally:
                conn.close()

    def poll(self) -> list[NotificationEvent]:
        if not self._available:
            return []
        try:
            rows = self._query_rows(limit=20, only_new=True)
        except Exception as exc:
            self._status_detail = f"Poll error: {exc}"
            return []

        events: list[NotificationEvent] = []
        for row_id, primary_id, payload in rows:
            self._last_seen_rowid = max(self._last_seen_rowid, int(row_id))
            event = self._parse_toast(row_id, str(primary_id), payload)
            if event is not None:
                events.append(event)
        return events

    def _parse_toast(
        self, row_id: int, primary_id: str, payload: bytes | str | None
    ) -> NotificationEvent | None:
        if not payload:
            return None
        xml_str = payload.decode("utf-8", errors="replace") if isinstance(payload, bytes) else str(payload)
        texts: list[str] = []
        try:
            root = ET.fromstring(xml_str)
            for node in root.iter("text"):
                if node.text:
                    texts.append(sanitize_untrusted_text(node.text, max_length=512))
        except ET.ParseError:
            return None

        if not texts:
            return None

        is_wa = "whatsapp" in primary_id.lower()
        sender = texts[0] if texts else "Unknown"
        title = texts[0] if len(texts) == 1 else texts[0]
        body = " ".join(texts[1:]) if len(texts) > 1 else ""
        return NotificationEvent(
            source_app=sanitize_untrusted_text(primary_id, max_length=128) or "Windows",
            sender=sender[:128],
            title=title[:256],
            body_preview=body[:1024],
            is_whatsapp=is_wa,
            raw_id=str(row_id),
        )

    def close(self) -> None:
        self._available = False
