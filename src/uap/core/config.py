"""Configuration loader with zero-dependency .env parsing and BYOK key pools."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List


def load_dotenv(env_path: Path) -> None:
    """Load key=value pairs from a .env file into os.environ if not already set."""
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def _split_keys(raw: str) -> List[str]:
    return [k.strip() for k in raw.split(",") if k.strip()]


@dataclass
class ProviderSpec:
    name: str
    base_url: str
    api_keys: List[str] = field(default_factory=list)
    protocol: str = "openai"  # openai | anthropic | gemini
    default_model: str = ""
    extra_headers: Dict[str, str] = field(default_factory=dict)


@dataclass
class Settings:
    host: str = "127.0.0.1"
    port: int = 8420
    api_token: str = ""
    data_dir: Path = field(default_factory=lambda: Path(".uap_data"))
    vault_dir: Path = field(default_factory=lambda: Path(".vault"))
    shadow_mode: bool = True
    pii_airlock_enabled: bool = True
    max_usd_per_task: float = 0.50
    max_usd_per_day: float = 5.00
    max_ram_mb_override: int = 0
    default_provider: str = "openrouter"
    default_model: str = "meta-llama/llama-3.3-70b-instruct:free"
    providers: Dict[str, ProviderSpec] = field(default_factory=dict)

    @classmethod
    def from_env(cls, root_dir: Path | None = None) -> "Settings":
        base = root_dir or Path.cwd()
        load_dotenv(base / ".env")

        data_dir = Path(os.environ.get("UAP_DATA_DIR", ".uap_data"))
        if not data_dir.is_absolute():
            data_dir = base / data_dir

        vault_dir = Path(os.environ.get("UAP_VAULT_DIR", ".vault"))
        if not vault_dir.is_absolute():
            vault_dir = base / vault_dir

        providers: Dict[str, ProviderSpec] = {
            "openrouter": ProviderSpec(
                name="openrouter",
                base_url=os.environ.get("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1").rstrip("/"),
                api_keys=_split_keys(os.environ.get("OPENROUTER_API_KEY", "")),
                protocol="openai",
                default_model="meta-llama/llama-3.3-70b-instruct:free",
                extra_headers={
                    "HTTP-Referer": "https://github.com/unified-agent-platform",
                    "X-Title": "Unified Agent Platform",
                },
            ),
            "omnirouter": ProviderSpec(
                name="omnirouter",
                base_url=os.environ.get("OMNIROUTER_BASE_URL", "https://api.omnirouter.ai/v1").rstrip("/"),
                api_keys=_split_keys(os.environ.get("OMNIROUTER_API_KEY", "")),
                protocol="openai",
                default_model="auto",
            ),
            "openai": ProviderSpec(
                name="openai",
                base_url=os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/"),
                api_keys=_split_keys(os.environ.get("OPENAI_API_KEY", "")),
                protocol="openai",
                default_model="gpt-4o-mini",
            ),
            "anthropic": ProviderSpec(
                name="anthropic",
                base_url=os.environ.get("ANTHROPIC_BASE_URL", "https://api.anthropic.com/v1").rstrip("/"),
                api_keys=_split_keys(os.environ.get("ANTHROPIC_API_KEY", "")),
                protocol="anthropic",
                default_model="claude-3-5-haiku-latest",
            ),
            "gemini": ProviderSpec(
                name="gemini",
                base_url=os.environ.get(
                    "GEMINI_BASE_URL", "https://generativelanguage.googleapis.com/v1beta"
                ).rstrip("/"),
                api_keys=_split_keys(os.environ.get("GEMINI_API_KEY", "")),
                protocol="gemini",
                default_model="gemini-2.0-flash",
            ),
            "deepseek": ProviderSpec(
                name="deepseek",
                base_url=os.environ.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com/v1").rstrip("/"),
                api_keys=_split_keys(os.environ.get("DEEPSEEK_API_KEY", "")),
                protocol="openai",
                default_model="deepseek-chat",
            ),
            "groq": ProviderSpec(
                name="groq",
                base_url=os.environ.get("GROQ_BASE_URL", "https://api.groq.com/openai/v1").rstrip("/"),
                api_keys=_split_keys(os.environ.get("GROQ_API_KEY", "")),
                protocol="openai",
                default_model="llama-3.3-70b-versatile",
            ),
            "ollama": ProviderSpec(
                name="ollama",
                base_url=os.environ.get("OLLAMA_BASE_URL", "http://127.0.0.1:11434/v1").rstrip("/"),
                api_keys=["ollama-local"],
                protocol="openai",
                default_model="llama3.2",
            ),
        }

        return cls(
            host=os.environ.get("UAP_HOST", "127.0.0.1"),
            port=int(os.environ.get("UAP_PORT", "8420")),
            api_token=os.environ.get("UAP_API_TOKEN", "").strip(),
            data_dir=data_dir,
            vault_dir=vault_dir,
            shadow_mode=os.environ.get("UAP_SHADOW_MODE", "true").lower() in {"1", "true", "yes"},
            pii_airlock_enabled=os.environ.get("UAP_PII_AIRLOCK", "true").lower() in {"1", "true", "yes"},
            max_usd_per_task=float(os.environ.get("UAP_MAX_USD_PER_TASK", "0.50")),
            max_usd_per_day=float(os.environ.get("UAP_MAX_USD_PER_DAY", "5.00")),
            max_ram_mb_override=int(os.environ.get("UAP_MAX_RAM_MB", "0")),
            default_provider=os.environ.get("UAP_DEFAULT_PROVIDER", "openrouter"),
            default_model=os.environ.get("UAP_DEFAULT_MODEL", "meta-llama/llama-3.3-70b-instruct:free"),
            providers=providers,
        )
