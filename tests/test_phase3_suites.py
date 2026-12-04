"""End-to-end automated verification suite for Unified Agent Platform Phase 3."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from fastapi.testclient import TestClient

from uap.api.server import create_app
from uap.core.config import Settings


def _make_phase3_client(tmp_path: Path, api_token: str = "") -> TestClient:
    settings = Settings(
        data_dir=tmp_path / "data",
        vault_dir=tmp_path / "vault",
        shadow_mode=True,
        pii_airlock_enabled=True,
        api_token=api_token,
        default_provider="openrouter",
        default_model="openrouter/free",
        providers={},
    )
    app = create_app(settings=settings)
    headers = {"Authorization": f"Bearer {api_token}"} if api_token else {}
    return TestClient(app, headers=headers)


def test_ast_codebase_graph_shift_left_and_anti_bloat_guard(tmp_path: Path) -> None:
    client = _make_phase3_client(tmp_path)

    # Create a mini local repository with an existing auth helper
    repo = tmp_path / "sample_repo"
    (repo / "utils").mkdir(parents=True)
    (repo / "utils" / "auth.py").write_text(
        "def verify_token(token: str) -> bool:\n    return token.startswith('ok_')\n",
        encoding="utf-8",
    )

    # 1. Zero-token AST index
    idx = client.post("/api/coding/ast-index", json={"repo_path": str(repo)}).json()
    assert idx["tokens_used"] == 0
    assert idx["symbol_count"] == 1
    assert idx["symbols"][0]["name"] == "verify_token"

    # 2. Shift-left pre-prompt symbol injection
    inj = client.post(
        "/api/coding/shift-left",
        json={"repo_path": str(repo), "task": "verify auth token in middleware"},
    ).json()
    assert inj["matched_count"] == 1
    assert "verify_token" in inj["prompt_injection"]

    # 3. Anti-Bloat Diff Gate rejects duplicate helper re-implementation
    bad_diff = client.post(
        "/api/coding/anti-bloat-check",
        json={"repo_path": str(repo), "proposed_code": "def verify_token(t):\n    return True\n"},
    ).json()
    assert bad_diff["approved"] is False
    assert bad_diff["duplicate_count"] == 1

    good_diff = client.post(
        "/api/coding/anti-bloat-check",
        json={"repo_path": str(repo), "proposed_code": "def brand_new_feature(x):\n    return x + 1\n"},
    ).json()
    assert good_diff["approved"] is True


def test_speculative_swarm_racing_in_isolated_git_worktrees(tmp_path: Path) -> None:
    client = _make_phase3_client(tmp_path, api_token="swarm-test-token-" + "x" * 24)

    # Create a real temporary Git repo with a failing bug in math_ops.py
    repo = tmp_path / "race_repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-b", "main"], cwd=str(repo), check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Tester"], cwd=str(repo), check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "t@uap.local"], cwd=str(repo), check=True, capture_output=True)
    (repo / "math_ops.py").write_text("def add(a, b):\n    return a - b\n", encoding="utf-8")
    (repo / "check_add.py").write_text(
        "import os\nfrom math_ops import add\nassert os.environ.get('UAP_MOCK_EXTERNAL_IO') == '1'\nassert add(2, 3) == 5\n",
        encoding="utf-8",
    )
    subprocess.run(["git", "add", "-A"], cwd=str(repo), check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=str(repo), check=True, capture_output=True)

    traversal = client.post(
        "/api/coding/swarm-race",
        json={
            "repo_path": str(repo),
            "test_command": [sys.executable, "check_add.py"],
            "candidates": [{"label": "PathTraversal", "file_edits": {"../wt_0escape/escaped.py": "unsafe"}}],
        },
    )
    assert traversal.status_code == 400
    assert "Path traversal blocked" in traversal.json()["detail"]

    # Race 2 candidates: Candidate A fails, Candidate B fixes the bug and passes
    race = client.post(
        "/api/coding/swarm-race",
        json={
            "repo_path": str(repo),
            "test_command": [sys.executable, "check_add.py"],
            "candidates": [
                {"label": "Model_A_Wrong", "file_edits": {"math_ops.py": "def add(a, b):\n    return a * b\n"}},
                {"label": "Model_B_Fixed", "file_edits": {"math_ops.py": "def add(a, b):\n    return a + b\n"}},
            ],
        },
    ).json()
    assert race["candidates_tested"] == 2
    assert race["winner"]["label"] == "Model_B_Fixed"
    assert race["winner"]["passed"] is True
    assert race["winner"]["external_io_guard"] == "cooperative_env_flag_only"


def test_kanban_ceremony_killer_and_sketch_to_agent_compiler(tmp_path: Path) -> None:
    client = _make_phase3_client(tmp_path)

    card = client.post("/api/kanban/cards", json={"title": "Ship Phase 3", "priority": "high"}).json()
    moved = client.post(f"/api/kanban/cards/{card['id']}/move", json={"column_name": "Done"}).json()
    assert moved["column_name"] == "Done"

    snap = client.post(
        "/api/kanban/snapshot",
        json={"project_name": "UAP", "open_files": ["server.py", "ast_guard.py"], "active_notes": "Finishing Phase 3"},
    ).json()
    assert len(snap["brief_bullets"]) == 3

    standup = client.get("/api/kanban/standup").json()
    assert "Ship Phase 3" in standup["markdown"]

    # Sketch-to-Agent: compile 2 rough boxes into an executable $0.00 Frozen Workflow
    compiled = client.post(
        "/api/sketch/compile",
        json={
            "name": "Sketch Pipeline",
            "boxes": [{"label": "Uppercase Text"}, {"label": "Count Words"}],
        },
    ).json()
    wf_id = compiled["workflow"]["id"]
    run = client.post(f"/api/workflows/{wf_id}/run", json={"inputs": {"text": "sketch to live workflow"}}).json()
    assert run["status"] == "succeeded"
    assert run["tokens_used"] == 0
    assert run["traces"][1]["output"]["count"] == 4


def test_proactive_watchers_morning_pulse_and_pocket_gateway(tmp_path: Path) -> None:
    client = _make_phase3_client(tmp_path)

    # Routine event stays at $0.00 without waking LLM
    ev_low = client.post(
        "/api/watchers/ingest",
        json={"source": "email", "event_type": "newsletter", "payload": {"subject": "Weekly digest"}},
    ).json()
    assert ev_low["escalate_to_llm"] is False
    assert ev_low["tokens_used"] == 0

    # Critical outage wakes BYOK frontier model
    ev_high = client.post(
        "/api/watchers/ingest",
        json={"source": "monitor", "event_type": "alert", "payload": {"msg": "Critical production outage 500 error"}},
    ).json()
    assert ev_high["escalate_to_llm"] is True
    assert ev_high["urgency_score"] >= 0.60

    # Morning Pulse executive brief
    pulse = client.get("/api/proactive/morning-pulse").json()
    assert "Morning Pulse:" in pulse["headline"]
    assert len(pulse["urgent_events"]) >= 1

    # Pocket Gateway 1-tap /approve wired straight into Shadow Inbox
    apr = client.post(
        "/api/approvals/request",
        json={"action_type": "deploy", "target": "prod", "payload": {"tag": "v0.3.0"}, "source": "user"},
    ).json()
    pocket = client.post(
        "/api/pocket/command",
        json={"channel": "telegram", "sender": "owner", "command_text": f"/approve {apr['id']}"},
    ).json()
    assert "approved" in pocket["reply"]
    assert pocket["approval"]["status"] == "approved"


def test_everyday_suites_strict_grounding_flashcards_reverse_api_and_csv(tmp_path: Path) -> None:
    client = _make_phase3_client(tmp_path)

    # Add a grounded note to vault
    client.post(
        "/api/memory/human",
        json={"filename": "physics.md", "content": "# Physics\nPlanck constant is 6.626e-34 J s.\n"},
    )

    # Strict Grounding Mode cites exact [file:line]
    g_ok = client.post("/api/suites/strict-ground", json={"question": "What is Planck constant?"}).json()
    assert g_ok["grounded"] is True
    assert "human/physics.md:2" in g_ok["answer"]

    # Refuses to hallucinate when nothing matches
    g_miss = client.post("/api/suites/strict-ground", json={"question": "Zorgblattian hyperdrive specs"}).json()
    assert g_miss["grounded"] is False

    # SM-2 Flashcards
    fc = client.post(
        "/api/suites/flashcards",
        json={"deck": "physics", "front": "Planck constant?", "back": "6.626e-34 J s"},
    ).json()
    rev1 = client.post(f"/api/suites/flashcards/{fc['id']}/review", json={"quality": 5}).json()
    rev2 = client.post(f"/api/suites/flashcards/{fc['id']}/review", json={"quality": 5}).json()
    assert rev1["repetitions"] == 1
    assert rev2["interval_days"] == 6

    # Reverse-API cURL Harvester strips tracking cookies & hides Bearer token
    harv = client.post(
        "/api/suites/reverse-api",
        json={
            "curl_command": "curl -X POST https://api.shop.local/v1/orders -H 'Authorization: Bearer secret_tok_99' -H 'Cookie: session=abc' -H 'Content-Type: application/json' -d '{\"id\":1}'"
        },
    ).json()
    assert harv["method"] == "POST"
    assert "Cookie" not in harv["clean_headers"]
    assert "secret_tok_99" not in harv["generated_python"]
    assert "${API_TOKEN}" in str(harv["clean_headers"])

    # Local CSV Analytics ($0.00 tokens)
    csv_res = client.post(
        "/api/suites/csv-analyze",
        json={"csv_text": "item,price\napple,10\nbanana,20\ncherry,30\n"},
    ).json()
    assert csv_res["row_count"] == 3
    assert csv_res["summary"]["price"]["mean"] == 20.0
    assert csv_res["tokens_used"] == 0
