"""Optional Remote Compute Manager — Kaggle GPU/REA Batch, GitHub Codespaces & Cloud GPU Bursting (Never Hardcoded Core)."""

from __future__ import annotations

import json
import uuid
from typing import Any, Dict, List

from uap.core.storage import LocalDatabase, utc_now_iso


class RemoteComputeManager:
    """
    Optional, user-controlled remote compute dispatcher:
    - Kaggle GPU/CPU batch jobs (30 hrs/week quota tracking + explicit stop_after_job=True)
    - GitHub Codespaces (120/180 core-hours/month tracking)
    - Cloud GPU Bursting (RunPod/Modal with mandatory auto_shutdown_minutes cap)
    """

    def __init__(self, db: LocalDatabase) -> None:
        self.db = db

    def prepare_kaggle_job(
        self,
        username: str,
        slug: str,
        script_filename: str = "run_job.py",
        enable_gpu: bool = False,
        weekly_gpu_hours_used: float = 0.0,
    ) -> Dict[str, Any]:
        if enable_gpu and weekly_gpu_hours_used >= 29.0:
            raise RuntimeError("Kaggle GPU Quota Guard: Weekly 30-hour GPU cap nearly exhausted. Use CPU mode or wait for reset.")

        jid = f"rjob_{uuid.uuid4().hex[:10]}"
        kernel_metadata = {
            "id": f"{username.strip()}/{slug.strip()}",
            "title": slug.strip(),
            "code_file": script_filename,
            "language": "python",
            "kernel_type": "script",
            "is_private": True,
            "enable_gpu": bool(enable_gpu),
            "enable_internet": True,
        }
        payload = {
            "provider": "kaggle",
            "kernel_metadata": kernel_metadata,
            "stop_after_job": True,
            "cli_push_command": "kaggle kernels push -p ./kaggle_job",
        }
        self.db.execute(
            """
            INSERT INTO remote_jobs (id, provider, job_name, payload_json, status, created_at)
            VALUES (?, 'kaggle', ?, ?, 'prepared', ?)
            """,
            (jid, slug.strip(), json.dumps(payload), utc_now_iso()),
        )
        return {"id": jid, "status": "prepared", **payload}

    def plan_cloud_gpu_burst(
        self,
        provider: str,
        gpu_type: str,
        max_minutes: int = 15,
        hourly_rate_usd: float = 0.50,
    ) -> Dict[str, Any]:
        if max_minutes <= 0 or max_minutes > 120:
            raise ValueError("Cloud GPU Burst Guard: auto_shutdown max_minutes must be between 1 and 120.")
        est_cost = round((max_minutes / 60.0) * hourly_rate_usd, 4)
        jid = f"rjob_{uuid.uuid4().hex[:10]}"
        payload = {
            "provider": provider.strip().lower(),
            "gpu_type": gpu_type.strip(),
            "auto_shutdown_minutes": max_minutes,
            "estimated_max_usd": est_cost,
            "local_files_stay_private": True,
        }
        self.db.execute(
            """
            INSERT INTO remote_jobs (id, provider, job_name, payload_json, status, created_at)
            VALUES (?, ?, ?, ?, 'planned', ?)
            """,
            (jid, provider.strip().lower(), f"burst-{gpu_type}", json.dumps(payload), utc_now_iso()),
        )
        return {"id": jid, "status": "planned", **payload}

    def list_jobs(self) -> List[Dict[str, Any]]:
        rows = self.db.query_all("SELECT * FROM remote_jobs ORDER BY created_at DESC")
        for r in rows:
            r["payload"] = json.loads(r.pop("payload_json"))
        return rows
