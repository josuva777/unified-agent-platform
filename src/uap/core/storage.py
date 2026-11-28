"""Embedded SQLite WAL + FTS5 local storage engine (zero external DB servers)."""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class LocalDatabase:
    """Thread-safe embedded SQLite WAL database with FTS5 full-text search."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock:
            cur = self._conn.cursor()
            cur.execute("PRAGMA journal_mode=WAL;")
            cur.execute("PRAGMA synchronous=NORMAL;")
            cur.execute("PRAGMA foreign_keys=ON;")

            cur.executescript(
                """
                CREATE TABLE IF NOT EXISTS spend_ledger (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    task_id TEXT NOT NULL,
                    provider TEXT NOT NULL,
                    model TEXT NOT NULL,
                    prompt_tokens INTEGER NOT NULL DEFAULT 0,
                    completion_tokens INTEGER NOT NULL DEFAULT 0,
                    cached_tokens INTEGER NOT NULL DEFAULT 0,
                    usd_cost REAL NOT NULL DEFAULT 0.0,
                    saved_usd REAL NOT NULL DEFAULT 0.0,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS approvals (
                    id TEXT PRIMARY KEY,
                    action_type TEXT NOT NULL,
                    target TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    env_snapshot_json TEXT NOT NULL,
                    payload_hash TEXT NOT NULL,
                    taint_level TEXT NOT NULL,
                    status TEXT NOT NULL,
                    shadow_intercepted INTEGER NOT NULL DEFAULT 0,
                    result_json TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS memory_docs (
                    doc_id TEXT PRIMARY KEY,
                    rel_path TEXT NOT NULL UNIQUE,
                    source_root TEXT NOT NULL,
                    hemisphere TEXT NOT NULL,
                    scope TEXT NOT NULL,
                    valid_from TEXT NOT NULL,
                    superseded_by TEXT,
                    wikilinks_json TEXT NOT NULL DEFAULT '[]',
                    content TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE VIRTUAL TABLE IF NOT EXISTS memory_fts USING fts5(
                    doc_id UNINDEXED,
                    rel_path,
                    content
                );

                CREATE TABLE IF NOT EXISTS mounted_folders (
                    id TEXT PRIMARY KEY,
                    path TEXT NOT NULL UNIQUE,
                    label TEXT NOT NULL,
                    read_only INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS workflows (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    description TEXT NOT NULL,
                    parameters_json TEXT NOT NULL,
                    steps_json TEXT NOT NULL,
                    assertions_json TEXT NOT NULL,
                    frozen INTEGER NOT NULL DEFAULT 1,
                    version INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS workflow_runs (
                    id TEXT PRIMARY KEY,
                    workflow_id TEXT NOT NULL,
                    inputs_json TEXT NOT NULL,
                    status TEXT NOT NULL,
                    tokens_used INTEGER NOT NULL DEFAULT 0,
                    usd_cost REAL NOT NULL DEFAULT 0.0,
                    self_heal_json TEXT,
                    started_at TEXT NOT NULL,
                    finished_at TEXT,
                    FOREIGN KEY(workflow_id) REFERENCES workflows(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS workflow_step_traces (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_id TEXT NOT NULL,
                    step_index INTEGER NOT NULL,
                    step_name TEXT NOT NULL,
                    input_json TEXT NOT NULL,
                    output_json TEXT NOT NULL,
                    status TEXT NOT NULL,
                    error TEXT,
                    duration_ms REAL NOT NULL DEFAULT 0.0,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(run_id) REFERENCES workflow_runs(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS provider_configs (
                    name TEXT PRIMARY KEY,
                    label TEXT NOT NULL,
                    base_url TEXT NOT NULL,
                    protocol TEXT NOT NULL DEFAULT 'openai',
                    default_model TEXT NOT NULL,
                    api_keys_json TEXT NOT NULL DEFAULT '[]',
                    extra_headers_json TEXT NOT NULL DEFAULT '{}',
                    enabled INTEGER NOT NULL DEFAULT 1,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS custom_agents (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    role TEXT NOT NULL,
                    persona TEXT NOT NULL DEFAULT 'developer',
                    system_prompt TEXT NOT NULL,
                    provider TEXT NOT NULL,
                    model TEXT NOT NULL,
                    allowed_connectors_json TEXT NOT NULL DEFAULT '[]',
                    max_usd_per_task REAL NOT NULL DEFAULT 0.50,
                    shadow_mode INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS agent_teams (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    description TEXT NOT NULL,
                    agent_ids_json TEXT NOT NULL DEFAULT '[]',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS blackboard_entries (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_id TEXT NOT NULL,
                    team_id TEXT NOT NULL,
                    agent_id TEXT NOT NULL,
                    slot_key TEXT NOT NULL,
                    value_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS connectors (
                    id TEXT PRIMARY KEY,
                    kind TEXT NOT NULL,
                    name TEXT NOT NULL,
                    category TEXT NOT NULL DEFAULT 'developer',
                    config_json TEXT NOT NULL DEFAULT '{}',
                    secret_value TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'configured',
                    last_checked_at TEXT,
                    last_result_json TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS mcp_servers (
                    id TEXT PRIMARY KEY,
                    preset_id TEXT,
                    name TEXT NOT NULL,
                    category TEXT NOT NULL,
                    transport TEXT NOT NULL,
                    command_or_url TEXT NOT NULL,
                    schema_hash TEXT NOT NULL,
                    tools_json TEXT NOT NULL DEFAULT '[]',
                    approved INTEGER NOT NULL DEFAULT 1,
                    locked INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                -- Phase 3: Autonomous Kanban, Ceremony Killer, Watchers & Flashcards
                CREATE TABLE IF NOT EXISTS kanban_cards (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    description TEXT NOT NULL DEFAULT '',
                    column_name TEXT NOT NULL DEFAULT 'Backlog',
                    priority TEXT NOT NULL DEFAULT 'medium',
                    linked_workflow_id TEXT,
                    linked_agent_id TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS context_snapshots (
                    id TEXT PRIMARY KEY,
                    project_name TEXT NOT NULL,
                    open_files_json TEXT NOT NULL DEFAULT '[]',
                    active_notes TEXT NOT NULL DEFAULT '',
                    brief_bullets_json TEXT NOT NULL DEFAULT '[]',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS watcher_events (
                    id TEXT PRIMARY KEY,
                    source TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    urgency_score REAL NOT NULL,
                    escalate_to_llm INTEGER NOT NULL DEFAULT 0,
                    reason TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS flashcards (
                    id TEXT PRIMARY KEY,
                    deck TEXT NOT NULL DEFAULT 'default',
                    front TEXT NOT NULL,
                    back TEXT NOT NULL,
                    source_ref TEXT NOT NULL DEFAULT '',
                    interval_days INTEGER NOT NULL DEFAULT 1,
                    ease_factor REAL NOT NULL DEFAULT 2.5,
                    repetitions INTEGER NOT NULL DEFAULT 0,
                    next_review_at TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                -- Phase 4: Offline Outbox, Regression Tests & Browser Ghost-Hands Sessions
                CREATE TABLE IF NOT EXISTS offline_outbox (
                    id TEXT PRIMARY KEY,
                    task_type TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'queued',
                    reason TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS regression_tests (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    workflow_id TEXT NOT NULL,
                    inputs_json TEXT NOT NULL,
                    expected_status TEXT NOT NULL DEFAULT 'succeeded',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS browser_sessions (
                    id TEXT PRIMARY KEY,
                    engine TEXT NOT NULL,
                    url TEXT NOT NULL,
                    mode TEXT NOT NULL,
                    status TEXT NOT NULL,
                    state_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                -- Phase 5: Time-Machine, Digital Twin, Vault Capsules, Exo-Cluster & Remote Compute
                CREATE TABLE IF NOT EXISTS time_machine_ledger (
                    id TEXT PRIMARY KEY,
                    app_name TEXT NOT NULL,
                    action TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    rollback_json TEXT NOT NULL,
                    status TEXT NOT NULL,
                    dispatch_after TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS twin_style_rules (
                    id TEXT PRIMARY KEY,
                    category TEXT NOT NULL,
                    rule_text TEXT NOT NULL,
                    shadow_only INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS vault_capsules (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    excerpts_json TEXT NOT NULL,
                    max_chars_per_reply INTEGER NOT NULL DEFAULT 280,
                    sha256 TEXT NOT NULL,
                    expires_at TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS exo_peers (
                    id TEXT PRIMARY KEY,
                    device_name TEXT NOT NULL,
                    ram_gb REAL NOT NULL,
                    vram_gb REAL NOT NULL DEFAULT 0.0,
                    transport TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'online',
                    last_heartbeat_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS remote_jobs (
                    id TEXT PRIMARY KEY,
                    provider TEXT NOT NULL,
                    job_name TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                -- v1.1: Per-Mode (fast/normal/high/xhigh) User Model Overrides
                CREATE TABLE IF NOT EXISTS mode_routing (
                    mode TEXT PRIMARY KEY,
                    provider TEXT NOT NULL,
                    model TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                """
            )
            self._conn.commit()

    def execute(self, sql: str, params: tuple[Any, ...] = ()) -> sqlite3.Cursor:
        with self._lock:
            cur = self._conn.execute(sql, params)
            self._conn.commit()
            return cur

    def query_all(self, sql: str, params: tuple[Any, ...] = ()) -> List[Dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(sql, params).fetchall()
            return [dict(r) for r in rows]

    def query_one(self, sql: str, params: tuple[Any, ...] = ()) -> Optional[Dict[str, Any]]:
        with self._lock:
            row = self._conn.execute(sql, params).fetchone()
            return dict(row) if row else None

    def upsert_memory_doc(
        self,
        doc_id: str,
        rel_path: str,
        source_root: str,
        hemisphere: str,
        scope: str,
        valid_from: str,
        superseded_by: Optional[str],
        wikilinks: List[str],
        content: str,
    ) -> None:
        now = utc_now_iso()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO memory_docs
                    (doc_id, rel_path, source_root, hemisphere, scope, valid_from, superseded_by, wikilinks_json, content, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(rel_path) DO UPDATE SET
                    source_root=excluded.source_root,
                    hemisphere=excluded.hemisphere,
                    scope=excluded.scope,
                    valid_from=excluded.valid_from,
                    superseded_by=excluded.superseded_by,
                    wikilinks_json=excluded.wikilinks_json,
                    content=excluded.content,
                    updated_at=excluded.updated_at
                """,
                (
                    doc_id,
                    rel_path,
                    source_root,
                    hemisphere,
                    scope,
                    valid_from,
                    superseded_by,
                    json.dumps(wikilinks),
                    content,
                    now,
                ),
            )
            row = self._conn.execute(
                "SELECT doc_id FROM memory_docs WHERE rel_path = ?",
                (rel_path,),
            ).fetchone()
            stored_doc_id = row["doc_id"] if row else doc_id
            self._conn.execute(
                "DELETE FROM memory_fts WHERE doc_id = ? OR rel_path = ?",
                (stored_doc_id, rel_path),
            )
            self._conn.execute(
                "INSERT INTO memory_fts (doc_id, rel_path, content) VALUES (?, ?, ?)",
                (stored_doc_id, rel_path, content),
            )
            self._conn.commit()

    def search_memory_fts(self, query: str, limit: int = 10, include_superseded: bool = False) -> List[Dict[str, Any]]:
        safe_q = query.replace('"', '""').strip()
        if not safe_q:
            return []
        with self._lock:
            sql = """
                SELECT d.doc_id, d.rel_path, d.hemisphere, d.scope, d.valid_from,
                       d.superseded_by, d.wikilinks_json, d.updated_at,
                       snippet(memory_fts, 2, '[', ']', '...', 24) AS snippet
                FROM memory_fts
                JOIN memory_docs d ON d.doc_id = memory_fts.doc_id
                WHERE memory_fts MATCH ?
            """
            params: List[Any] = [safe_q]
            if not include_superseded:
                sql += " AND d.superseded_by IS NULL"
            sql += " ORDER BY bm25(memory_fts) LIMIT ?"
            params.append(limit)
            rows = self._conn.execute(sql, tuple(params)).fetchall()
            return [dict(r) for r in rows]

    def close(self) -> None:
        with self._lock:
            self._conn.close()
