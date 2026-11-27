"""Speculative Swarm Racing (Best-of-N in Isolated Git Worktrees with Mocked I/O Guard)."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List


def run_speculative_swarm_race(
    repo_path: str,
    candidates: List[Dict[str, Any]],
    test_command: List[str],
    timeout_sec: int = 20,
) -> Dict[str, Any]:
    """
    Spin up isolated Git worktrees (one per candidate patch/model), apply candidate
    file edits inside each worktree, run the real test command with UAP_MOCK_EXTERNAL_IO=1
    (preventing duplicate emails/Stripe charges/POSTs), pick the verified passing winner,
    and remove all temporary worktrees cleanly.
    """
    root = Path(repo_path).expanduser().resolve()
    if not (root / ".git").exists():
        raise ValueError(f"'{root}' is not a Git repository.")
    if not candidates:
        raise ValueError("Provide at least 1 candidate for swarm racing.")

    results: List[Dict[str, Any]] = []
    winner: Dict[str, Any] | None = None
    base_tmp = Path(tempfile.mkdtemp(prefix="uap_swarm_"))

    try:
        for idx, cand in enumerate(candidates):
            label = str(cand.get("label", f"candidate_{idx+1}"))
            edits: Dict[str, str] = cand.get("file_edits", {})
            wt_dir = base_tmp / f"wt_{idx}"

            t0 = time.perf_counter()
            subprocess.run(
                ["git", "worktree", "add", "--detach", str(wt_dir), "HEAD"],
                cwd=str(root),
                capture_output=True,
                text=True,
                check=True,
            )
            try:
                for rel_file, content in edits.items():
                    target = (wt_dir / rel_file).resolve()
                    if not str(target).startswith(str(wt_dir.resolve())):
                        raise PermissionError(f"Path traversal blocked in candidate '{label}': {rel_file}")
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_text(content, encoding="utf-8")

                # Mocked I/O Multiplexer env guard: prevents non-idempotent external POST/email/billing side effects
                env = dict(os.environ)
                env["UAP_MOCK_EXTERNAL_IO"] = "1"
                env["UAP_SWARM_CANDIDATE"] = label

                proc = subprocess.run(
                    test_command,
                    cwd=str(wt_dir),
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=timeout_sec,
                )
                dur_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                passed = proc.returncode == 0
                entry = {
                    "label": label,
                    "passed": passed,
                    "exit_code": proc.returncode,
                    "duration_ms": dur_ms,
                    "stdout_tail": proc.stdout[-400:],
                    "stderr_tail": proc.stderr[-300:],
                    "mocked_external_io": True,
                }
                results.append(entry)
                if passed and winner is None:
                    winner = entry
            finally:
                subprocess.run(
                    ["git", "worktree", "remove", "--force", str(wt_dir)],
                    cwd=str(root),
                    capture_output=True,
                    text=True,
                )
    finally:
        shutil.rmtree(base_tmp, ignore_errors=True)
        subprocess.run(["git", "worktree", "prune"], cwd=str(root), capture_output=True, text=True)

    return {
        "repo_path": str(root),
        "candidates_tested": len(results),
        "winner": winner,
        "results": results,
    }
