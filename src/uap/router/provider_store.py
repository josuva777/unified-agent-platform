"""Universal BYOK Provider Hub — Add ANY API Key (no model required), Live /models Auto-Discovery, & 4-Mode Auto-Selector."""

from __future__ import annotations

import json
import ipaddress
import re
from typing import Any, Dict, List, Optional
from urllib.parse import quote, urlsplit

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


def validate_provider_base_url(base_url: str) -> str:
    clean_url = base_url.strip().rstrip("/")
    try:
        parsed = urlsplit(clean_url)
        hostname = parsed.hostname
        parsed.port
    except ValueError as exc:
        raise ValueError("Provider Base URL must be a valid HTTP(S) URL.") from exc

    if parsed.scheme not in {"http", "https"} or not hostname:
        raise ValueError("Provider Base URL must use http:// or https:// and include a hostname.")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError("Provider Base URL must not contain embedded credentials.")
    if parsed.query or parsed.fragment:
        raise ValueError("Provider Base URL must not contain a query string or fragment.")

    if parsed.scheme == "http" and hostname.lower().rstrip(".") != "localhost":
        try:
            address = ipaddress.ip_address(hostname.split("%", 1)[0])
        except ValueError as exc:
            raise ValueError("Plain HTTP provider URLs are allowed only for localhost services; use HTTPS.") from exc
        if not address.is_loopback:
            raise ValueError("Plain HTTP provider URLs are allowed only for localhost services; use HTTPS.")
    return clean_url


def redact_provider_error(message: str, secrets: List[str]) -> str:
    redacted = message
    for secret in sorted({value for value in secrets if value}, key=len, reverse=True):
        redacted = redacted.replace(secret, "[REDACTED]")
        redacted = redacted.replace(quote(secret, safe=""), "[REDACTED]")
    return redacted


def normalize_gemini_model(model: str) -> str:
    """Fix Gemini HTTP 400 unexpected model name format by stripping models/ or google/ prefixes."""
    m = (model or "").strip()
    if not m or m.lower() in {"auto", "openrouter/free"} or m.endswith(":free"):
        return "gemini-2.5-flash"
    if "/" in m:
        m = m.split("/")[-1]
    return m


# Broad catalog of 15+ providers + Custom OpenAI-Compatible (user never has to type model when adding key)
PROVIDER_PRESETS: List[Dict[str, str]] = [
    {"name": "openrouter", "label": "OpenRouter (200+ Models & Free Tier)", "base_url": "https://openrouter.ai/api/v1", "protocol": "openai", "default_model": "openrouter/free"},
    {"name": "omnirouter", "label": "OmniRouter", "base_url": "https://api.omnirouter.ai/v1", "protocol": "openai", "default_model": "auto"},
    {"name": "gemini", "label": "Google Gemini (AI Studio)", "base_url": "https://generativelanguage.googleapis.com/v1beta", "protocol": "gemini", "default_model": "gemini-2.5-flash"},
    {"name": "openai", "label": "OpenAI", "base_url": "https://api.openai.com/v1", "protocol": "openai", "default_model": "gpt-4o-mini"},
    {"name": "anthropic", "label": "Anthropic Claude", "base_url": "https://api.anthropic.com/v1", "protocol": "anthropic", "default_model": "claude-3-5-haiku-latest"},
    {"name": "groq", "label": "Groq (Ultra-Fast Free Tier)", "base_url": "https://api.groq.com/openai/v1", "protocol": "openai", "default_model": "llama-3.3-70b-versatile"},
    {"name": "deepseek", "label": "DeepSeek", "base_url": "https://api.deepseek.com/v1", "protocol": "openai", "default_model": "deepseek-chat"},
    {"name": "xai", "label": "xAI Grok", "base_url": "https://api.x.ai/v1", "protocol": "openai", "default_model": "grok-3-mini"},
    {"name": "mistral", "label": "Mistral AI", "base_url": "https://api.mistral.ai/v1", "protocol": "openai", "default_model": "mistral-small-latest"},
    {"name": "together", "label": "Together AI", "base_url": "https://api.together.xyz/v1", "protocol": "openai", "default_model": "meta-llama/Llama-3.3-70B-Instruct-Turbo"},
    {"name": "fireworks", "label": "Fireworks AI", "base_url": "https://api.fireworks.ai/inference/v1", "protocol": "openai", "default_model": "accounts/fireworks/models/llama-v3p3-70b-instruct"},
    {"name": "perplexity", "label": "Perplexity Sonar", "base_url": "https://api.perplexity.ai", "protocol": "openai", "default_model": "sonar"},
    {"name": "huggingface", "label": "HuggingFace Inference", "base_url": "https://router.huggingface.co/v1", "protocol": "openai", "default_model": "Qwen/Qwen2.5-72B-Instruct"},
    {"name": "cerebras", "label": "Cerebras (Ultra-Fast)", "base_url": "https://api.cerebras.ai/v1", "protocol": "openai", "default_model": "llama3.1-8b"},
    {"name": "ollama", "label": "Local Ollama (100% Offline)", "base_url": "http://127.0.0.1:11434/v1", "protocol": "openai", "default_model": "llama3.2"},
    {"name": "lmstudio", "label": "LM Studio (Local Server)", "base_url": "http://127.0.0.1:1234/v1", "protocol": "openai", "default_model": "local-model"},
    {"name": "custom", "label": "Custom API Key & Base URL", "base_url": "https://api.example.com/v1", "protocol": "openai", "default_model": "auto"},
]

ANTHROPIC_KNOWN_MODELS = [
    "claude-3-5-haiku-latest",
    "claude-3-5-sonnet-latest",
    "claude-sonnet-4-20250514",
    "claude-opus-4-20250514",
]

VALID_MODES = ("fast", "normal", "high", "xhigh")


def score_model_tier(model_id: str) -> int:
    """Rank model capability (higher = stronger flagship for XHigh, lower = faster/cheaper for Fast)."""
    m = model_id.lower()
    if any(k in m for k in ("opus", "gpt-5", "o3", "o1-pro", "2.5-pro", "3-pro", "405b", "deepseek-r1", "grok-4", "grok-3")):
        return 100
    if any(k in m for k in ("sonnet", "gpt-4o", "gemini-2.5-flash", "2.0-pro", "deepseek-chat", "70b", "72b", "large", "sonar-pro")):
        return 70
    if any(k in m for k in ("mini", "haiku", "flash-lite", "flash", "small", "8b", "3b", "nano", ":free")):
        return 30
    return 50


class ProviderStore:
    """Universal BYOK key manager with live /models auto-discovery and Fast/Normal/High/XHigh mode selection."""

    def __init__(
        self,
        settings: Settings,
        db: LocalDatabase,
        transport: Optional[httpx.AsyncBaseTransport] = None,
    ) -> None:
        self.settings = settings
        self.db = db
        self.transport = transport
        self._discovered_models: Dict[str, List[str]] = {}
        self.load_into_settings()

    def load_into_settings(self) -> None:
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
        api_keys: List[str],
        default_model: str = "",
        protocol: str = "openai",
        extra_headers: Optional[Dict[str, str]] = None,
        set_as_default: bool = False,
    ) -> Dict[str, Any]:
        slug = re.sub(r"[^a-z0-9_-]+", "-", name.strip().lower()).strip("-")
        if not slug:
            raise ValueError("Provider name cannot be empty.")
        preset = next((p for p in PROVIDER_PRESETS if p["name"] == slug), None)
        clean_url = validate_provider_base_url(base_url.strip() or (preset["base_url"] if preset else ""))

        proto = protocol.strip().lower() or (preset["protocol"] if preset else "openai")
        if proto not in {"openai", "anthropic", "gemini"}:
            raise ValueError("Protocol must be openai, anthropic, or gemini.")
        model = default_model.strip() or (preset["default_model"] if preset else "auto")
        if proto == "gemini":
            model = normalize_gemini_model(model)

        clean_keys = [k.strip() for k in api_keys if k.strip()]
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
                label.strip() or (preset["label"] if preset else slug.title()),
                clean_url,
                proto,
                model,
                json.dumps(clean_keys),
                json.dumps(headers),
                utc_now_iso(),
            ),
        )
        self.load_into_settings()
        if set_as_default:
            self.settings.default_provider = slug
            self.settings.default_model = model
        return self.get_provider_public(slug)

    def delete_provider(self, name: str) -> Dict[str, Any]:
        slug = name.strip().lower()
        self.db.execute("DELETE FROM provider_configs WHERE name = ?", (slug,))
        if slug in self.settings.providers:
            self.settings.providers[slug].api_keys = []
        self._discovered_models.pop(slug, None)
        return {"deleted": slug}

    def get_provider_public(self, name: str) -> Dict[str, Any]:
        slug = name.strip().lower()
        spec = self.settings.providers.get(slug)
        if not spec:
            raise KeyError(f"Provider '{slug}' not found")
        row = self.db.query_one("SELECT label FROM provider_configs WHERE name = ?", (slug,))
        preset = next((p for p in PROVIDER_PRESETS if p["name"] == slug), None)
        return {
            "name": slug,
            "label": (row["label"] if row else (preset["label"] if preset else slug.title())),
            "base_url": spec.base_url,
            "protocol": spec.protocol,
            "default_model": spec.default_model,
            "configured_keys": len(spec.api_keys),
            "masked_keys": [mask_key(k) for k in spec.api_keys],
            "discovered_models": self._discovered_models.get(slug, [spec.default_model]),
            "ready": len(spec.api_keys) > 0,
            "is_default": slug == self.settings.default_provider,
        }

    def list_all_public(self) -> Dict[str, Any]:
        names = sorted(self.settings.providers.keys())
        return {
            "default_provider": self.settings.default_provider,
            "default_model": self.settings.default_model,
            "presets": PROVIDER_PRESETS,
            "providers": [self.get_provider_public(n) for n in names],
            "mode_overrides": self.get_mode_overrides(),
        }

    async def discover_models(self, name: str) -> Dict[str, Any]:
        """Auto-fetch all available models directly from the user's API key."""
        slug = name.strip().lower()
        spec = self.settings.providers.get(slug)
        if not spec:
            raise KeyError(f"Provider '{slug}' not found")
        if not spec.api_keys:
            return {"ok": False, "provider": slug, "models": [], "error": "Add an API key first."}

        key = spec.api_keys[0]
        models: List[str] = []
        async with httpx.AsyncClient(timeout=20.0, transport=self.transport) as client:
            try:
                base_url = validate_provider_base_url(spec.base_url)
                if spec.protocol == "gemini":
                    resp = await client.get(f"{base_url}/models", params={"key": key})
                    resp.raise_for_status()
                    for item in resp.json().get("models", []):
                        methods = item.get("supportedGenerationMethods", [])
                        if not methods or "generateContent" in methods:
                            raw_name = str(item.get("name", ""))
                            if raw_name:
                                models.append(normalize_gemini_model(raw_name))
                elif spec.protocol == "anthropic":
                    resp = await client.get(
                        f"{base_url}/models",
                        headers={"x-api-key": key, "anthropic-version": "2023-06-01"},
                    )
                    if resp.status_code == 200:
                        models = [str(m["id"]) for m in resp.json().get("data", []) if m.get("id")]
                    if not models:
                        models = list(ANTHROPIC_KNOWN_MODELS)
                else:
                    headers = {"Authorization": f"Bearer {key}"}
                    headers.update(spec.extra_headers)
                    resp = await client.get(f"{base_url}/models", headers=headers)
                    resp.raise_for_status()
                    data = resp.json()
                    raw_list = data.get("data", data) if isinstance(data, dict) else data
                    if isinstance(raw_list, list):
                        for item in raw_list:
                            mid = item.get("id") if isinstance(item, dict) else str(item)
                            if mid:
                                models.append(str(mid))
            except Exception as exc:
                return {
                    "ok": False,
                    "provider": slug,
                    "models": [spec.default_model],
                    "error": redact_provider_error(str(exc), [key]),
                }

        deduped = sorted(set(models))
        if deduped:
            self._discovered_models[slug] = deduped
            if spec.default_model not in deduped and spec.default_model == "auto":
                spec.default_model = deduped[0]
        return {"ok": True, "provider": slug, "count": len(deduped), "models": deduped}

    # --- 4 Intelligence Modes: fast | normal (default) | high | xhigh ---
    def set_mode_override(self, mode: str, provider: str, model: str) -> Dict[str, Any]:
        m = mode.strip().lower()
        if m not in VALID_MODES:
            raise ValueError(f"Mode must be one of {VALID_MODES}")
        self.db.execute(
            """
            INSERT INTO mode_routing (mode, provider, model, updated_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(mode) DO UPDATE SET
                provider=excluded.provider,
                model=excluded.model,
                updated_at=excluded.updated_at
            """,
            (m, provider.strip().lower(), model.strip(), utc_now_iso()),
        )
        return {"mode": m, "provider": provider.strip().lower(), "model": model.strip()}

    def get_mode_overrides(self) -> Dict[str, Dict[str, str]]:
        rows = self.db.query_all("SELECT mode, provider, model FROM mode_routing")
        return {r["mode"]: {"provider": r["provider"], "model": r["model"]} for r in rows}

    def resolve_mode_route(self, mode: str = "normal") -> Dict[str, str]:
        """
        Resolve (provider, model) for fast | normal | high | xhigh:
        - Uses user's saved per-mode override if configured.
        - Otherwise scans ALL configured API keys + discovered models and picks:
          * xhigh -> highest-tier flagship model across all keys
          * high  -> strong reasoning/coding model
          * fast  -> fastest/cheapest/free model
          * normal -> balanced default
        """
        m = (mode or "normal").strip().lower()
        overrides = self.get_mode_overrides()
        if m in overrides:
            return overrides[m]

        candidates: List[tuple[int, str, str]] = []
        for pname, spec in self.settings.providers.items():
            if not spec.api_keys or pname == "ollama":
                continue
            avail = self._discovered_models.get(pname) or [spec.default_model]
            for mid in avail:
                candidates.append((score_model_tier(mid), pname, mid))

        if not candidates:
            return {"provider": self.settings.default_provider, "model": self.settings.default_model}

        candidates.sort(key=lambda x: x[0])
        if m == "fast":
            _, p, mid = candidates[0]
            return {"provider": p, "model": mid}
        if m == "xhigh":
            _, p, mid = candidates[-1]
            return {"provider": p, "model": mid}
        if m == "high":
            idx = max(0, int(len(candidates) * 0.75) - 1)
            _, p, mid = candidates[idx]
            return {"provider": p, "model": mid}
        # normal (default)
        idx = len(candidates) // 2
        _, p, mid = candidates[idx]
        return {"provider": p, "model": mid}

    async def test_connection(self, name: str, model_override: Optional[str] = None) -> Dict[str, Any]:
        slug = name.strip().lower()
        spec = self.settings.providers.get(slug)
        if not spec:
            raise KeyError(f"Provider '{slug}' not found")
        if not spec.api_keys:
            return {"ok": False, "provider": slug, "error": "No API key configured for this provider."}

        model = model_override or spec.default_model
        if spec.protocol == "gemini":
            model = normalize_gemini_model(model)
        key = spec.api_keys[0]
        async with httpx.AsyncClient(timeout=20.0, transport=self.transport) as client:
            try:
                base_url = validate_provider_base_url(spec.base_url)
                if spec.protocol == "anthropic":
                    resp = await client.post(
                        f"{base_url}/messages",
                        headers={"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
                        json={"model": model, "max_tokens": 8, "messages": [{"role": "user", "content": "ping"}]},
                    )
                elif spec.protocol == "gemini":
                    resp = await client.post(
                        f"{base_url}/models/{model}:generateContent",
                        params={"key": key},
                        headers={"content-type": "application/json"},
                        json={"contents": [{"role": "user", "parts": [{"text": "ping"}]}]},
                    )
                else:
                    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
                    headers.update(spec.extra_headers)
                    resp = await client.post(
                        f"{base_url}/chat/completions",
                        headers=headers,
                        json={"model": model, "max_tokens": 8, "messages": [{"role": "user", "content": "ping"}]},
                    )
                if resp.status_code < 400:
                    return {"ok": True, "provider": slug, "model": model, "http_status": resp.status_code, "message": f"Connected cleanly to {slug} ({model})."}
                hint = " Tip: Check if your Base URL needs '/v1' at the end." if (resp.status_code == 404 and not base_url.endswith("/v1")) else ""
                error = redact_provider_error(resp.text[:220], [key])
                return {"ok": False, "provider": slug, "model": model, "http_status": resp.status_code, "error": f"HTTP {resp.status_code}: {error}{hint}"}
            except Exception as exc:
                return {
                    "ok": False,
                    "provider": slug,
                    "model": model,
                    "error": redact_provider_error(str(exc), [key]),
                }
