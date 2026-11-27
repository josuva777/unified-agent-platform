# Complete Traceable Feature Registry (Zero-Drop Master Index)

Every capability from `docs/source/Hybrid BYOK AI Agent Platform - Google Gemini.pdf` (68 pages), the ChatGPT architecture sessions, and owner feature expansions is registered here with a unique ID, source reference, target phase, and current verified status.

Status Legend: `implemented+tested` (live in current codebase with passing `pytest` proof) | `planned` (scheduled in upcoming phase; never faked in UI).

| Feature ID | Capability | Source Ref | Personas | Phase | Status |
| --- | --- | --- | --- | --- | --- |
| UAP-001 | Smart BYOK Multi-Provider Router (OpenRouter, OmniRouter, OpenAI, Anthropic, Gemini, DeepSeek, Groq, Ollama) | PDF pp. 1, 5, 9, 18, 49 | All | Phase 1 | `implemented+tested` |
| UAP-002 | Multi-Key Quota-Pool & Automatic 429/5xx Failover Shield | PDF pp. 17–18, 49 | All | Phase 1 | `implemented+tested` |
| UAP-003 | Deterministic Cache-Prefix Aligner (75%+ Prompt Caching Optimization) | PDF pp. 26, 28 | All | Phase 1 | `implemented+tested` |
| UAP-004 | Hard USD Budget Circuit Breaker & Exact Token/Penny Telemetry Ledger | PDF pp. 3, 9, 11, 28 | All | Phase 1 | `implemented+tested` |
| UAP-005 | Local-First PII & Secret Airlock (Deterministic Scrub + Local Restore) | PDF pp. 27, 28 | All | Phase 1 | `implemented+tested` |
| UAP-006 | Egress-Only Secret Leak Detector (IronClaw Issue #6676 Guardrail) | ChatGPT Turn 1; PDF p. 51 | P4, P3 | Phase 1 | `implemented+tested` |
| UAP-007 | Dual-Plane Adaptive Taint-Tracking (`USER_DIRECT` vs `EXTERNAL_UNTRUSTED`) | PDF pp. 10, 23 | All | Phase 1 | `implemented+tested` |
| UAP-008 | SHA-256 Hash-Locked Approval Gates (Anti-Payload-Swapping, CVE-2026-29607 Fix) | PDF pp. 10, 19 | All | Phase 1 | `implemented+tested` |
| UAP-009 | Shadow Mode Dry-Run Simulator & Visual Shadow Inbox | PDF p. 26 | P3, P4, P1 | Phase 1 | `implemented+tested` |
| UAP-010 | Dual-Hemisphere Obsidian-Compatible `.vault/` (`human/` read-only vs `agent/inbox/`) | PDF pp. 32, 42 | All | Phase 1 | `implemented+tested` |
| UAP-011 | Git-Backed Memory (`MEMORY.md`, `USER.md`, `SOUL.md`) + 1-Click Rollback | PDF pp. 3, 6, 11, 17 | All | Phase 1 | `implemented+tested` |
| UAP-012 | Bi-Temporal Memory Metadata (`valid_from`, `superseded_by`, Ephemeral/Project/Global Scope) | PDF pp. 17, 24 | All | Phase 1 | `implemented+tested` |
| UAP-013 | Embedded SQLite WAL + FTS5 Full-Text Search + `[[wikilink]]` Knowledge Graph | PDF pp. 19, 32, 34, 45 | All | Phase 1 | `implemented+tested` |
| UAP-014 | Zero-Migration Universal Folder Mount (Link Existing Vault/Folder In-Place) | PDF p. 42 | All | Phase 1 | `implemented+tested` |
| UAP-015 | Explore → Freeze → Self-Heal Workflow Engine ($0.00 Compiled Nodes + Semantic Assertions) | PDF pp. 2–3, 10, 22–23 | P3, P4, P1 | Phase 1 | `implemented+tested` |
| UAP-016 | Built-In Step-by-Step Replay Time-Machine (Replay from Step N) | PDF p. 11 | P4, P3 | Phase 1 | `implemented+tested` |
| UAP-017 | Real-Time Hardware Governor (`Safe Budget = Free RAM - 20% OS Buffer` + Manual Sliders + Windows/Linux/macOS RSS) | PDF pp. 52–54, 66 | All | Phase 1 | `implemented+tested` |
| UAP-018 | Top-Notch Redesigned Web Studio UI v0.2 (Interactive Draggable Obsidian-Style Knowledge Graph, Real Chat UI, Adaptive Persona Switcher) + `python -m uap` CLI | PDF pp. 10, 32, 37, 42–43 | All | Phase 2 | `implemented+tested` |
| UAP-038 | In-UI Providers & API Keys Manager (OpenRouter, OmniRouter, Free LLM APIs, Custom Base URLs + Live Test Connection, Zero `.env` Editing) | Owner Expansion (Phase 2) | All | Phase 2 | `implemented+tested` |
| UAP-039 | Custom Multi-Agent Builder & Shared Blackboard Multi-Agent Teams (Create & Run Specialized Agents inside Studio) | Owner Expansion; PDF p. 22 | All | Phase 2 | `implemented+tested` |
| UAP-040 | Universal Live Connectors Hub (Live SQLite DB Schema & Safe Read-Only SQL, GitHub CI/CD, Vercel Hosting, HTTP Health, Local Folder Mount) | Owner Expansion (Phase 2) | P4, P3, All | Phase 2 | `implemented+tested` |
| UAP-019 | 5-Protocol Agentic Web Stack (MCP Registry + A2A `/.well-known/agent-card.json` live in Phase 2; WebMCP/AG-UI/`AGENTS.md` sync in Phase 3) | PDF pp. 16, 38–40, 65 | P4, P3 | Phase 2–3 | `implemented+tested` (MCP+A2A) |
| UAP-020 | MCP Supply-Chain Security (Tool Description Prompt-Injection Sanitizer, SHA-256 Rug-Pull Schema Lock, Zero-Token Dynamic MCP Tool Router) | PDF pp. 35–36, 39–40 | P4, P3 | Phase 2 | `implemented+tested` |
| UAP-022 | Top 15 Verified 1-Click MCP Presets (Context7, AgentMail, Lightpanda/CDP, Crawl4AI/Exa, Graphify, GitHub, Supabase/Postgres, Obsidian/Notion, Linear/Jira/Slack, Workspace/M365, Stripe, Shopify, Cloudflare, Figma, PubMed/ArXiv) | PDF pp. 35, 65–66 | All | Phase 2 | `implemented+tested` |
| UAP-021 | QuickJS WASM / WASI Micro-Sandbox + AST Pre-Execution Policy Gate + Checkpoint Pause + `vfs://` Binary Handles | PDF pp. 38–40, 46, 63 | P4, P3 | Phase 3 | `planned` |
| UAP-023 | Ultra-Light AI Browser Stack (Lightpanda Zig / Playwright CDP + Network-First Interception + Reverse-API Harvester) | PDF pp. 21, 26–27, 34, 63 | P3, P4, P2 | Phase 3 | `planned` |
| UAP-024 | Pocket Gateways (Telegram, WhatsApp, Discord, Slack) + 1-Tap Mobile Approve/Reject | PDF pp. 3, 10, 19 | P1, P3 | Phase 3 | `planned` |
| UAP-025 | Zero-Token Event Watchers + Tiny Local Urgency Classifier + "Morning Pulse" Executive Brief (Claude Duet Fix) | PDF pp. 40–41 | P1, P3 | Phase 3 | `planned` |
| UAP-026 | Tree-Sitter Zero-Token AST Codebase Graph + Pre-Prompt Symbol Injection (Anti-Bloat Guard) | PDF pp. 7, 16, 25, 64 | P4 | Phase 3 | `planned` |
| UAP-027 | OverlayFS Scratch Workspaces + Shadow-Branch Diff Viewer + Atomic Git Commits | PDF pp. 6, 12, 20 | P4 | Phase 3 | `planned` |
| UAP-028 | Speculative Swarm Racing (Best-of-N in Isolated Git Worktrees + Mocked I/O Multiplexer) | PDF pp. 16–17, 23–24 | P4, P3 | Phase 3 | `planned` |
| UAP-029 | Visual Sketch-to-Agent Canvas (Excalidraw/tldraw + React Flow Node Graph) | PDF pp. 32, 62 | P3, P2, P4 | Phase 3 | `planned` |
| UAP-030 | Autonomous Linear-Style Kanban Board + Ceremony Killer (Context-Switch Snapshots & Passive Tracker Sync) | PDF pp. 17, 33, 62 | P3, P4 | Phase 3 | `planned` |
| UAP-031 | 10 Everyday Software Suites (Strict Grounding NotebookLM Mode, Local Audio Transcription, Anki Flashcards, DuckDB/FFmpeg/Pandoc File Swiss-Army Knife, API Studio, Local Secret Vaults) | PDF pp. 33–34, 46–47, 64–65 | All | Phase 3 | `planned` |
| UAP-032 | 500+ Compressed Built-In Tool Catalog (`<8 MB` on disk, 0 MB idle RAM) + 300+ Verified Skills + 9 Profession Suites + Intent-to-Pack Auto-Assembler | PDF pp. 46–48, 54–55, 62 | All | Phase 4 | `planned` |
| UAP-033 | Tauri v2 Cross-Platform Desktop Shell (`Alt+Space` Omni-Bar + Hotkey Drop-Zone Halo) + Rust/Zig Native Core Migration | PDF pp. 33, 45, 49, 51, 61 | All | Phase 4 | `planned` |
| UAP-034 | Ghost-Hands Live WebRTC CAPTCHA/2FA Handoff + Encrypted Cookie Hibernation | PDF pp. 17, 24 | P3, P1, P4 | Phase 4 | `planned` |
| UAP-035 | Offline "Airplane / Exam-Prep" Resilience Mode (Durable SQLite Outbox + Task Partitioning) + `.agentpack` Portable Export + `uap test` Regression Suite | PDF pp. 27–28, 49–50 | All | Phase 4 | `planned` |
| UAP-036 | Advanced/Futuristic Capabilities: Spatial Desktop Telepathy (OS Accessibility Pipes), Exo-Cluster P2P GPU Fusion, Universal Cross-App Time-Machine Slider, Sleep-Shift Digital Twin, Instant Micro-App Synthesizer, Live 60fps Multimodal Co-Pilot, Air-Gapped Vault Capsule, Community Skill Immunizer | PDF pp. 50, 56–58, 66–67 | All | Phase 5 | `planned` |
| UAP-037 | Optional Remote Compute Manager (Kaggle GPU/REA Batch Adapter, GitHub Codespaces, RunPod/Modal Cloud GPU Bursting) | ChatGPT Turns 19–24; PDF p. 54 | P4, P2 | Phase 5 | `planned` |
