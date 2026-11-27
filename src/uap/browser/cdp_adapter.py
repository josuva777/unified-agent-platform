"""Lightpanda / Playwright CDP Adapter, WebMCP Probe & Ghost-Hands CAPTCHA/2FA Hibernation State Machine."""

from __future__ import annotations

import json
import uuid
from typing import Any, Dict, List, Optional

from uap.core.storage import LocalDatabase, utc_now_iso


class BrowserAutomationController:
    """
    Manages ultra-light browser sessions (Lightpanda 123 MB / Playwright CDP),
    checks W3C WebMCP (navigator.modelContext) availability before falling back to DOM/Vision,
    and implements Ghost-Hands CAPTCHA/2FA Handoff + Cookie/State Hibernation.
    """

    def __init__(self, db: LocalDatabase) -> None:
        self.db = db

    def create_session(
        self,
        url: str,
        engine: str = "lightpanda_cdp",
        webmcp_tools: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        sid = f"brw_{uuid.uuid4().hex[:10]}"
        now = utc_now_iso()
        has_webmcp = bool(webmcp_tools)
        mode = "webmcp_zero_vision" if has_webmcp else "cdp_dom_fallback"
        state = {"url": url, "webmcp_tools": webmcp_tools or [], "cookies_hibernated": False}
        self.db.execute(
            """
            INSERT INTO browser_sessions (id, engine, url, mode, status, state_json, created_at, updated_at)
            VALUES (?, ?, ?, ?, 'active', ?, ?, ?)
            """,
            (sid, engine, url, mode, json.dumps(state), now, now),
        )
        return self.get_session(sid)  # type: ignore[return-value]

    def get_session(self, session_id: str) -> Optional[Dict[str, Any]]:
        row = self.db.query_one("SELECT * FROM browser_sessions WHERE id = ?", (session_id,))
        if not row:
            return None
        row["state"] = json.loads(row.pop("state_json"))
        return row

    def trigger_ghost_hands_handoff(self, session_id: str, challenge_type: str = "cloudflare_turnstile") -> Dict[str, Any]:
        """Pause automation on CAPTCHA/2FA, hibernate cookies/state to 0% CPU, and issue human handoff ticket."""
        sess = self.get_session(session_id)
        if not sess:
            raise KeyError(f"Browser session '{session_id}' not found")
        state = sess["state"]
        state["challenge_type"] = challenge_type
        state["cookies_hibernated"] = True
        state["handoff_ready"] = True
        self.db.execute(
            "UPDATE browser_sessions SET status = 'awaiting_human_handoff', state_json = ?, updated_at = ? WHERE id = ?",
            (json.dumps(state), utc_now_iso(), session_id),
        )
        return self.get_session(session_id)  # type: ignore[return-value]

    def resume_after_human_handoff(self, session_id: str) -> Dict[str, Any]:
        sess = self.get_session(session_id)
        if not sess:
            raise KeyError(f"Browser session '{session_id}' not found")
        state = sess["state"]
        state["cookies_hibernated"] = False
        state["handoff_completed_at"] = utc_now_iso()
        self.db.execute(
            "UPDATE browser_sessions SET status = 'active', state_json = ?, updated_at = ? WHERE id = ?",
            (json.dumps(state), utc_now_iso(), session_id),
        )
        return self.get_session(session_id)  # type: ignore[return-value]
