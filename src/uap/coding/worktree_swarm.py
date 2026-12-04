"""Speculative swarm racing in temporary Git worktrees."""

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
    file edits inside each worktree, run the test command with a cooperative
    UAP_MOCK_EXTERNAL_IO hint, pick the verified passing winner, and clean up.
    """
    if not candidates or len(candidates) > 8:
        raise ValueError("Provide between 1 and 8 candidates for swarm racing.")
    if not test_command or len(test_command) > 32 or any(not isinstance(arg, str) or not arg for arg in test_command):
        raise ValueError("Test command must contain between 1 and 32 non-empty string arguments.")
    if not 1 <= timeout_sec <= 120:
        raise ValueError("Test timeout must be between 1 and 120 seconds.")
    for candidate in candidates:
        if not isinstance(candidate, dict):
            raise ValueError("Each swarm candidate must be an object.")
        edits = candidate.get("file_edits", {})
        if not isinstance(edits, dict) or len(edits) > 100:
            raise ValueError("Each candidate must contain at most 100 file edits.")
        if any(
            not isinstance(rel_file, str)
            or not isinstance(content, str)
            or len(content.encode("utf-8")) > 1_000_000
            for rel_file, content in edits.items()
        ):
            raise ValueError("Candidate file edits must be strings no larger than 1 MB each.")

    root = Path(repo_path).expanduser().resolve()
    if not (root / ".git").exists():
        raise ValueError(f"'{root}' is not a Git repository.")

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
                ["git", "worktree", "add", "--no-checkout", str(wt_dir), "HEAD"],
                cwd=str(root),
                capture_output=True,
                text=True,
                check=True,
            )
            try:
                subprocess.run(
                    ["git", "-C", str(wt_dir), "checkout", "--detach", "HEAD"],
                    cwd=str(root),
                    capture_output=True,
                    text=True,
                    check=True,
                )
                for rel_file, content in edits.items():
                    target = (wt_dir / rel_file).resolve()
                    if not target.is_relative_to(wt_dir.resolve()):
                        raise PermissionError(f"Path traversal blocked in candidate '{label}': {rel_file}")
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_text(content, encoding="utf-8")

                # This flag is only a hint; it does not sandbox network or other side effects.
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
                    "external_io_guard": "cooperative_env_flag_only",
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
