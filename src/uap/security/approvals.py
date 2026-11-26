"""SHA-256 Hash-Locked Approval Gates and Shadow Mode Dry-Run Interceptor."""

from __future__ import annotations

import hashlib
import json
import uuid
from typing import Any, Callable, Dict, List, Optional

from uap.core.storage import LocalDatabase, utc_now_iso
from uap.security.airlock import TAINT_EXTERNAL_UNTRUSTED, TAINT_USER_DIRECT


class ApprovalRequiredError(RuntimeError):
    """Raised when an action is intercepted into Shadow Inbox or awaits human approval."""

    def __init__(self, approval_id: str, reason: str, payload_hash: str) -> None:
        super().__init__(reason)
        self.approval_id = approval_id
        self.payload_hash = payload_hash


class HashMismatchError(SecurityError if hasattr(__builtins__, "SecurityError") else RuntimeError):
    """Raised when payload or environment changed after human approval (CVE-2026-29607 fix)."""


def compute_payload_hash(
    action_type: str,
    target: str,
    payload: Dict[str, Any],
    env_snapshot: Dict[str, str],
) -> str:
    canonical = json.dumps(
        {
            "action_type": action_type,
            "target": target,
            "payload": payload,
            "env_snapshot": env_snapshot,
        },
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


class ApprovalGate:
    """Enforces SHA-256 hash-locked approvals and Shadow Mode write interception."""

    def __init__(self, db: LocalDatabase, shadow_mode: bool = True) -> None:
        self.db = db
        self.shadow_mode = shadow_mode

    def request_action(
        self,
        action_type: str,
        target: str,
        payload: Dict[str, Any],
        env_snapshot: Optional[Dict[str, str]] = None,
        taint_level: str = TAINT_USER_DIRECT,
        is_write_or_privileged: bool = True,
    ) -> Dict[str, Any]:
        env_snap = env_snapshot or {}
        p_hash = compute_payload_hash(action_type, target, payload, env_snap)
        approval_id = f"apr_{uuid.uuid4().hex[:12]}"
        now = utc_now_iso()

        shadow_intercepted = 1 if (self.shadow_mode and is_write_or_privileged) else 0
        needs_gate = shadow_intercepted or (taint_level == TAINT_EXTERNAL_UNTRUSTED and is_write_or_privileged)
        status = "pending" if needs_gate else "approved"

        self.db.execute(
            """
            INSERT INTO approvals
                (id, action_type, target, payload_json, env_snapshot_json, payload_hash, taint_level, status, shadow_intercepted, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                approval_id,
                action_type,
                target,
                json.dumps(payload, sort_keys=True),
                json.dumps(env_snap, sort_keys=True),
                p_hash,
                taint_level,
                status,
                shadow_intercepted,
                now,
                now,
            ),
        )
        return self.get(approval_id)  # type: ignore[return-value]

    def get(self, approval_id: str) -> Optional[Dict[str, Any]]:
        row = self.db.query_one("SELECT * FROM approvals WHERE id = ?", (approval_id,))
        if not row:
            return None
        row["payload"] = json.loads(row.pop("payload_json"))
        row["env_snapshot"] = json.loads(row.pop("env_snapshot_json"))
        row["result"] = json.loads(row["result_json"]) if row.get("result_json") else None
        row["shadow_intercepted"] = bool(row["shadow_intercepted"])
        return row

    def list_all(self, status: Optional[str] = None) -> List[Dict[str, Any]]:
        if status:
            rows = self.db.query_all(
                "SELECT * FROM approvals WHERE status = ? ORDER BY created_at DESC", (status,)
            )
        else:
            rows = self.db.query_all("SELECT * FROM approvals ORDER BY created_at DESC")
        out: List[Dict[str, Any]] = []
        for r in rows:
            r["payload"] = json.loads(r.pop("payload_json"))
            r["env_snapshot"] = json.loads(r.pop("env_snapshot_json"))
            r["result"] = json.loads(r["result_json"]) if r.get("result_json") else None
            r["shadow_intercepted"] = bool(r["shadow_intercepted"])
            out.append(r)
        return out

    def decide(self, approval_id: str, approve: bool) -> Dict[str, Any]:
        record = self.get(approval_id)
        if not record:
            raise KeyError(f"Approval {approval_id} not found")
        new_status = "approved" if approve else "rejected"
        self.db.execute(
            "UPDATE approvals SET status = ?, updated_at = ? WHERE id = ?",
            (new_status, utc_now_iso(), approval_id),
        )
        return self.get(approval_id)  # type: ignore[return-value]

    def execute_verified(
        self,
        approval_id: str,
        action_type: str,
        target: str,
        payload: Dict[str, Any],
        env_snapshot: Dict[str, str],
        executor: Callable[[Dict[str, Any]], Any],
    ) -> Any:
        """
        Execute an action ONLY if:
        1. Status is 'approved'.
        2. SHA-256 hash of (action_type, target, payload, env_snapshot) matches the signed hash byte-for-byte.
        """
        record = self.get(approval_id)
        if not record:
            raise KeyError(f"Approval {approval_id} not found")
        if record["status"] != "approved":
            raise ApprovalRequiredError(
                approval_id=approval_id,
                reason=f"Action {approval_id} is '{record['status']}' and requires explicit approval.",
                payload_hash=record["payload_hash"],
            )
        current_hash = compute_payload_hash(action_type, target, payload, env_snapshot)
        if current_hash != record["payload_hash"]:
            self.db.execute(
                "UPDATE approvals SET status = 'rejected_tampered', updated_at = ? WHERE id = ?",
                (utc_now_iso(), approval_id),
            )
            raise HashMismatchError(
                f"Hash-locked approval mismatch for {approval_id}! Payload or environment was mutated after approval."
            )
        result = executor(payload)
        self.db.execute(
            "UPDATE approvals SET status = 'executed', result_json = ?, updated_at = ? WHERE id = ?",
            (json.dumps(result, default=str), utc_now_iso(), approval_id),
        )
        return result
