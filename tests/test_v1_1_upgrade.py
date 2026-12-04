"""End-to-end automated verification suite for Unified Agent Platform v1.1.0."""

from __future__ import annotations

import json
import re
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from uap.api.server import create_app
from uap.core.config import Settings
from uap.core.hardware import compute_adaptive_budget
from uap.router.provider_store import normalize_gemini_model
from uap.router.token_optimizer import optimize_messages_for_tokens


def _make_v11_client(tmp_path: Path) -> TestClient:
    def mock_handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        # Live Gemini /models discovery
        if "generativelanguage.googleapis.com/v1beta/models" in url and request.method == "GET":
            return httpx.Response(
                200,
                json={
                    "models": [
                        {"name": "models/gemini-2.5-flash", "supportedGenerationMethods": ["generateContent"]},
                        {"name": "models/gemini-2.5-pro", "supportedGenerationMethods": ["generateContent"]},
                    ]
                },
            )
        # Live Gemini generateContent (must NEVER contain models/models/!)
        if "generativelanguage.googleapis.com/v1beta/models/" in url and ":generateContent" in url:
            assert "/models/models/" not in url
            assert "/models/google/" not in url
            return httpx.Response(
                200,
                json={
                    "candidates": [{"content": {"parts": [{"text": "Hi from Gemini cleanly!"}]}}],
                    "usageMetadata": {"promptTokenCount": 12, "candidatesTokenCount": 8},
                },
            )
        # Generic OpenAI-compatible /models discovery
        if url.endswith("/models") and request.method == "GET":
            return httpx.Response(200, json={"data": [{"id": "gpt-4o-mini"}, {"id": "o3-pro"}]})
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "Mode routed ok"}}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 6},
            },
        )

    settings = Settings(
        data_dir=tmp_path / "data",
        vault_dir=tmp_path / "vault",
        shadow_mode=True,
        pii_airlock_enabled=True,
        default_provider="gemini",
        default_model="gemini-2.5-flash",
        providers={},
    )
    app = create_app(settings=settings, transport=httpx.MockTransport(mock_handler))
    return TestClient(app)


def test_gemini_http_400_fix_and_live_model_auto_discovery(tmp_path: Path) -> None:
    assert normalize_gemini_model("models/gemini-2.5-flash") == "gemini-2.5-flash"
    assert normalize_gemini_model("google/gemini-2.5-pro") == "gemini-2.5-pro"
    assert normalize_gemini_model("openrouter/free") == "gemini-2.5-flash"

    client = _make_v11_client(tmp_path)
    # Add Gemini key WITHOUT typing any model name
    r_save = client.post(
        "/api/providers/manage",
        json={"name": "gemini", "api_keys": ["demo_gemini_key_12345"], "protocol": "gemini", "set_as_default": True},
    )
    assert r_save.status_code == 200

    # Auto-discover all available models from that key
    disc = client.get("/api/providers/gemini/models").json()
    assert disc["ok"] is True
    assert "gemini-2.5-flash" in disc["models"]
    assert "gemini-2.5-pro" in disc["models"]

    # Chat with 'models/gemini-2.5-flash' still succeeds cleanly (no HTTP 400!)
    r_chat = client.post("/api/chat", json={"message": "hi", "provider": "gemini", "model": "models/gemini-2.5-flash"})
    assert r_chat.status_code == 200
    assert r_chat.json()["content"] == "Hi from Gemini cleanly!"


def test_four_modes_fast_normal_high_xhigh_and_user_override(tmp_path: Path) -> None:
    client = _make_v11_client(tmp_path)
    client.post("/api/providers/manage", json={"name": "gemini", "api_keys": ["gkey_12345"], "protocol": "gemini"})
    client.post("/api/providers/manage", json={"name": "openai", "api_keys": ["okey_12345"], "protocol": "openai"})
    client.get("/api/providers/gemini/models")
    client.get("/api/providers/openai/models")

    # XHigh automatically picks top flagship model across all user keys (o3-pro or gemini-2.5-pro)
    xhigh = client.get("/api/modes/resolve?mode=xhigh").json()
    assert xhigh["model"] in {"o3-pro", "gemini-2.5-pro"}

    # User overrides XHigh to a specific model anytime
    client.post("/api/modes/override", json={"mode": "xhigh", "provider": "gemini", "model": "gemini-2.5-pro"})
    xhigh_custom = client.get("/api/modes/resolve?mode=xhigh").json()
    assert xhigh_custom["provider"] == "gemini"
    assert xhigh_custom["model"] == "gemini-2.5-pro"


def test_ultra_low_ram_200mb_300mb_survival_adaptation() -> None:
    # 8 GB PC with only 200 MB free RAM left -> stays strictly below 200 MB (~160 MB) in survival mode!
    calc200 = compute_adaptive_budget(total_mb=8192.0, avail_mb=200.0)
    assert calc200["survival_mode"] is True
    assert calc200["tier"] == "ultra_low_ram_survival"
    assert calc200["effective_budget_mb"] <= 180.0

    # 8 GB PC with 300 MB free RAM left -> stays strictly below 300 MB (~240 MB)
    calc300 = compute_adaptive_budget(total_mb=8192.0, avail_mb=300.0)
    assert calc300["survival_mode"] is True
    assert calc300["effective_budget_mb"] <= 250.0


def test_smart_token_optimizer_reduces_verbose_prompts_by_60_percent() -> None:
    noisy_log = "\n".join(["ERROR: retrying connection to worker 42..."] * 60)
    messages = [
        {"role": "user", "content": "Old verbose turn " + ("context " * 200)},
        {"role": "assistant", "content": "Old verbose reply " + ("details " * 200)},
        {"role": "user", "content": noisy_log},
    ]
    opt_msgs, stats = optimize_messages_for_tokens(messages)
    assert stats["reduction_pct"] >= 60.0
    assert stats["tokens_saved"] > 0
    assert len(opt_msgs) == 3


def test_chat_to_agent_n8n_graph_code_view_and_studio_v11_ui(tmp_path: Path) -> None:
    client = _make_v11_client(tmp_path)
    built = client.post(
        "/api/agents/build-from-chat",
        json={"description": "Monitor GitHub CI and summarize failing logs"},
    ).json()
    assert "views" in built
    assert len(built["views"]["n8n_graph"]["nodes"]) == 5
    assert "async def run" in built["views"]["python_code"]

    # React Studio exposes the current agent workspace and reasoning modes.
    html = client.get("/").text
    assert "persona-bar" not in html
    script_path = re.search(r'<script[^>]+src="([^"]+)"', html)
    assert script_path
    bundle = client.get("/" + script_path.group(1).removeprefix("./").lstrip("/")).text
    assert "Agents" in bundle
    assert "Max" in bundle
    assert "Workflow" in bundle
