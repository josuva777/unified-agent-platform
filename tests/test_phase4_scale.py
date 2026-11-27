"""End-to-end automated verification suite for Unified Agent Platform Phase 4."""

from __future__ import annotations

import base64
from pathlib import Path

from fastapi.testclient import TestClient

from uap.api.server import create_app
from uap.core.config import Settings


def _make_phase4_client(tmp_path: Path) -> TestClient:
    settings = Settings(
        data_dir=tmp_path / "data",
        vault_dir=tmp_path / "vault",
        shadow_mode=True,
        pii_airlock_enabled=True,
        default_provider="openrouter",
        default_model="openrouter/free",
        providers={},
    )
    app = create_app(settings=settings)
    return TestClient(app)


def test_540_compressed_tool_catalog_zero_idle_ram_and_intent_to_pack(tmp_path: Path) -> None:
    client = _make_phase4_client(tmp_path)

    stats = client.get("/api/catalog/stats").json()
    assert stats["total_tools"] == 540
    assert stats["compressed_disk_kb"] < 200.0
    assert stats["idle_ram_mb"] == 0.0
    assert len(stats["professions"]) == 9

    search = client.post("/api/catalog/search", json={"query": "invoice bank reconcile", "top_k": 4}).json()
    assert search["matched_count"] >= 1
    assert search["estimated_token_savings_pct"] > 98.0

    pack = client.post(
        "/api/catalog/intent-pack",
        json={"intent": "I am a student preparing for exams with flashcards and datasets"},
    ).json()
    assert pack["detected_profession"] == "education"
    assert pack["preview_only"] is True
    assert pack["undo_supported"] is True
    assert len(pack["blueprint_items"]) == 3


def test_agentpack_export_import_and_regression_runner(tmp_path: Path) -> None:
    client = _make_phase4_client(tmp_path)

    wf = client.post(
        "/api/workflows",
        json={
            "name": "Echo Upper",
            "steps": [{"name": "up", "type": "transform", "config": {"operation": "upper", "input": "{{text}}"}}],
            "assertions": [{"type": "non_empty", "field": "result"}],
            "frozen": True,
        },
    ).json()

    # Export SHA-256 signed .agentpack
    exp = client.post("/api/agentpack/export", json={"name": "Echo Pack", "workflow_id": wf["id"]}).json()
    assert exp["filename"] == "echo-pack.agentpack"
    assert len(exp["sha256"]) == 64
    assert exp["size_bytes"] > 0

    # Import back and verify SHA-256 signature succeeds
    imp = client.post("/api/agentpack/import", json={"archive_b64": exp["archive_b64"]}).json()
    assert imp["verified_sha256"] == exp["sha256"]
    assert imp["imported_workflow"]["name"] == "Echo Upper (imported)"

    # Chaos / Regression test runner (`uap test`)
    client.post(
        "/api/regression/save",
        json={"name": "Echo non-empty test", "workflow_id": wf["id"], "inputs": {"text": "hello"}, "expected_status": "succeeded"},
    )
    rep = client.post("/api/regression/run").json()
    assert rep["total"] == 1
    assert rep["passed"] == 1
    assert rep["pass_rate_pct"] == 100.0


def test_offline_airplane_mode_and_durable_sqlite_outbox(tmp_path: Path) -> None:
    client = _make_phase4_client(tmp_path)

    # Enable Offline Airplane Mode
    st = client.post("/api/offline/mode", json={"enabled": True}).json()
    assert st["offline_mode"] is True

    # Queue cloud task into durable SQLite outbox
    q = client.post("/api/offline/queue", json={"task_type": "cloud_llm", "payload": {"prompt": "Deep analysis"}}).json()
    assert q["status"] == "queued"

    # Flushing while offline is blocked cleanly
    r_block = client.post("/api/offline/flush")
    assert r_block.status_code == 409

    # Reconnect and flush outbox cleanly
    client.post("/api/offline/mode", json={"enabled": False})
    flushed = client.post("/api/offline/flush").json()
    assert flushed["flushed_count"] == 1
    assert q["id"] in flushed["flushed_ids"]


def test_lightpanda_webmcp_and_ghost_hands_handoff_hibernation(tmp_path: Path) -> None:
    client = _make_phase4_client(tmp_path)

    sess = client.post(
        "/api/browser/sessions",
        json={"url": "https://shop.example.com", "engine": "lightpanda_cdp", "webmcp_tools": ["search_products", "add_to_cart"]},
    ).json()
    assert sess["mode"] == "webmcp_zero_vision"
    assert sess["status"] == "active"

    # Trigger Ghost-Hands CAPTCHA handoff & cookie hibernation
    paused = client.post(f"/api/browser/sessions/{sess['id']}/handoff", json={"challenge_type": "cloudflare_turnstile"}).json()
    assert paused["status"] == "awaiting_human_handoff"
    assert paused["state"]["cookies_hibernated"] is True

    # Resume after human taps CAPTCHA
    resumed = client.post(f"/api/browser/sessions/{sess['id']}/resume").json()
    assert resumed["status"] == "active"
    assert resumed["state"]["cookies_hibernated"] is False
