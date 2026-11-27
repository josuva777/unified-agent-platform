# Changelog

## [0.2.0] - Phase 2 Studio UI Overhaul, In-UI Key Manager, Multi-Agent Builder & Live Connectors + MCP
### Added
- **Top-Notch Redesigned Web Studio UI (`src/uap/studio/index.html`):** Modern dark-glass Linear/Obsidian interface with Adaptive Persona Switcher (Developer / Founder / Student / Everyday), real interactive draggable HTML5 `<canvas>` Obsidian-style Knowledge Graph with live note viewer, formatted Chat thread UI, and interactive cards.
- **In-UI Providers & API Keys Manager (`src/uap/router/provider_store.py`):** Configure OpenRouter, OmniRouter, Free LLM APIs, Gemini, OpenAI, Anthropic, DeepSeek, Groq, Ollama, or custom OpenAI-compatible Base URLs and keys right inside Studio with live `Test Connection` diagnostics (no manual `.env` editing required).
- **Custom Multi-Agent Builder & Shared Blackboard Teams (`src/uap/agents/studio_agents.py`):** Create custom specialized agents and run coordinated multi-agent teams communicating over a typed SQLite Shared Blackboard.
- **Universal Live Connectors Hub (`src/uap/connectors/hub.py`):** Connect and monitor live SQLite databases (schema + read-only `SELECT` query guard), GitHub repos & Actions CI, Vercel deployments, HTTP server health checks, and local Obsidian/app folders.
- **MCP Engine & A2A Agent Card (`src/uap/protocols/mcp.py`):** Top 15 Verified 1-Click MCP Presets, SHA-256 Rug-Pull schema hash locking, prompt-injection description sanitizer, Zero-Token Dynamic MCP Tool Router, and `/.well-known/agent-card.json` A2A manifest.
- **Windows Launch Polish (`src/uap/__main__.py`):** Supports `python -m uap serve` cleanly under Windows Smart App Control.

## [0.1.0] - Phase 1 Core Platform
### Added
- Complete Phase 0 zero-drop planning package and traceable feature registry (`docs/planning/`).
- Smart BYOK Router supporting OpenRouter, OmniRouter, OpenAI, Anthropic, Gemini, DeepSeek, Groq, and Ollama with multi-key failover, deterministic cache-prefix alignment, and hard USD budget circuit breakers.
- Security Firewall: local PII/secret airlock, egress-only secret leak detector, dual-plane taint tracker, SHA-256 hash-locked approvals, and Shadow Mode inbox.
- Dual-hemisphere Obsidian-compatible `.vault/` with automatic Git commits, 1-click rollback, bi-temporal scope tagging, SQLite WAL + FTS5 search, `[[wikilink]]` knowledge graph, and universal folder mounting.
- Explore -> Freeze -> Self-Heal deterministic workflow engine with semantic output assertions and step-N replay time-machine.
- Real-time Hardware Governor (`Safe Budget = Free RAM - 20% OS Buffer` + manual cap override) with cross-platform Linux/macOS/Windows RSS telemetry.
- Live Web Studio UI (`localhost:8420`), Terminal CLI (`uap`), GitHub Actions CI, Docker config, and automated `pytest` verification suite.
