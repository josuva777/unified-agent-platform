"""End-to-end automated verification suite for Unified Agent Platform Phase 1."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List

import httpx
import pytest
from fastapi.testclient import TestClient

from uap.api.server import create_app
from uap.core.config import ProviderSpec, Settings
from uap.core.hardware import HardwareGovernor
from uap.core.storage import LocalDatabase
from uap.memory.vault import MemoryVault
from uap.router.byok import BYOKRouter, BudgetExceededError, align_cache_prefix
from uap.security.airlock import (
    AirlockSession,
    EgressLeakBlockedError,
    TAINT_EXTERNAL_UNTRUSTED,
    assert_egress_safe,
)
from uap.security.approvals import ApprovalGate, ApprovalRequiredError, HashMismatchError
from uap.workflows.engine import WorkflowEngine


def _make_settings(tmp_path: Path) -> Settings:
    return Settings(
        data_dir=tmp_path / "data",
        vault_dir=tmp_path / "vault",
        shadow_mode=True,
        pii_airlock_enabled=True,
        max_usd_per_task=0.10,
        max_usd_per_day=1.00,
        default_provider="openrouter",
        default_model="meta-llama/llama-3.3-70b-instruct:free",
        providers={
            "openrouter": ProviderSpec(
                name="openrouter",
                base_url="https://openrouter.ai/api/v1",
                api_keys=["key-1-rate-limited", "key-2-healthy"],
                protocol="openai",
                default_model="meta-llama/llama-3.3-70b-instruct:free",
                extra_headers={"HTTP-Referer": "https://github.com/unified-agent-platform", "X-Title": "UAP"},
            ),
            "omnirouter": ProviderSpec(
                name="omnirouter",
                base_url="https://api.omnirouter.ai/v1",
                api_keys=["omni-key-1"],
                protocol="openai",
                default_model="gpt-4o",
            ),
            "anthropic": ProviderSpec(
                name="anthropic",
                base_url="https://api.anthropic.com/v1",
                api_keys=["ant-key-1"],
                protocol="anthropic",
                default_model="claude-3-5-sonnet-latest",
            ),
        },
    )


def test_hardware_governor_live_telemetry_and_manual_cap() -> None:
    gov = HardwareGovernor()
    snap = gov.snapshot()
    assert snap.total_ram_mb > 0
    assert snap.safe_budget_mb >= 128.0
    assert snap.process_rss_mb >= 0
    assert snap.tier in {
        "budget_laptop_2_8gb",
        "everyday_pc_12_24gb",
        "pro_workstation_32_64gb",
        "beast_mode_96gb_plus",
    }
    gov.set_manual_cap(512)
    capped = gov.snapshot()
    assert capped.manual_cap_mb == 512
    assert capped.effective_budget_mb <= 512.0


def test_pii_airlock_and_egress_leak_detector() -> None:
    session = AirlockSession()
    raw = "Email alice@acme.org with key sk-or-v1-1234567890abcdefghij on 192.168.10.5"
    scrubbed = session.scrub(raw)
    assert "alice@acme.org" not in scrubbed
    assert "sk-or-v1-1234567890abcdefghij" not in scrubbed
    assert "192.168.10.5" not in scrubbed
    assert "[EMAIL_1]" in scrubbed
    assert "[API_KEY_1]" in scrubbed
    assert "[INTERNAL_IP_1]" in scrubbed
    assert session.restore(scrubbed) == raw

    # Egress detector blocks raw secrets on outbound HTTP
    with pytest.raises(EgressLeakBlockedError):
        assert_egress_safe("Authorization: sk-or-v1-1234567890abcdefghij")
    assert_egress_safe(scrubbed)


def test_hash_locked_approvals_shadow_mode_and_tamper_rejection(tmp_path: Path) -> None:
    db = LocalDatabase(tmp_path / "uap.db")
    gate = ApprovalGate(db, shadow_mode=True)

    req = gate.request_action(
        action_type="shell_exec",
        target="repo",
        payload={"cmd": "pytest -q"},
        env_snapshot={"PATH": "/usr/bin"},
    )
    assert req["status"] == "pending"
    assert req["shadow_intercepted"] is True

    # Cannot execute while pending
    with pytest.raises(ApprovalRequiredError):
        gate.execute_verified(req["id"], "shell_exec", "repo", {"cmd": "pytest -q"}, {"PATH": "/usr/bin"}, lambda p: p)

    # Approve and execute cleanly
    gate.decide(req["id"], approve=True)
    res = gate.execute_verified(
        req["id"], "shell_exec", "repo", {"cmd": "pytest -q"}, {"PATH": "/usr/bin"}, lambda p: {"ok": p["cmd"]}
    )
    assert res == {"ok": "pytest -q"}

    # CVE-2026-29607 test: mutate payload after approval -> must reject with HashMismatchError
    req2 = gate.request_action(
        action_type="shell_exec",
        target="repo",
        payload={"cmd": "echo safe"},
        env_snapshot={"SHELL": "/bin/sh"},
    )
    gate.decide(req2["id"], approve=True)
    with pytest.raises(HashMismatchError):
        gate.execute_verified(
            req2["id"],
            "shell_exec",
            "repo",
            {"cmd": "rm -rf /"},  # tampered payload!
            {"SHELL": "/bin/sh"},
            lambda p: p,
        )
    assert gate.get(req2["id"])["status"] == "rejected_tampered"

    # Dual-Plane Taint: even with Shadow Mode OFF, EXTERNAL_UNTRUSTED requires approval
    gate.shadow_mode = False
    tainted = gate.request_action(
        action_type="http_post",
        target="https://example.com",
        payload={"body": "hi"},
        taint_level=TAINT_EXTERNAL_UNTRUSTED,
        is_write_or_privileged=True,
    )
    assert tainted["status"] == "pending"


def test_byok_router_openrouter_failover_pii_wire_check_and_budget_breaker(tmp_path: Path) -> None:
    import asyncio

    seen_requests: List[Dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        seen_requests.append({"url": str(request.url), "headers": dict(request.headers), "body": body})
        auth = request.headers.get("authorization", "")
        if "key-1-rate-limited" in auth:
            return httpx.Response(429, json={"error": "rate_limited"})
        if "anthropic.com" in str(request.url):
            return httpx.Response(
                200,
                json={
                    "content": [{"type": "text", "text": "Anthropic ok"}],
                    "usage": {"input_tokens": 1000, "output_tokens": 200, "cache_read_input_tokens": 800},
                },
            )
        # Echo back the scrubbed user token so we verify local restoration
        user_msg = body["messages"][-1]["content"]
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": f"Echo: {user_msg}"}}],
                "usage": {"prompt_tokens": 50000, "completion_tokens": 10000},
            },
        )

    settings = _make_settings(tmp_path)
    db = LocalDatabase(tmp_path / "uap.db")
    router = BYOKRouter(settings, db, transport=httpx.MockTransport(handler))

    # 1. OpenRouter multi-key 429 failover + PII Airlock wire verification
    res = asyncio.run(
        router.chat(
            messages=[{"role": "user", "content": "Send invoice to ceo@startup.io"}],
            provider="openrouter",
            task_id="task_failover",
        )
    )
    assert res.provider == "openrouter"
    assert res.usd_cost == 0.0  # :free model costs $0.00
    assert res.pii_redacted_count == 1
    assert "ceo@startup.io" in res.content  # restored locally!
    assert len(res.failover_attempts) == 1 and "http_429" in res.failover_attempts[0]
    # Verify raw email NEVER left the machine over HTTP
    wire_body = json.dumps(seen_requests[-1]["body"])
    assert "ceo@startup.io" not in wire_body
    assert "[EMAIL_1]" in wire_body

    # 2. Anthropic cache_control breakpoint + cache savings calculation
    ant_res = asyncio.run(
        router.chat(
            messages=[{"role": "user", "content": "Hello Claude"}],
            provider="anthropic",
            task_id="task_ant",
        )
    )
    assert ant_res.cached_tokens == 800
    assert ant_res.saved_usd > 0
    ant_body = seen_requests[-1]["body"]
    assert ant_body["system"][0]["cache_control"] == {"type": "ephemeral"}

    # 3. Hard USD Budget Circuit Breaker on paid OmniRouter gpt-4o
    asyncio.run(
        router.chat(
            messages=[{"role": "user", "content": "Heavy call"}],
            provider="omnirouter",
            model="gpt-4o",
            task_id="task_expensive",
        )
    )
    # 50k in + 10k out on gpt-4o exceeds $0.10 per-task cap -> next call MUST be blocked
    with pytest.raises(BudgetExceededError):
        asyncio.run(
            router.chat(
                messages=[{"role": "user", "content": "Should be blocked"}],
                provider="omnirouter",
                model="gpt-4o",
                task_id="task_expensive",
            )
        )


def test_memory_vault_dual_hemisphere_git_rollback_bitemporal_and_mount(tmp_path: Path) -> None:
    db = LocalDatabase(tmp_path / "uap.db")
    vault = MemoryVault(tmp_path / "vault", db)

    # Initial commit exists
    history0 = vault.list_history()
    assert len(history0) >= 1
    initial_sha = history0[0]["sha"]

    # Agent CANNOT overwrite human/ hemisphere
    with pytest.raises(PermissionError):
        vault.propose_agent_memory("Hack", "bad", target_hemisphere="human")

    # SESSION_ONLY is ephemeral (not written to Git)
    eph = vault.propose_agent_memory("Temp", "staging key", scope="SESSION_ONLY")
    assert eph["persisted"] is False

    # Propose durable PROJECT_SCOPED memory with [[wikilink]]
    old = vault.propose_agent_memory("Payment Rule", "We use Stripe. See [[MEMORY]].", scope="PROJECT_SCOPED")
    new = vault.propose_agent_memory("Payment Rule v2", "We switched to LemonSqueezy. See [[MEMORY]].", scope="PROJECT_SCOPED")

    # Bi-temporal supersede hides deprecated Stripe fact from default FTS5 search
    vault.supersede_note(old["doc_id"], new["doc_id"])
    stripe_hits = vault.search("Stripe")
    assert len(stripe_hits) == 0
    lemon_hits = vault.search("LemonSqueezy")
    assert len(lemon_hits) == 1

    # Knowledge graph captures [[MEMORY]] edge
    graph = vault.get_graph()
    assert len(graph["nodes"]) >= 4
    assert len(graph["edges"]) >= 2

    # 1-Click Git Rollback restores vault cleanly to initial commit
    rb = vault.rollback(initial_sha)
    assert rb["rolled_back_to"] == initial_sha
    assert not (tmp_path / "vault" / "agent" / "inbox" / "payment-rule.md").exists()

    # Zero-Migration External Folder Mount
    ext_dir = tmp_path / "my_obsidian_vault"
    ext_dir.mkdir()
    (ext_dir / "thesis.md").write_text("# Thesis\nQuantum error correction notes.\n", encoding="utf-8")
    mnt = vault.mount_external_folder(str(ext_dir), "my_obsidian")
    assert mnt["indexed_files"] == 1
    assert len(vault.search("Quantum")) == 1


def test_workflow_explore_freeze_assertions_self_heal_and_replay(tmp_path: Path) -> None:
    db = LocalDatabase(tmp_path / "uap.db")
    vault = MemoryVault(tmp_path / "vault", db)
    engine = WorkflowEngine(db, vault)

    # 1. Zero-token frozen deterministic run with passing assertion
    wf = engine.create_or_freeze_workflow(
        name="Extract & Uppercase",
        description="Deterministic $0.00 pipeline",
        parameters={"raw_json": "string"},
        steps=[
            {"name": "extract_title", "type": "json_extract", "config": {"data": "{{raw_json}}", "key": "title"}},
            {"name": "upper_title", "type": "transform", "config": {"operation": "upper", "input": "{{step_0.value}}"}},
        ],
        assertions=[{"type": "non_empty", "field": "result"}],
        frozen=True,
    )
    run_ok = engine.run_workflow(wf["id"], {"raw_json": '{"title": "hello world"}'})
    assert run_ok["status"] == "succeeded"
    assert run_ok["tokens_used"] == 0
    assert run_ok["usd_cost"] == 0.0
    assert run_ok["traces"][1]["output"]["result"] == "HELLO WORLD"

    # 2. Semantic output assertion failure (no crash, empty string) -> triggers Self-Heal Mode
    run_empty = engine.run_workflow(wf["id"], {"raw_json": '{"title": ""}'})
    assert run_empty["status"] == "needs_self_heal"
    assert run_empty["self_heal"]["trigger"] == "semantic_assertion_failed"

    # 3. Step failure + Replay Time-Machine from Step 1 (reuses Step 0 without re-executing)
    wf_broken = engine.create_or_freeze_workflow(
        name="Broken Step 1",
        description="Tests replay from step 1",
        parameters={"text": "string"},
        steps=[
            {"name": "step0_upper", "type": "transform", "config": {"operation": "upper", "input": "{{text}}"}},
            {"name": "step1_bad_op", "type": "transform", "config": {"operation": "does_not_exist", "input": "{{step_0.result}}"}},
        ],
        frozen=True,
    )
    failed_run = engine.run_workflow(wf_broken["id"], {"text": "replay test"})
    assert failed_run["status"] == "needs_self_heal"
    assert failed_run["self_heal"]["failed_step_index"] == 1

    patched_steps = [
        wf_broken["steps"][0],
        {"name": "step1_fixed", "type": "transform", "config": {"operation": "word_count", "input": "{{step_0.result}}"}},
    ]
    replayed = engine.replay_from_step(failed_run["id"], from_step=1, override_steps=patched_steps)
    assert replayed["status"] == "succeeded"
    assert replayed["traces"][0]["status"] == "replayed_cached"
    assert replayed["traces"][1]["status"] == "succeeded"
    assert replayed["traces"][1]["output"]["count"] == 2
    with pytest.raises(ValueError, match="Replay step"):
        engine.replay_from_step(failed_run["id"], from_step=-1, override_steps=patched_steps)
    with pytest.raises(ValueError, match="Replay step"):
        engine.replay_from_step(failed_run["id"], from_step=len(patched_steps), override_steps=patched_steps)


def test_fastapi_server_and_studio_ui_end_to_end(tmp_path: Path) -> None:
    def mock_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "Studio API live response"}}],
                "usage": {"prompt_tokens": 20, "completion_tokens": 10},
            },
        )

    settings = _make_settings(tmp_path)
    settings.providers["openrouter"].api_keys = ["test-key-ok"]
    app = create_app(settings=settings, transport=httpx.MockTransport(mock_handler))
    client = TestClient(app)

    # Studio HTML loads cleanly
    r_ui = client.get("/")
    assert r_ui.status_code == 200
    assert "Unified Agent Platform" in r_ui.text

    # Health & Hardware
    assert client.get("/api/health").json()["status"] == "ok"
    assert client.get("/api/hardware").json()["total_ram_mb"] > 0

    # Live Chat endpoint
    r_chat = client.post("/api/chat", json={"message": "Hello Studio", "provider": "openrouter"})
    assert r_chat.status_code == 200
    assert r_chat.json()["content"] == "Studio API live response"

    # Airlock Inspector endpoint
    r_air = client.post("/api/security/airlock-test", json={"text": "mail bob@test.com"})
    assert r_air.status_code == 200
    assert "[EMAIL_1]" in r_air.json()["scrubbed"]

    # Cache-Prefix Aligner unit check
    aligned = align_cache_prefix("STATIC_SYS", "STATIC_MEM", [{"role": "user", "content": "Hi"}], dynamic_tail="now=2026")
    assert aligned[0]["role"] == "system"
    assert "STATIC_SYS" in aligned[0]["content"] and "STATIC_MEM" in aligned[0]["content"]
    assert "now=2026" in aligned[-1]["content"]
