"""Smart BYOK Multi-Provider Router with Failover, Cache-Prefix Alignment, PII Airlock, and Budget Circuit Breaker."""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import httpx

from uap.core.config import ProviderSpec, Settings
from uap.core.storage import LocalDatabase, utc_now_iso
from uap.router.provider_store import normalize_gemini_model, redact_provider_error, validate_provider_base_url
from uap.router.token_optimizer import optimize_messages_for_tokens
from uap.security.airlock import AirlockSession, assert_egress_safe


class BudgetExceededError(RuntimeError):
    """Raised when a task or daily USD spend cap is reached."""


class ProviderRoutingError(RuntimeError):
    """Raised when all keys and fallback providers fail."""


# Approximate USD per 1M tokens (input, output) for local cost telemetry.
# Free-tier models (e.g. OpenRouter ':free' or local Ollama) cost $0.00.
MODEL_PRICING_PER_1M: Dict[str, tuple[float, float]] = {
    "meta-llama/llama-3.3-70b-instruct:free": (0.0, 0.0),
    "google/gemini-2.0-flash-exp:free": (0.0, 0.0),
    "deepseek/deepseek-r1:free": (0.0, 0.0),
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4o": (2.50, 10.00),
    "claude-3-5-haiku-latest": (0.80, 4.00),
    "claude-3-5-sonnet-latest": (3.00, 15.00),
    "gemini-2.0-flash": (0.10, 0.40),
    "deepseek-chat": (0.27, 1.10),
    "llama-3.3-70b-versatile": (0.59, 0.79),
}


def estimate_cost_usd(
    model: str,
    prompt_tokens: int,
    completion_tokens: int,
    cached_tokens: int = 0,
    provider: str = "",
) -> tuple[float, float]:
    """Return (actual_usd_cost, saved_usd_from_cache)."""
    if provider == "ollama" or model.endswith(":free"):
        return 0.0, 0.0
    in_rate, out_rate = MODEL_PRICING_PER_1M.get(model, (0.50, 1.50))
    billable_in = max(0, prompt_tokens - cached_tokens)
    cached_cost = (cached_tokens / 1_000_000.0) * (in_rate * 0.10)
    normal_cost = (billable_in / 1_000_000.0) * in_rate + (completion_tokens / 1_000_000.0) * out_rate
    full_unaligned_cost = (prompt_tokens / 1_000_000.0) * in_rate + (completion_tokens / 1_000_000.0) * out_rate
    actual = round(normal_cost + cached_cost, 6)
    saved = round(max(0.0, full_unaligned_cost - actual), 6)
    return actual, saved


def align_cache_prefix(
    system_static: str,
    memory_context: str,
    messages: List[Dict[str, str]],
    dynamic_tail: str = "",
) -> List[Dict[str, str]]:
    """
    Deterministic Cache-Prefix Aligner:
    Pins static system instructions + stable memory to the exact byte-aligned prefix,
    and appends volatile dynamic context (timestamps, live state) to the tail.
    """
    aligned: List[Dict[str, str]] = []
    prefix_parts = [p.strip() for p in (system_static, memory_context) if p and p.strip()]
    if prefix_parts:
        aligned.append({"role": "system", "content": "\n\n".join(prefix_parts)})

    for msg in messages:
        aligned.append({"role": msg["role"], "content": msg["content"]})

    if dynamic_tail.strip():
        if aligned and aligned[-1]["role"] == "user":
            aligned[-1] = {
                "role": "user",
                "content": f"{aligned[-1]['content']}\n\n[Runtime Context]\n{dynamic_tail.strip()}",
            }
        else:
            aligned.append({"role": "user", "content": f"[Runtime Context]\n{dynamic_tail.strip()}"})
    return aligned


@dataclass
class ChatResult:
    content: str
    provider: str
    model: str
    task_id: str
    prompt_tokens: int
    completion_tokens: int
    cached_tokens: int
    usd_cost: float
    saved_usd: float
    pii_redacted_count: int
    tokens_saved_est: int = 0
    token_reduction_pct: float = 0.0
    failover_attempts: List[str] = field(default_factory=list)


class BYOKRouter:
    """Universal BYOK router with failover, cache alignment, PII airlock, and USD circuit breakers."""

    def __init__(
        self,
        settings: Settings,
        db: LocalDatabase,
        transport: Optional[httpx.AsyncBaseTransport] = None,
    ) -> None:
        self.settings = settings
        self.db = db
        self.transport = transport

    def get_spend_summary(self, task_id: Optional[str] = None) -> Dict[str, Any]:
        today_prefix = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        day_row = self.db.query_one(
            """
            SELECT COALESCE(SUM(usd_cost), 0.0) AS day_usd,
                   COALESCE(SUM(saved_usd), 0.0) AS day_saved_usd,
                   COALESCE(SUM(prompt_tokens), 0) AS day_prompt_tokens,
                   COALESCE(SUM(completion_tokens), 0) AS day_completion_tokens,
                   COUNT(*) AS day_calls
            FROM spend_ledger
            WHERE created_at LIKE ?
            """,
            (f"{today_prefix}%",),
        ) or {}

        task_usd = 0.0
        if task_id:
            t_row = self.db.query_one(
                "SELECT COALESCE(SUM(usd_cost), 0.0) AS task_usd FROM spend_ledger WHERE task_id = ?",
                (task_id,),
            )
            task_usd = float(t_row["task_usd"]) if t_row else 0.0

        return {
            "today_usd": round(float(day_row.get("day_usd", 0.0)), 6),
            "today_saved_usd": round(float(day_row.get("day_saved_usd", 0.0)), 6),
            "today_prompt_tokens": int(day_row.get("day_prompt_tokens", 0)),
            "today_completion_tokens": int(day_row.get("day_completion_tokens", 0)),
            "today_calls": int(day_row.get("day_calls", 0)),
            "max_usd_per_day": self.settings.max_usd_per_day,
            "max_usd_per_task": self.settings.max_usd_per_task,
            "task_usd": round(task_usd, 6),
        }

    def _check_budget(self, task_id: str) -> None:
        summary = self.get_spend_summary(task_id=task_id)
        if summary["today_usd"] >= self.settings.max_usd_per_day:
            raise BudgetExceededError(
                f"Daily USD budget circuit breaker tripped: ${summary['today_usd']:.4f} >= ${self.settings.max_usd_per_day:.2f}"
            )
        if summary["task_usd"] >= self.settings.max_usd_per_task:
            raise BudgetExceededError(
                f"Per-task USD budget circuit breaker tripped for {task_id}: ${summary['task_usd']:.4f} >= ${self.settings.max_usd_per_task:.2f}"
            )

    def _record_spend(
        self,
        task_id: str,
        provider: str,
        model: str,
        prompt_tokens: int,
        completion_tokens: int,
        cached_tokens: int,
        usd_cost: float,
        saved_usd: float,
    ) -> None:
        self.db.execute(
            """
            INSERT INTO spend_ledger
                (task_id, provider, model, prompt_tokens, completion_tokens, cached_tokens, usd_cost, saved_usd, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                task_id,
                provider,
                model,
                prompt_tokens,
                completion_tokens,
                cached_tokens,
                usd_cost,
                saved_usd,
                utc_now_iso(),
            ),
        )

    def list_providers(self) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        for name, spec in self.settings.providers.items():
            out.append(
                {
                    "name": name,
                    "base_url": spec.base_url,
                    "protocol": spec.protocol,
                    "default_model": spec.default_model,
                    "configured_keys": len(spec.api_keys),
                    "ready": len(spec.api_keys) > 0,
                }
            )
        return out

    async def chat(
        self,
        messages: List[Dict[str, str]],
        provider: Optional[str] = None,
        model: Optional[str] = None,
        system_static: str = "You are Unified Agent Platform, a concise, accurate, local-first AI assistant.",
        memory_context: str = "",
        dynamic_tail: str = "",
        task_id: Optional[str] = None,
        fallback_providers: Optional[List[str]] = None,
        api_key_override: Optional[str] = None,
        base_url_override: Optional[str] = None,
    ) -> ChatResult:
        tid = task_id or f"task_{uuid.uuid4().hex[:10]}"
        self._check_budget(tid)

        # 1. Deterministic Cache-Prefix Alignment + Smart Token Optimizer
        aligned_raw = align_cache_prefix(system_static, memory_context, messages, dynamic_tail)
        aligned, opt_stats = optimize_messages_for_tokens(aligned_raw)

        # 2. Local PII & Secret Airlock (scrub before outbound HTTP)
        airlock = AirlockSession()
        outbound_messages: List[Dict[str, str]] = []
        for msg in aligned:
            text = airlock.scrub(msg["content"]) if self.settings.pii_airlock_enabled else msg["content"]
            outbound_messages.append({"role": msg["role"], "content": text})

        # 3. Egress-Only Secret Leak Detector (never blocks local writes; blocks outbound HTTP leaks)
        assert_egress_safe(json.dumps(outbound_messages))

        primary_name = (provider or self.settings.default_provider).lower()
        chain: List[str] = [primary_name] + [
            p.lower() for p in (fallback_providers or []) if p.lower() != primary_name
        ]

        attempts: List[str] = []
        last_error: Optional[str] = None

        async with httpx.AsyncClient(timeout=45.0, transport=self.transport) as client:
            for prov_name in chain:
                spec = self.settings.providers.get(prov_name)
                if not spec:
                    attempts.append(f"{prov_name}:unknown_provider")
                    continue

                keys = [api_key_override] if (api_key_override and prov_name == primary_name) else list(spec.api_keys)
                if not keys:
                    attempts.append(f"{prov_name}:no_api_key")
                    continue

                target_url = validate_provider_base_url(
                    base_url_override if (base_url_override and prov_name == primary_name) else spec.base_url
                )
                target_model = (model if (model and prov_name == primary_name) else spec.default_model)

                for key_idx, key in enumerate(keys):
                    try:
                        resp_text, p_tok, c_tok, cached_tok = await self._dispatch_once(
                            client=client,
                            spec=spec,
                            base_url=target_url,
                            api_key=key,
                            model=target_model,
                            messages=outbound_messages,
                        )
                        restored = airlock.restore(resp_text) if self.settings.pii_airlock_enabled else resp_text
                        usd_cost, saved_usd = estimate_cost_usd(
                            target_model, p_tok, c_tok, cached_tok, provider=prov_name
                        )
                        self._record_spend(
                            tid, prov_name, target_model, p_tok, c_tok, cached_tok, usd_cost, saved_usd
                        )
                        return ChatResult(
                            content=restored,
                            provider=prov_name,
                            model=target_model,
                            task_id=tid,
                            prompt_tokens=p_tok,
                            completion_tokens=c_tok,
                            cached_tokens=cached_tok,
                            usd_cost=usd_cost,
                            saved_usd=saved_usd,
                            pii_redacted_count=airlock.redacted_count,
                            tokens_saved_est=opt_stats['tokens_saved'],
                            token_reduction_pct=opt_stats['reduction_pct'],
                            failover_attempts=attempts,
                        )
                    except httpx.HTTPStatusError as exc:
                        code = exc.response.status_code
                        attempts.append(f"{prov_name}[key#{key_idx+1}]:http_{code}")
                        last_error = redact_provider_error(
                            f"{prov_name} HTTP {code}: {exc.response.text[:200]}",
                            keys,
                        )
                        if code in {429, 500, 502, 503, 504}:
                            continue
                        break
                    except Exception as exc:
                        attempts.append(f"{prov_name}[key#{key_idx+1}]:{type(exc).__name__}")
                        last_error = redact_provider_error(str(exc), keys)
                        continue

        raise ProviderRoutingError(
            f"All BYOK providers/keys failed. Attempts: {attempts}. Last error: {last_error}"
        )

    async def _dispatch_once(
        self,
        client: httpx.AsyncClient,
        spec: ProviderSpec,
        base_url: str,
        api_key: str,
        model: str,
        messages: List[Dict[str, str]],
    ) -> tuple[str, int, int, int]:
        if spec.protocol == "anthropic":
            sys_msgs = [m["content"] for m in messages if m["role"] == "system"]
            non_sys = [m for m in messages if m["role"] != "system"]
            body: Dict[str, Any] = {
                "model": model,
                "max_tokens": 1024,
                "messages": non_sys,
            }
            if sys_msgs:
                body["system"] = [
                    {
                        "type": "text",
                        "text": "\n\n".join(sys_msgs),
                        "cache_control": {"type": "ephemeral"},
                    }
                ]
            resp = await client.post(
                f"{base_url}/messages",
                headers={
                    "x-api-key": api_key,
                    "anthropic-version": "2023-06-01",
                    "content-type": "application/json",
                },
                json=body,
            )
            resp.raise_for_status()
            data = resp.json()
            text = "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")
            usage = data.get("usage", {})
            return (
                text,
                int(usage.get("input_tokens", 0)),
                int(usage.get("output_tokens", 0)),
                int(usage.get("cache_read_input_tokens", 0)),
            )

        if spec.protocol == "gemini":
            sys_msgs = [m["content"] for m in messages if m["role"] == "system"]
            contents = [
                {
                    "role": "model" if m["role"] == "assistant" else "user",
                    "parts": [{"text": m["content"]}],
                }
                for m in messages
                if m["role"] != "system"
            ]
            body = {"contents": contents}
            if sys_msgs:
                body["system_instruction"] = {"parts": [{"text": "\n\n".join(sys_msgs)}]}
            clean_gemini_model = normalize_gemini_model(model)
            resp = await client.post(
                f"{base_url}/models/{clean_gemini_model}:generateContent",
                params={"key": api_key},
                headers={"content-type": "application/json"},
                json=body,
            )
            resp.raise_for_status()
            data = resp.json()
            candidates = data.get("candidates", [])
            parts = candidates[0].get("content", {}).get("parts", []) if candidates else []
            text = "".join(p.get("text", "") for p in parts)
            usage = data.get("usageMetadata", {})
            return (
                text,
                int(usage.get("promptTokenCount", 0)),
                int(usage.get("candidatesTokenCount", 0)),
                int(usage.get("cachedContentTokenCount", 0)),
            )

        # Default: OpenAI-compatible (OpenRouter, OmniRouter, OpenAI, DeepSeek, Groq, Ollama)
        headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
        headers.update(spec.extra_headers)
        resp = await client.post(
            f"{base_url}/chat/completions",
            headers=headers,
            json={"model": model, "messages": messages},
        )
        resp.raise_for_status()
        data = resp.json()
        text = data["choices"][0]["message"]["content"]
        usage = data.get("usage", {})
        cached = 0
        details = usage.get("prompt_tokens_details") or {}
        if isinstance(details, dict):
            cached = int(details.get("cached_tokens", 0))
        return (
            text,
            int(usage.get("prompt_tokens", 0)),
            int(usage.get("completion_tokens", 0)),
            cached,
        )
