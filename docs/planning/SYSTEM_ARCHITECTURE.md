# System Architecture — Unified Agent Platform

## 4-Layer Modular Micro-Kernel

```text
┌─────────────────────────────────────────────────────────────────────────┐
│ LAYER 4: USER SURFACES (Web Studio localhost:8420 | Terminal CLI `uap`) │
│  Phase 2+: Telegram/WhatsApp/Discord/Slack | Phase 4: Tauri v2 Desktop  │
└────────────────────────────────────┬────────────────────────────────────┘
                                     │ REST / SSE (Future: AG-UI)
┌────────────────────────────────────▼────────────────────────────────────┐
│ LAYER 3: SECURITY & QUALITY FIREWALL                                    │
│  • Local PII & Secret Airlock (Deterministic Token Scrub & Restore)     │
│  • Egress-Only Leak Detector (Blocks HTTP exfil, never local writes)    │
│  • Dual-Plane Adaptive Taint Tracker (USER_DIRECT vs EXTERNAL_UNTRUSTED)│
│  • SHA-256 Hash-Locked Approval Gates & Shadow Mode Inbox               │
└────────────────────────────────────┬────────────────────────────────────┘
                                     │
┌────────────────────────────────────▼────────────────────────────────────┐
│ LAYER 2: HYBRID EXECUTION ENGINE & SMART BYOK ROUTER                    │
│  • Smart BYOK Router (OpenRouter, OmniRouter, OpenAI, Anthropic,        │
│    Gemini, DeepSeek, Groq, Ollama) + Multi-Key Quota Failover           │
│  • Deterministic Cache-Prefix Aligner + Hard USD Budget Circuit Breaker │
│  • Explore → Freeze → Self-Heal Workflow Engine ($0.00 Compiled Nodes)  │
│  • Step-by-Step Replay Time-Machine                                     │
└───────┬────────────────────────────┬────────────────────────────┬───────┘
        │                            │                            │
┌───────▼──────────────┐  ┌──────────▼──────────┐  ┌─────────────▼───────┐
│ LAYER 1A: MEMORY     │  │ LAYER 1B: HARDWARE  │  │ LAYER 1C: EXTENSIONS│
│ • Dual-Hemisphere    │  │ • 500ms OS Telemetry│  │ • Phase 2: MCP /    │
│   .vault/ (Obsidian) │  │ • Safe RAM Budget = │  │   WASM / Lightpanda │
│ • Git Auto-Commits + │  │   Free - 20% Buffer │  │ • Phase 3: AST /    │
│   1-Click Rollback   │  │ • User Manual Caps  │  │   Swarms / Canvas   │
│ • SQLite WAL + FTS5  │  │ • Elastic Scaling   │  │ • Phase 4+: 500+    │
│ • Bi-Temporal Scopes │  │   4GB -> 256GB/GPU  │  │   Tool Catalog      │
└──────────────────────┘  └─────────────────────┘  └─────────────────────┘
```

## Module Boundaries & Contracts (Phase 1)
1. `uap.core.config` — Loads `.env` and runtime settings with zero hardcoded secrets.
2. `uap.core.storage` — Single embedded SQLite WAL database (`uap.db`) managing spend telemetry, shadow/approval ledger, bi-temporal memory index (FTS5), workflow definitions, and step replay traces.
3. `uap.core.hardware` — Cross-platform OS memory/CPU governor with automatic tier classification and manual override caps.
4. `uap.security.airlock` — Deterministic PII scrubber/restorer + egress-only secret leak detector + taint tagging.
5. `uap.security.approvals` — SHA-256 payload+env hashing, approval lifecycle, and Shadow Mode write interception.
6. `uap.router.byok` — Provider-agnostic async HTTP router, cache-prefix aligner, multi-key 429/5xx failover, and USD budget circuit breaker.
7. `uap.memory.vault` — Obsidian-compatible `.vault/` manager (`human/` read-only vs `agent/inbox/`), Git commit & rollback engine, `[[wikilink]]` graph builder, and zero-migration external folder mounting.
8. `uap.workflows.engine` — Parameterized deterministic workflow runner, semantic post-condition assertions, self-heal trigger, and step-N replay engine.
9. `uap.api.server` + `uap.studio` + `uap.cli` — FastAPI control plane, live single-page Web Studio, and `uap` CLI.
