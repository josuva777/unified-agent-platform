"""Zero-Token Event Watchers, Tiny Local Urgency Classifier, Morning Pulse Brief & Pocket Gateway Bridge."""

from __future__ import annotations

import json
import re
import uuid
from typing import Any, Dict, List

from uap.core.storage import LocalDatabase, utc_now_iso
from uap.security.approvals import ApprovalGate


URGENT_KEYWORDS = {
    "critical": 0.45,
    "outage": 0.50,
    "down": 0.35,
    "failed": 0.35,
    "failure": 0.35,
    "crash": 0.45,
    "security": 0.45,
    "breach": 0.55,
    "urgent": 0.40,
    "invoice": 0.25,
    "payment": 0.30,
    "error": 0.25,
    "500": 0.35,
    "cve": 0.45,
}


def score_event_urgency_zero_token(event_type: str, payload: Dict[str, Any]) -> tuple[float, str]:
    """
    Zero-Token Local Urgency Classifier (Claude Duet Fix):
    Evaluates incoming events in <1ms locally for $0.00 tokens and only wakes
    a frontier BYOK model when urgency >= 0.60.
    """
    text = f"{event_type} {json.dumps(payload)}".lower()
    tokens = set(re.findall(r"[a-z0-9]+", text))
    score = 0.10
    matched: List[str] = []
    for kw, weight in URGENT_KEYWORDS.items():
        if kw in tokens:
            score += weight
            matched.append(kw)
    score = round(min(1.0, score), 2)
    reason = (
        f"Matched urgent signals: {', '.join(matched)}"
        if matched
        else "Routine background event — handled locally at $0.00 tokens."
    )
    return score, reason


class ProactiveEngine:
    """Handles Zero-Token Event Watchers, Morning Pulse Executive Briefs, and Pocket Gateway 1-tap approvals."""

    def __init__(self, db: LocalDatabase, approvals: ApprovalGate) -> None:
        self.db = db
        self.approvals = approvals

    def ingest_event(
        self,
        source: str,
        event_type: str,
        payload: Dict[str, Any],
        threshold: float = 0.60,
    ) -> Dict[str, Any]:
        score, reason = score_event_urgency_zero_token(event_type, payload)
        escalate = score >= threshold
        eid = f"evt_{uuid.uuid4().hex[:10]}"
        self.db.execute(
            """
            INSERT INTO watcher_events (id, source, event_type, payload_json, urgency_score, escalate_to_llm, reason, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (eid, source, event_type, json.dumps(payload), score, 1 if escalate else 0, reason, utc_now_iso()),
        )
        return {
            "id": eid,
            "source": source,
            "event_type": event_type,
            "urgency_score": score,
            "escalate_to_llm": escalate,
            "tokens_used": 0,
            "reason": reason,
        }

    def generate_morning_pulse(self) -> Dict[str, Any]:
        """Generate a live 5:30 AM style Morning Pulse executive health brief across all local subsystems."""
        pending_aprs = self.db.query_all("SELECT id, action_type, target FROM approvals WHERE status = 'pending'")
        connectors = self.db.query_all("SELECT name, kind, status FROM connectors")
        unhealthy = [c for c in connectors if c["status"] not in {"healthy", "configured"}]
        urgent_events = self.db.query_all(
            "SELECT source, event_type, urgency_score, reason FROM watcher_events WHERE escalate_to_llm = 1 ORDER BY created_at DESC LIMIT 5"
        )
        cards = self.db.query_all("SELECT title, column_name FROM kanban_cards WHERE column_name != 'Done' LIMIT 10")
        spend_row = self.db.query_one("SELECT COALESCE(SUM(usd_cost), 0.0) AS total_usd FROM spend_ledger") or {}

        summary = (
            f"Morning Pulse: {len(urgent_events)} urgent alert(s), "
            f"{len(pending_aprs)} pending Shadow Inbox approval(s), "
            f"{len(unhealthy)} unhealthy connector(s), "
            f"{len(cards)} active Kanban item(s), "
            f"cumulative BYOK spend ${float(spend_row.get('total_usd', 0.0)):.4f}."
        )
        return {
            "generated_at": utc_now_iso(),
            "headline": summary,
            "urgent_events": urgent_events,
            "pending_approvals": pending_aprs,
            "unhealthy_connectors": unhealthy,
            "active_kanban": cards,
        }

    def handle_pocket_command(self, channel: str, sender: str, command_text: str) -> Dict[str, Any]:
        """
        Pocket Gateway Bridge (Telegram / WhatsApp / Discord / Slack):
        Processes 1-tap '/approve <id>' or '/reject <id>' or '/pulse' commands cleanly.
        """
        cmd = command_text.strip()
        parts = cmd.split()
        if not parts:
            return {"channel": channel, "reply": "Send /pulse, /approve <approval_id>, or /reject <approval_id>."}

        action = parts[0].lower()
        if action == "/pulse":
            pulse = self.generate_morning_pulse()
            return {"channel": channel, "sender": sender, "reply": pulse["headline"], "data": pulse}

        if action in {"/approve", "/reject"} and len(parts) >= 2:
            apr_id = parts[1].strip()
            approve = action == "/approve"
            decided = self.approvals.decide(apr_id, approve=approve)
            return {
                "channel": channel,
                "sender": sender,
                "reply": f"Action {apr_id} ({decided['action_type']} -> {decided['target']}) marked '{decided['status']}'.",
                "approval": decided,
            }

        return {
            "channel": channel,
            "sender": sender,
            "reply": f"Received on {channel}. Supported commands: /pulse, /approve <id>, /reject <id>.",
        }
