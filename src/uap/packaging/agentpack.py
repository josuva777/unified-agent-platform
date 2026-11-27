"""One-File Portable Agent Export (.agentpack) & Chaos/Regression Test Runner (`uap test`)."""

from __future__ import annotations

import hashlib
import io
import json
import uuid
import zipfile
from typing import Any, Dict, List

from uap.core.storage import LocalDatabase, utc_now_iso
from uap.workflows.engine import WorkflowEngine


class AgentPackManager:
    """Exports and imports SHA-256 verified single-file .agentpack archives + runs regression suites."""

    def __init__(self, db: LocalDatabase, workflows: WorkflowEngine) -> None:
        self.db = db
        self.workflows = workflows

    def export_agentpack(self, name: str, agent_id: str | None = None, workflow_id: str | None = None) -> Dict[str, Any]:
        agent = self.db.query_one("SELECT * FROM custom_agents WHERE id = ?", (agent_id,)) if agent_id else None
        workflow = self.workflows.get_workflow(workflow_id) if workflow_id else None
        manifest = {
            "format": "uap.agentpack.v1",
            "name": name.strip() or "portable-agent",
            "exported_at": utc_now_iso(),
            "agent": agent,
            "workflow": workflow,
        }
        canonical = json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode("utf-8")
        sha256 = hashlib.sha256(canonical).hexdigest()

        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("manifest.json", json.dumps(manifest, indent=2))
            zf.writestr("SHA256SUM", sha256)
        raw_bytes = buf.getvalue()
        return {
            "filename": f"{name.strip().lower().replace(' ', '-')}.agentpack",
            "sha256": sha256,
            "size_bytes": len(raw_bytes),
            "manifest": manifest,
            "archive_bytes": raw_bytes,
        }

    def import_agentpack(self, archive_bytes: bytes) -> Dict[str, Any]:
        """Verify SHA-256 signature and import the portable agent/workflow cleanly."""
        with zipfile.ZipFile(io.BytesIO(archive_bytes), "r") as zf:
            manifest_raw = zf.read("manifest.json").decode("utf-8")
            expected_sha = zf.read("SHA256SUM").decode("utf-8").strip()

        manifest = json.loads(manifest_raw)
        canonical = json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode("utf-8")
        actual_sha = hashlib.sha256(canonical).hexdigest()
        if actual_sha != expected_sha:
            raise ValueError(f".agentpack integrity check failed! Expected {expected_sha[:12]}, got {actual_sha[:12]}.")

        imported_wf = None
        if manifest.get("workflow"):
            wf = manifest["workflow"]
            imported_wf = self.workflows.create_or_freeze_workflow(
                name=f"{wf['name']} (imported)",
                description=wf.get("description", ""),
                parameters=wf.get("parameters", {}),
                steps=wf.get("steps", []),
                assertions=wf.get("assertions", []),
                frozen=True,
            )

        return {
            "verified_sha256": actual_sha,
            "pack_name": manifest.get("name"),
            "imported_workflow": imported_wf,
        }

    def save_regression_test(
        self,
        name: str,
        workflow_id: str,
        inputs: Dict[str, Any],
        expected_status: str = "succeeded",
    ) -> Dict[str, Any]:
        tid = f"reg_{uuid.uuid4().hex[:10]}"
        self.db.execute(
            """
            INSERT INTO regression_tests (id, name, workflow_id, inputs_json, expected_status, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (tid, name.strip(), workflow_id, json.dumps(inputs), expected_status, utc_now_iso()),
        )
        return {"id": tid, "name": name.strip(), "workflow_id": workflow_id, "expected_status": expected_status}

    def run_all_regression_tests(self) -> Dict[str, Any]:
        rows = self.db.query_all("SELECT * FROM regression_tests ORDER BY created_at ASC")
        results: List[Dict[str, Any]] = []
        passed = 0
        for r in rows:
            run = self.workflows.run_workflow(r["workflow_id"], json.loads(r["inputs_json"]))
            ok = run["status"] == r["expected_status"]
            if ok:
                passed += 1
            results.append(
                {
                    "test_id": r["id"],
                    "name": r["name"],
                    "expected_status": r["expected_status"],
                    "actual_status": run["status"],
                    "passed": ok,
                }
            )
        return {
            "total": len(rows),
            "passed": passed,
            "failed": len(rows) - passed,
            "pass_rate_pct": round((passed / max(1, len(rows))) * 100.0, 1) if rows else 100.0,
            "results": results,
        }
