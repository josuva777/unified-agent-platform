"""In-UI BYOK Provider & API Key Manager — drop keys & Base URLs right inside Studio (no .env editing required)."""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional

import httpx

from uap.core.config import ProviderSpec, Settings
from uap.core.storage import LocalDatabase, utc_now_iso


def mask_key(key: str) -> str:
    if not key:
        return ""
    if key == "ollama-local":
        return "local-no-key-needed"
    if len(key) <= 8:
        return "*" * len(key)
    return f"{key[:4]}...{key[-4:]}"


PROVIDER_PRESETS: List[Dict[str, str]] = [
    {
        "name": "openrouter",
        "label": "OpenRouter (Free + 200+ Models)",
        "base_url": "https://openrouter.ai/api/v1",
        "protocol": "openai",
        "default_model": "openrouter/free",
    },
    {
        "name": "omnirouter",
        "label": "OmniRouter / Custom Router",
        "base_url": "https://api.omnirouter.ai/v1",
        "protocol": "openai",
        "default_model": "auto",
    },
    {
        "name": "freellmapi",
        "label": "Free LLM API (OpenAI-Compatible)",
        "base_url": "https://api.groq.com/openai/v1",
        "protocol": "openai",
        "default_model": "llama-3.3-70b-versatile",
    },
    {
        "name": "gemini",
        "label": "Google Gemini (Free Tier & Pro)",
        "base_url": "https://generativelanguage.googleapis.com/v1beta",
        "protocol": "gemini",
        "default_model": "gemini-2.0-flash",
    },
    {
        "name": "openai",
        "label": "OpenAI",
        "base_url": "https://api.openai.com/v1",
        "protocol": "openai",
        "default_model": "gpt-4o-mini",
    },
    {
        "name": "anthropic",
        "label": "Anthropic Claude",
        "base_url": "https://api.anthropic.com/v1",
        "protocol": "anthropic",
        "default_model": "claude-3-5-haiku-latest",
    },
    {
        "name": "deepseek",
        "label": "DeepSeek",
        "base_url": "https://api.deepseek.com/v1",
        "protocol": "openai",
        "default_model": "deepseek-chat",
    },
    {
        "name": "groq",
        "label": "Groq (Ultra-Fast Free Tier)",
        "base_url": "https://api.groq.com/openai/v1",
        "protocol": "openai",
        "default_model": "llama-3.3-70b-versatile",
    },
    {
        "name": "ollama",
        "label": "Local Ollama (100% Offline)",
        "base_url": "http://127.0.0.1:11434/v1",
        "protocol": "openai",
        "default_model": "llama3.2",
    },
]


class ProviderStore:
    """Persists user-configured BYOK providers & keys locally in SQLite and syncs them into Settings."""

    def __init__(
        self,
        settings: Settings,
        db: LocalDatabase,
        transport: Optional[httpx.AsyncBaseTransport] = None,
    ) -> None:
        self.settings = settings
        self.db = db
        self.transport = transport
        self.load_into_settings()

    def load_into_settings(self) -> None:
        """Merge persisted UI provider configs into live Settings.providers."""
        rows = self.db.query_all("SELECT * FROM provider_configs WHERE enabled = 1")
        for r in rows:
            keys = json.loads(r["api_keys_json"])
            headers = json.loads(r["extra_headers_json"])
            name = r["name"].lower()
            existing = self.settings.providers.get(name)
            merged_keys = keys if keys else (existing.api_keys if existing else [])
            self.settings.providers[name] = ProviderSpec(
                name=name,
                base_url=r["base_url"].rstrip("/"),
                api_keys=merged_keys,
                protocol=r["protocol"],
                default_model=r["default_model"],
                extra_headers=headers,
            )

    def upsert_provider(
        self,
        name: str,
        label: str,
        base_url: str,
        default_model: str,
        api_keys: List[str],
        protocol: str = "openai",
        extra_headers: Optional[Dict[str, str]] = None,
        set_as_default: bool = False,
    ) -> Dict[str, Any]:
        slug = re.sub(r"[^a-z0-9_-]+", "-", name.strip().lower()).strip("-")
        if not slug:
            raise ValueError("Provider name cannot be empty.")
        clean_url = base_url.strip().rstrip("/")
        if not clean_url.startswith(("http://", "https://")):
            raise ValueError("Base URL must start with http:// or https://")
        clean_keys = [k.strip() for k in api_keys if k.strip()]

        # If user updates Base URL/model without re-pasting keys, keep existing saved keys
        existing_row = self.db.query_one("SELECT api_keys_json FROM provider_configs WHERE name = ?", (slug,))
        if not clean_keys and existing_row:
            clean_keys = json.loads(existing_row["api_keys_json"])

        headers = extra_headers or (
            {"HTTP-Referer": "https://github.com/unified-agent-platform", "X-Title": "Unified Agent Platform"}
            if slug == "openrouter"
            else {}
        )
        self.db.execute(
            """
            INSERT INTO provider_configs
                (name, label, base_url, protocol, default_model, api_keys_json, extra_headers_json, enabled, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?)
            ON CONFLICT(name) DO UPDATE SET
                label=excluded.label,
                base_url=excluded.base_url,
                protocol=excluded.protocol,
                default_model=excluded.default_model,
                api_keys_json=excluded.api_keys_json,
                extra_headers_json=excluded.extra_headers_json,
                enabled=1,
                updated_at=excluded.updated_at
            """,
            (
                slug,
                label.strip() or slug,
                clean_url,
                protocol,
                default_model.strip() or "auto",
                json.dumps(clean_keys),
                json.dumps(headers),
                utc_now_iso(),
            ),
        )
        self.load_into_settings()
        if set_as_default:
            self.settings.default_provider = slug
            self.settings.default_model = default_model.strip() or self.settings.providers[slug].default_model
        return self.get_provider_public(slug)

    def delete_provider(self, name: str) -> Dict[str, Any]:
        slug = name.strip().lower()
        self.db.execute("DELETE FROM provider_configs WHERE name = ?", (slug,))
        if slug in self.settings.providers:
            self.settings.providers[slug].api_keys = []
        return {"deleted": slug}

    def get_provider_public(self, name: str) -> Dict[str, Any]:
        slug = name.strip().lower()
        spec = self.settings.providers.get(slug)
        if not spec:
            raise KeyError(f"Provider '{slug}' not found")
        row = self.db.query_one("SELECT label, updated_at FROM provider_configs WHERE name = ?", (slug,))
        preset = next((p for p in PROVIDER_PRESETS if p["name"] == slug), None)
        return {
            "name": slug,
            "label": (row["label"] if row else (preset["label"] if preset else slug.title())),
            "base_url": spec.base_url,
            "protocol": spec.protocol,
            "default_model": spec.default_model,
            "configured_keys": len(spec.api_keys),
            "masked_keys": [mask_key(k) for k in spec.api_keys],
            "ready": len(spec.api_keys) > 0,
            "is_default": slug == self.settings.default_provider,
            "source": "studio_ui" if row else "env_or_builtin",
        }

    def list_all_public(self) -> Dict[str, Any]:
        names = sorted(self.settings.providers.keys())
        return {
            "default_provider": self.settings.default_provider,
            "default_model": self.settings.default_model,
            "presets": PROVIDER_PRESETS,
            "providers": [self.get_provider_public(n) for n in names],
        }

    async def test_connection(self, name: str, model_override: Optional[str] = None) -> Dict[str, Any]:
        """Run a real live 1-token ping against a configured provider and return clear diagnostics."""
        slug = name.strip().lower()
        spec = self.settings.providers.get(slug)
        if not spec:
            raise KeyError(f"Provider '{slug}' not found")
        if not spec.api_keys:
            return {"ok": False, "provider": slug, "error": "No API key configured for this provider."}

        model = model_override or spec.default_model
        key = spec.api_keys[0]
        async with httpx.AsyncClient(timeout=20.0, transport=self.transport) as client:
            try:
                if spec.protocol == "anthropic":
                    resp = await client.post(
                        f"{spec.base_url}/messages",
                        headers={
                            "x-api-key": key,
                            "anthropic-version": "2023-06-01",
                            "content-type": "application/json",
                        },
                        json={"model": model, "max_tokens": 8, "messages": [{"role": "user", "content": "ping"}]},
                    )
                elif spec.protocol == "gemini":
                    resp = await client.post(
                        f"{spec.base_url}/models/{model}:generateContent",
                        params={"key": key},
                        headers={"content-type": "application/json"},
                        json={"contents": [{"role": "user", "parts": [{"text": "ping"}]}]},
                    )
                else:
                    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
                    headers.update(spec.extra_headers)
                    resp = await client.post(
                        f"{spec.base_url}/chat/completions",
                        headers=headers,
                        json={"model": model, "max_tokens": 8, "messages": [{"role": "user", "content": "ping"}]},
                    )
                if resp.status_code < 400:
                    return {
                        "ok": True,
                        "provider": slug,
                        "model": model,
                        "http_status": resp.status_code,
                        "message": f"Connected cleanly to {slug} ({model}).",
                    }
                hint = ""
                if resp.status_code == 404 and not spec.base_url.endswith("/v1"):
                    hint = " Tip: Check if your Base URL needs '/v1' at the end."
                return {
                    "ok": False,
                    "provider": slug,
                    "model": model,
                    "http_status": resp.status_code,
                    "error": f"HTTP {resp.status_code}: {resp.text[:220]}{hint}",
                }
            except Exception as exc:
                return {"ok": False, "provider": slug, "model": model, "error": str(exc)}
