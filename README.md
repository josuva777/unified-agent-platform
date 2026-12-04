# Unified Agent Platform

**One core. Every capability. Your keys. Your machine.**

An open-source, local-first, BYOK (Bring Your Own Key) AI Agent Platform that unifies deterministic workflows, Git-backed Obsidian-compatible memory, multi-provider routing with failover & budget circuit breakers, local PII/egress security, hash-locked approvals, and a live Web Studio + Terminal CLI—engineered to run cleanly on a **4 GB–8 GB laptop** and scale elastically to **96 GB+ workstations and Cloud GPUs**.

> **Temporary Working Name:** Unified Agent Platform (final brand name pending owner decision).
> **License:** Apache-2.0 (clean-room permissive open source — zero AGPL contamination).

## Why This Exists

Current AI agent ecosystems force painful trade-offs:
* **Workflow tools (n8n/Dify):** Zero-token execution, but brittle when schemas or web layouts change.
* **Personal OS daemons (OpenClaw/Hermes):** Always-on autonomy, but heavy RAM footprints (1–2 GB+) and severe security/CVE exposure.
* **Coding harnesses (Claude Code/Codex CLI):** Strong terminal loops, but session-bound and prone to massive token burn.
* **Consumer SaaS (ChatGPT/Grok/Claude Duet):** Smooth UI, but walled gardens, quota drain, and zero local sovereignty.

Unified Agent Platform brings these together behind a lightweight, modular micro-kernel with **zero vendor lock-in** and **zero mandatory subscriptions**.

## What Is Live & Verified in Phase 1

Every feature below is 100% implemented, wired end-to-end (backend + Web Studio UI + CLI), and verified by our automated `pytest` suite:

1. **Smart BYOK Multi-Provider Router (`src/uap/router/byok.py`)**
   * First-class support for **OpenRouter** (including free-tier model presets), **OmniRouter / any OpenAI-compatible URL**, **OpenAI**, **Anthropic**, **Google Gemini**, **DeepSeek**, **Groq**, and **local Ollama**.
   * **Quota-Pool & Failover Shield:** Automatic hot-swap across multiple API keys/providers on HTTP 429 or 5xx errors without losing state.
   * **Deterministic Cache-Prefix Aligner:** Pins static system prompts and memory to the byte-aligned prefix and moves dynamic context to the tail (with Anthropic `cache_control` breakpoints).
   * **Hard USD Budget Circuit Breaker:** Tracks exact token counts and USD spend in SQLite and halts execution immediately if per-task or daily limits are exceeded.
2. **Security & Privacy Firewall (`src/uap/security/`)**
   * **Local PII & Secret Airlock:** Redacts emails, API keys, JWTs, phone numbers, SSNs, and private IPs into deterministic tokens (`[EMAIL_1]`, `[API_KEY_1]`) before prompts leave your machine, and restores them locally.
   * **Egress-Only Leak Detector:** Blocks secret exfiltration strictly at external HTTP egress boundaries without breaking local coding file writes.
   * **Dual-Plane Taint Tracking:** Tags data as `USER_DIRECT` vs `EXTERNAL_UNTRUSTED` and blocks unapproved privileged tool calls on tainted inputs.
   * **SHA-256 Hash-Locked Approvals & Shadow Mode:** Signs the exact command + args + env snapshot; rejects execution if a single byte changes after approval. Shadow Mode intercepts all write/shell/POST actions into a visual **Shadow Inbox** for safe review.
3. **Dual-Hemisphere Git-Backed Memory + SQLite FTS5 (`src/uap/memory/vault.py`)**
   * Obsidian-compatible `.vault/` with strict `human/` (read-only for agents) vs. `agent/inbox/` (proposals & `> [!ai-suggestion]` callouts) plus `MEMORY.md`, `USER.md`, and `SOUL.md`.
   * **Bi-Temporal Scope Tagging:** `valid_from`, `superseded_by`, and `SESSION_ONLY` / `PROJECT_SCOPED` / `GLOBAL_USER` tiers so outdated rules never pollute future turns.
   * **Automatic Git Versioning & 1-Click Rollback:** Every memory update creates a clean local Git commit you can revert in one click.
   * **Zero-Migration Universal Folder Mount:** Link any existing Obsidian vault or local folder in place without moving or altering your files.
   * **Live `[[wikilink]]` Knowledge Graph + SQLite FTS5 Full-Text Search.**
4. **Explore → Freeze → Self-Heal Workflow Engine (`src/uap/workflows/engine.py`)**
   * Freeze repeatable multi-step workflows into **$0.00-token deterministic runs** with parameterized inputs and **Semantic Output Assertions**.
   * Automatically catches exceptions or failed assertions and enters **Self-Heal Mode** with a structured repair proposal.
   * **Replay Time-Machine:** Every step trace is persisted in SQLite—edit step N and replay from step N without re-running steps 1 to N-1.
5. **Real-Time Hardware Governor (`src/uap/core/hardware.py`)**
   * Live OS RAM/CPU telemetry using `Safe Budget = Free RAM - 20% OS Buffer` plus manual user override sliders.
6. **Live Web Studio UI + Terminal CLI (`src/uap/studio/`, `src/uap/cli/`)**
   * Clean, fast Web Studio (`http://127.0.0.1:8420`) with Chat, Memory Vault & Graph View, Workflows & Replay, Shadow Inbox & Approvals, Hardware Cockpit, and Cost Ledger—zero dead buttons.
   * Full CLI (`uap serve`, `uap status`, `uap chat`, `uap memory`, `uap workflow`).

## 60-Second Quickstart

```bash
# 1. Clone and configure
cp .env.example .env
# Add your OpenRouter, OmniRouter, Gemini, OpenAI, Anthropic, or Ollama key to .env
# For Docker or remote access, set UAP_API_TOKEN to a unique random secret (at least 32 characters).

# 2. Build the React Studio (Node.js 22+)
npm --prefix frontend ci
npm --prefix frontend run build

# 3. Install the backend (Python 3.11+)
pip install -e ".[dev]"

# 4. Verify everything passes locally
pytest -v

# 5. Launch Web Studio + API Control Plane
uap serve
# Open http://127.0.0.1:8420
```

For frontend development, run `uap serve` in one terminal and
`npm --prefix frontend run dev` in another, then open `http://127.0.0.1:5173`.
Vite proxies API requests to the local FastAPI server.

Or run with Docker:
```bash
# Set UAP_API_TOKEN in .env first. Docker publishes only on localhost.
docker compose up -d
```

The API is loopback-only by default. When `UAP_API_TOKEN` is configured, all control-plane
routes except `/api/health` require `Authorization: Bearer <token>`; the Studio prompts
for the token and keeps it only for the current browser session. The code-executing
swarm endpoint is disabled until a token is configured.

## Full Roadmap & Zero-Feature-Drop Traceability

Every capability from the 68-page master blueprint (`docs/source/Hybrid BYOK AI Agent Platform - Google Gemini.pdf`) is tracked in `docs/planning/`:
* `docs/planning/PROJECT_CHARTER.md`
* `docs/planning/COMPLETE_FEATURE_REGISTRY.md`
* `docs/planning/SYSTEM_ARCHITECTURE.md`
* `docs/planning/SECURITY_THREAT_MODEL.md`
* `docs/planning/DEPENDENCY_AND_LICENSE_REGISTER.md`
* `docs/planning/IMPLEMENTATION_ROADMAP.md`

## License

Licensed under the [Apache License 2.0](LICENSE).
