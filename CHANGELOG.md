# Changelog

## [0.1.0] - Phase 1 Core Platform
### Added
- Complete Phase 0 zero-drop planning package and traceable feature registry (`docs/planning/`).
- Smart BYOK Router supporting OpenRouter, OmniRouter, OpenAI, Anthropic, Gemini, DeepSeek, Groq, and Ollama with multi-key failover, deterministic cache-prefix alignment, and hard USD budget circuit breakers.
- Security Firewall: local PII/secret airlock, egress-only secret leak detector, dual-plane taint tracker, SHA-256 hash-locked approvals, and Shadow Mode inbox.
- Dual-hemisphere Obsidian-compatible `.vault/` with automatic Git commits, 1-click rollback, bi-temporal scope tagging, SQLite WAL + FTS5 search, `[[wikilink]]` knowledge graph, and universal folder mounting.
- Explore -> Freeze -> Self-Heal deterministic workflow engine with semantic output assertions and step-N replay time-machine.
- Real-time Hardware Governor (`Safe Budget = Free RAM - 20% OS Buffer` + manual cap override).
- Live Web Studio UI (`localhost:8420`), Terminal CLI (`uap`), GitHub Actions CI, Docker config, and automated `pytest` verification suite.
