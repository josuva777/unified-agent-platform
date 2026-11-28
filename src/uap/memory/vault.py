"""Dual-Hemisphere Obsidian-Compatible Vault with Git Versioning, 1-Click Rollback, Bi-Temporal Scopes & FTS5 Search."""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from uap.core.storage import LocalDatabase, utc_now_iso


WIKILINK_RE = re.compile(r"\[\[([^\]|]+)(?:\|[^\]]+)?\]\]")
VALID_SCOPES = {"SESSION_ONLY", "PROJECT_SCOPED", "GLOBAL_USER"}


def extract_wikilinks(markdown_text: str) -> List[str]:
    return sorted({m.group(1).strip() for m in WIKILINK_RE.finditer(markdown_text) if m.group(1).strip()})


class MemoryVault:
    """
    Obsidian-compatible .vault/ directory with:
    - Strict Dual-Hemisphere isolation: human/ (read-only for agents) vs agent/inbox/ (agent proposals).
    - Core Markdown files: MEMORY.md, USER.md, SOUL.md.
    - Automatic local Git commits and 1-click rollback.
    - Bi-temporal metadata (valid_from, superseded_by, scope).
    - Zero-migration external folder mounting (read-only index in place).
    """

    def __init__(self, vault_dir: Path, db: LocalDatabase) -> None:
        self.vault_dir = vault_dir.resolve()
        self.db = db
        self.human_dir = self.vault_dir / "human"
        self.agent_inbox_dir = self.vault_dir / "agent" / "inbox"
        self._init_vault()

    def _run_git(self, *args: str) -> str:
        proc = subprocess.run(
            ["git", *args],
            cwd=str(self.vault_dir),
            capture_output=True,
            text=True,
            check=True,
        )
        return proc.stdout.strip()

    def _init_vault(self) -> None:
        self.human_dir.mkdir(parents=True, exist_ok=True)
        self.agent_inbox_dir.mkdir(parents=True, exist_ok=True)

        defaults = {
            "SOUL.md": "# SOUL.md\n\nI am a local-first, privacy-respecting BYOK agent. I never pollute `human/` notes and always respect user approval gates.\n",
            "USER.md": "# USER.md\n\n- Workspace initialized via Unified Agent Platform.\n",
            "MEMORY.md": "# MEMORY.md\n\nLong-term durable memory index. Links: [[SOUL]] [[USER]].\n",
        }
        created_any = False
        for filename, content in defaults.items():
            target = self.vault_dir / filename
            if not target.exists():
                target.write_text(content, encoding="utf-8")
                created_any = True

        if not (self.vault_dir / ".git").exists():
            self._run_git("init", "-b", "main")
            self._run_git("config", "user.name", "UAP Memory Vault")
            self._run_git("config", "user.email", "vault@unified-agent-platform.local")
            created_any = True

        if created_any:
            self._commit_all("vault: initialize dual-hemisphere Obsidian-compatible memory")

        self.reindex_all()

    def _commit_all(self, message: str) -> str:
        self._run_git("add", "-A")
        status = self._run_git("status", "--porcelain")
        if status:
            self._run_git("commit", "-m", message)
        return self._run_git("rev-parse", "HEAD")

    def _doc_id_for(self, source_root: str, rel_path: str) -> str:
        return hashlib.sha256(f"{source_root}::{rel_path}".encode("utf-8")).hexdigest()[:16]

    def write_human_note(self, filename: str, content: str, scope: str = "GLOBAL_USER") -> Dict[str, Any]:
        """Write directly to human/ hemisphere (explicit user action only)."""
        safe_name = Path(filename).name
        if not safe_name.endswith(".md"):
            safe_name += ".md"
        target = (self.human_dir / safe_name).resolve()
        if not str(target).startswith(str(self.human_dir)):
            raise PermissionError("Path traversal blocked.")
        target.write_text(content, encoding="utf-8")
        commit_sha = self._commit_all(f"human: update human/{safe_name}")
        rel = f"human/{safe_name}"
        doc_id = self._doc_id_for(str(self.vault_dir), rel)
        links = extract_wikilinks(content)
        self.db.upsert_memory_doc(
            doc_id=doc_id,
            rel_path=rel,
            source_root=str(self.vault_dir),
            hemisphere="human",
            scope=scope if scope in VALID_SCOPES else "GLOBAL_USER",
            valid_from=utc_now_iso(),
            superseded_by=None,
            wikilinks=links,
            content=content,
        )
        return {"doc_id": doc_id, "rel_path": rel, "commit_sha": commit_sha, "wikilinks": links}

    def propose_agent_memory(
        self,
        title: str,
        content: str,
        scope: str = "PROJECT_SCOPED",
        target_hemisphere: str = "agent",
    ) -> Dict[str, Any]:
        """
        Agent memory write gate:
        - Strictly blocks direct writes to human/ (raises PermissionError).
        - Writes Obsidian callout (> [!ai-suggestion]) with bi-temporal frontmatter into agent/inbox/.
        - SESSION_ONLY entries are NOT written into durable Git memory.
        """
        if target_hemisphere.lower() == "human":
            raise PermissionError(
                "Dual-Hemisphere Violation: Agents cannot overwrite human/ notes directly. Write to agent/inbox/ instead."
            )
        if scope not in VALID_SCOPES:
            raise ValueError(f"Invalid scope '{scope}'. Must be one of {sorted(VALID_SCOPES)}")

        now = utc_now_iso()
        if scope == "SESSION_ONLY":
            return {
                "doc_id": f"ephemeral_{uuid.uuid4().hex[:8]}",
                "rel_path": None,
                "scope": "SESSION_ONLY",
                "persisted": False,
                "valid_from": now,
            }

        slug = re.sub(r"[^a-zA-Z0-9_-]+", "-", title.strip().lower()).strip("-") or "note"
        safe_name = f"{slug}.md"
        target = (self.agent_inbox_dir / safe_name).resolve()
        if not str(target).startswith(str(self.agent_inbox_dir)):
            raise PermissionError("Path traversal blocked.")

        body_lines = "\n".join(f"> {line}" for line in content.strip().splitlines())
        md = (
            f"---\n"
            f"title: {title}\n"
            f"scope: {scope}\n"
            f"valid_from: {now}\n"
            f"superseded_by: null\n"
            f"---\n\n"
            f"# {title}\n\n"
            f"> [!ai-suggestion]\n"
            f"{body_lines}\n"
        )
        target.write_text(md, encoding="utf-8")
        commit_sha = self._commit_all(f"agent: propose agent/inbox/{safe_name}")
        rel = f"agent/inbox/{safe_name}"
        doc_id = self._doc_id_for(str(self.vault_dir), rel)
        links = extract_wikilinks(md)
        self.db.upsert_memory_doc(
            doc_id=doc_id,
            rel_path=rel,
            source_root=str(self.vault_dir),
            hemisphere="agent",
            scope=scope,
            valid_from=now,
            superseded_by=None,
            wikilinks=links,
            content=md,
        )
        return {
            "doc_id": doc_id,
            "rel_path": rel,
            "scope": scope,
            "persisted": True,
            "commit_sha": commit_sha,
            "wikilinks": links,
        }

    def supersede_note(self, old_doc_id: str, new_doc_id: str) -> Dict[str, Any]:
        """Bi-temporal deprecation: mark old fact superseded_by new_doc_id so stale rules stop surfacing."""
        row = self.db.query_one("SELECT * FROM memory_docs WHERE doc_id = ?", (old_doc_id,))
        if not row:
            raise KeyError(f"Memory doc {old_doc_id} not found")
        self.db.execute(
            "UPDATE memory_docs SET superseded_by = ?, updated_at = ? WHERE doc_id = ?",
            (new_doc_id, utc_now_iso(), old_doc_id),
        )
        return {"old_doc_id": old_doc_id, "superseded_by": new_doc_id, "status": "deprecated"}

    def mount_external_folder(self, folder_path: str, label: str) -> Dict[str, Any]:
        """Zero-Migration Universal Mount: index any existing local folder/Obsidian vault in place (read-only)."""
        p = Path(folder_path).expanduser().resolve()
        if not p.exists() or not p.is_dir():
            raise FileNotFoundError(f"Mount folder does not exist: {p}")
        mount_id = f"mnt_{uuid.uuid4().hex[:10]}"
        self.db.execute(
            """
            INSERT INTO mounted_folders (id, path, label, read_only, created_at)
            VALUES (?, ?, ?, 1, ?)
            ON CONFLICT(path) DO UPDATE SET label=excluded.label
            """,
            (mount_id, str(p), label, utc_now_iso()),
        )
        indexed = self._index_directory(p, hemisphere="mounted", scope="PROJECT_SCOPED", prefix=f"mount/{label}")
        return {"id": mount_id, "path": str(p), "label": label, "indexed_files": indexed}

    def _index_directory(self, root: Path, hemisphere: str, scope: str, prefix: str = "") -> int:
        count = 0
        for md_file in root.rglob("*.md"):
            if ".git" in md_file.parts:
                continue
            rel = md_file.relative_to(root).as_posix()
            full_rel = f"{prefix}/{rel}" if prefix else rel
            try:
                content = md_file.read_text(encoding="utf-8", errors="ignore")
            except Exception:
                continue
            hemi = hemisphere
            if not prefix:
                if rel.startswith("human/"):
                    hemi = "human"
                elif rel.startswith("agent/"):
                    hemi = "agent"
                else:
                    hemi = "core"
            doc_id = self._doc_id_for(str(root), full_rel)
            existing = self.db.query_one("SELECT valid_from, superseded_by, scope FROM memory_docs WHERE doc_id = ?", (doc_id,))
            self.db.upsert_memory_doc(
                doc_id=doc_id,
                rel_path=full_rel,
                source_root=str(root),
                hemisphere=hemi,
                scope=existing["scope"] if existing else scope,
                valid_from=existing["valid_from"] if existing else utc_now_iso(),
                superseded_by=existing["superseded_by"] if existing else None,
                wikilinks=extract_wikilinks(content),
                content=content,
            )
            count += 1
        return count

    def reindex_all(self) -> int:
        total = self._index_directory(self.vault_dir, hemisphere="core", scope="GLOBAL_USER")
        for mnt in self.db.query_all("SELECT * FROM mounted_folders"):
            p = Path(mnt["path"])
            if p.exists() and p.is_dir():
                total += self._index_directory(p, hemisphere="mounted", scope="PROJECT_SCOPED", prefix=f"mount/{mnt['label']}")
        return total

    def search(self, query: str, limit: int = 10, include_superseded: bool = False) -> List[Dict[str, Any]]:
        return self.db.search_memory_fts(query, limit=limit, include_superseded=include_superseded)

    def get_graph(self) -> Dict[str, Any]:
        """Return nodes and [[wikilink]] edges for the Studio Knowledge Graph View."""
        docs = self.db.query_all(
            "SELECT doc_id, rel_path, hemisphere, scope, superseded_by, wikilinks_json FROM memory_docs"
        )
        nodes = []
        stem_to_id: Dict[str, str] = {}
        for d in docs:
            stem = Path(d["rel_path"]).stem
            stem_to_id[stem.lower()] = d["doc_id"]
            nodes.append(
                {
                    "id": d["doc_id"],
                    "label": d["rel_path"],
                    "hemisphere": d["hemisphere"],
                    "scope": d["scope"],
                    "deprecated": d["superseded_by"] is not None,
                }
            )
        edges = []
        for d in docs:
            for link in json.loads(d["wikilinks_json"]):
                target_id = stem_to_id.get(link.lower())
                if target_id:
                    edges.append({"source": d["doc_id"], "target": target_id, "label": link})
        return {"nodes": nodes, "edges": edges}

    def list_history(self, limit: int = 20) -> List[Dict[str, str]]:
        raw = self._run_git("log", f"-n{limit}", "--pretty=format:%H|%ai|%s")
        history: List[Dict[str, str]] = []
        for line in raw.splitlines():
            if "|" in line:
                sha, date, msg = line.split("|", 2)
                history.append({"sha": sha, "date": date, "message": msg})
        return history

    def rollback(self, commit_sha: str) -> Dict[str, Any]:
        """1-Click Git Rollback: restores vault files to a prior commit and records a new revert snapshot."""
        self._run_git("rm", "-rf", "--ignore-unmatch", ".")
        self._run_git("checkout", commit_sha, "--", ".")
        self._run_git("clean", "-fd")
        self.human_dir.mkdir(parents=True, exist_ok=True)
        self.agent_inbox_dir.mkdir(parents=True, exist_ok=True)
        new_sha = self._commit_all(f"vault: rollback to {commit_sha[:8]}")
        self.db.execute("DELETE FROM memory_docs WHERE source_root = ?", (str(self.vault_dir),))
        self.db.execute("DELETE FROM memory_fts")
        count = self.reindex_all()
        return {"rolled_back_to": commit_sha, "new_head": new_sha, "reindexed_docs": count}
