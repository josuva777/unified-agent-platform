# Project Charter — Unified Agent Platform

## Vision
**One installation. One local control plane. One unified architecture. Many interchangeable capabilities. Complete user ownership.**

Unified Agent Platform is a permissive open-source (**Apache-2.0**), local-first, BYOK (Bring Your Own Key) AI Agent Platform that unifies:
1. Deterministic workflow automation (n8n/Dify style) with Explore → Freeze → Self-Heal compilation.
2. Persistent, auditable, Git-backed memory & Obsidian-compatible Second Brain (Hermes/Logseq style).
3. Multi-channel autonomous daemon execution (OpenClaw/Claude Duet style) without CVE exposure or quota drain.
4. Autonomous coding & repository awareness (Claude Code/Codex CLI/Aider/Pi style).
5. Elastic hardware adaptation from 4 GB RAM student laptops to 96 GB–256 GB workstations and Cloud GPU clusters.

## Non-Negotiable Principles (Locked from Source Blueprint)
1. **Zero Feature Dropping:** Every capability in `docs/source/Hybrid BYOK AI Agent Platform - Google Gemini.pdf` is tracked in `COMPLETE_FEATURE_REGISTRY.md` and scheduled across explicit, test-verified phases.
2. **Zero Fakes / Zero Placeholders:** Every shipped phase contains only 100% real, runnable, test-verified code.
3. **100% BYOK & Zero Lock-In:** Users connect their own keys (OpenRouter, OmniRouter, OpenAI, Anthropic, Gemini, DeepSeek, Groq, or local Ollama/vLLM). No mandatory cloud subscriptions.
4. **Universal Audience Fit:** Serves Everyday Users, Students/Researchers, Founders/Agencies, and Developers/Power Users.
5. **Strict Licensing Hygiene:** Clean-room permissive Apache-2.0 core. Zero AGPL/GPL contamination (e.g., `zerorouter` excluded).
6. **Hardware-Aware Low-RAM Core:** Idle footprint stays lightweight on 4 GB–8 GB laptops (`Safe Budget = Free RAM - 20% OS Buffer`) while unlocking full parallelism on high-RAM/GPU rigs.

## Target Personas
* **P1 — Everyday & Personal User:** Morning pulse brief, email/calendar triage, bill tracking, file conversion, voice/chat gateways.
* **P2 — Student, Researcher & Writer:** Source-grounded PDF/YouTube Q&A with citations, Obsidian-compatible vault, flashcards, mind-maps.
* **P3 — Founder, Agency & Business User:** Visual workflows, lead enrichment, invoice reconciliation, competitor watchers, Shadow Mode review.
* **P4 — Developer & Power User:** Terminal CLI, Tree-sitter AST codebase graph, Git worktree swarm racing, MCP Code Mode sandbox, diff staging.
