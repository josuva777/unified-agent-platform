"""Autonomous Linear-Style Kanban Board, Ceremony Killer & Sketch-to-Agent Workflow Compiler."""

from __future__ import annotations

import json
import uuid
from typing import Any, Dict, List, Optional

from uap.core.storage import LocalDatabase, utc_now_iso
from uap.workflows.engine import WorkflowEngine


VALID_COLUMNS = ["Backlog", "Exploring", "Frozen ($0/run)", "Needs Human Approval", "Done"]


class KanbanAndSketchManager:
    """Manages Kanban cards, Ceremony Killer snapshots/standups, and Sketch-to-Agent compilation."""

    def __init__(self, db: LocalDatabase, workflows: WorkflowEngine) -> None:
        self.db = db
        self.workflows = workflows

    def create_card(
        self,
        title: str,
        description: str = "",
        column_name: str = "Backlog",
        priority: str = "medium",
        linked_workflow_id: Optional[str] = None,
        linked_agent_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        col = column_name if column_name in VALID_COLUMNS else "Backlog"
        cid = f"card_{uuid.uuid4().hex[:10]}"
        now = utc_now_iso()
        self.db.execute(
            """
            INSERT INTO kanban_cards
                (id, title, description, column_name, priority, linked_workflow_id, linked_agent_id, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (cid, title.strip(), description.strip(), col, priority, linked_workflow_id, linked_agent_id, now, now),
        )
        return self.db.query_one("SELECT * FROM kanban_cards WHERE id = ?", (cid,))  # type: ignore[return-value]

    def list_cards(self) -> Dict[str, Any]:
        rows = self.db.query_all("SELECT * FROM kanban_cards ORDER BY updated_at DESC")
        return {"columns": VALID_COLUMNS, "cards": rows}

    def move_card(self, card_id: str, column_name: str) -> Dict[str, Any]:
        if column_name not in VALID_COLUMNS:
            raise ValueError(f"Invalid column '{column_name}'. Must be one of {VALID_COLUMNS}")
        row = self.db.query_one("SELECT * FROM kanban_cards WHERE id = ?", (card_id,))
        if not row:
            raise KeyError(f"Card '{card_id}' not found")
        self.db.execute(
            "UPDATE kanban_cards SET column_name = ?, updated_at = ? WHERE id = ?",
            (column_name, utc_now_iso(), card_id),
        )
        return self.db.query_one("SELECT * FROM kanban_cards WHERE id = ?", (card_id,))  # type: ignore[return-value]

    def save_context_snapshot(
        self,
        project_name: str,
        open_files: List[str],
        active_notes: str,
    ) -> Dict[str, Any]:
        """Ceremony Killer: Save exact mental state when context-switching and generate a 3-bullet resume brief."""
        sid = f"snap_{uuid.uuid4().hex[:10]}"
        bullets = [
            f"Project: {project_name} ({len(open_files)} open file(s): {', '.join(open_files[:4]) or 'none'})",
            f"Active focus: {active_notes.strip()[:140] or 'No note recorded'}",
            "Next action: Resume from saved files or trigger your linked Frozen Workflow.",
        ]
        self.db.execute(
            """
            INSERT INTO context_snapshots (id, project_name, open_files_json, active_notes, brief_bullets_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (sid, project_name.strip(), json.dumps(open_files), active_notes.strip(), json.dumps(bullets), utc_now_iso()),
        )
        return {
            "id": sid,
            "project_name": project_name.strip(),
            "open_files": open_files,
            "brief_bullets": bullets,
        }

    def draft_ceremony_standup(self) -> Dict[str, Any]:
        """Passive Tracker Sync: Auto-draft daily standup / PR summary from live Kanban & workflow runs."""
        cards = self.db.query_all("SELECT title, column_name, priority FROM kanban_cards ORDER BY updated_at DESC LIMIT 20")
        done = [c["title"] for c in cards if c["column_name"] == "Done"]
        in_prog = [c["title"] for c in cards if c["column_name"] in {"Exploring", "Frozen ($0/run)"}]
        blocked = [c["title"] for c in cards if c["column_name"] == "Needs Human Approval"]
        markdown = (
            "### Daily Standup & Tracker Sync (Auto-Drafted)\n"
            f"- **Completed ({len(done)}):** {', '.join(done) if done else 'None yet'}\n"
            f"- **In Progress ({len(in_prog)}):** {', '.join(in_prog) if in_prog else 'None'}\n"
            f"- **Needs Human Approval ({len(blocked)}):** {', '.join(blocked) if blocked else 'None'}\n"
        )
        return {"markdown": markdown, "done": done, "in_progress": in_prog, "needs_approval": blocked}

    def compile_sketch_to_workflow(
        self,
        name: str,
        boxes: List[Dict[str, str]],
    ) -> Dict[str, Any]:
        """
        Sketch-to-Agent Canvas Compiler:
        Converts rough whiteboard boxes (e.g. 'Normalize text' -> 'Count words' -> 'Save to Vault')
        directly into an executable $0.00 Frozen Workflow.
        """
        if not boxes:
            raise ValueError("Sketch must contain at least 1 box.")
        steps: List[Dict[str, Any]] = []
        for idx, box in enumerate(boxes):
            label = str(box.get("label", f"step_{idx}")).strip()
            low = label.lower()
            prev_ref = "{{text}}" if idx == 0 else f"{{{{step_{idx-1}.result}}}}"

            if "vault" in low or "save" in low or "obsidian" in low:
                steps.append(
                    {
                        "name": label,
                        "type": "vault_propose",
                        "config": {"title": name, "content": prev_ref, "scope": "PROJECT_SCOPED"},
                    }
                )
            elif "search" in low or "memory" in low:
                steps.append(
                    {"name": label, "type": "vault_search", "config": {"query": prev_ref, "limit": 5}}
                )
            elif "count" in low or "word" in low:
                steps.append(
                    {"name": label, "type": "transform", "config": {"operation": "word_count", "input": prev_ref}}
                )
            elif "lower" in low:
                steps.append(
                    {"name": label, "type": "transform", "config": {"operation": "lower", "input": prev_ref}}
                )
            else:
                steps.append(
                    {"name": label, "type": "transform", "config": {"operation": "upper", "input": prev_ref}}
                )

        wf = self.workflows.create_or_freeze_workflow(
            name=name,
            description=f"Compiled from {len(boxes)}-box visual sketch",
            parameters={"text": "string"},
            steps=steps,
            assertions=[],
            frozen=True,
        )
        return {"compiled_boxes": len(boxes), "workflow": wf}
