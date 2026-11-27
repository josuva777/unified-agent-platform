"""Offline Airplane / Exam-Prep Resilience Mode — Task Partitioning & Durable SQLite Outbox."""

from __future__ import annotations

import json
import uuid
from typing import Any, Dict, List

from uap.core.storage import LocalDatabase, utc_now_iso


class OfflineResilienceManager:
    """
    When offline_mode is active, local deterministic work continues at $0.00 while
    cloud-reasoning prompts are durably queued in SQLite and flushed when connectivity returns.
    """

    def __init__(self, db: LocalDatabase, offline_mode: bool = False) -> None:
        self.db = db
        self.offline_mode = offline_mode

    def set_offline_mode(self, enabled: bool) -> Dict[str, Any]:
        self.offline_mode = bool(enabled)
        return {"offline_mode": self.offline_mode, "queued_count": len(self.list_queued())}

    def queue_cloud_task(
        self,
        task_type: str,
        payload: Dict[str, Any],
        reason: str = "offline_airplane_mode",
    ) -> Dict[str, Any]:
        oid = f"out_{uuid.uuid4().hex[:10]}"
        now = utc_now_iso()
        self.db.execute(
            """
            INSERT INTO offline_outbox (id, task_type, payload_json, status, reason, created_at, updated_at)
            VALUES (?, ?, ?, 'queued', ?, ?, ?)
            """,
            (oid, task_type, json.dumps(payload), reason, now, now),
        )
        return {"id": oid, "task_type": task_type, "status": "queued", "reason": reason}

    def list_queued(self, status: str = "queued") -> List[Dict[str, Any]]:
        rows = self.db.query_all(
            "SELECT * FROM offline_outbox WHERE status = ? ORDER BY created_at ASC", (status,)
        )
        for r in rows:
            r["payload"] = json.loads(r.pop("payload_json"))
        return rows

    def flush_outbox(self) -> Dict[str, Any]:
        """Mark queued tasks ready/dispatched once Wi-Fi/connectivity is restored."""
        if self.offline_mode:
            raise RuntimeError("Cannot flush cloud outbox while Offline Airplane Mode is enabled.")
        queued = self.list_queued("queued")
        now = utc_now_iso()
        for item in queued:
            self.db.execute(
                "UPDATE offline_outbox SET status = 'dispatched', updated_at = ? WHERE id = ?",
                (now, item["id"]),
            )
        return {"flushed_count": len(queued), "flushed_ids": [i["id"] for i in queued]}
