# Changelog

## [0.3.0] - Phase 3 Coding Powerhouse, Kanban/Sketch-to-Agent, Proactive Watchers & Everyday Suites
### Added
- **Zero-Token AST Codebase Graph & Anti-Bloat Guard (`src/uap/coding/ast_guard.py`):** Indexes Python/JS/TS/Rust symbols for $0.00 tokens, injects existing helpers pre-prompt (Shift-Left), and flags duplicate helper definitions in diffs.
- **Speculative Swarm Racing in Isolated Git Worktrees (`src/uap/coding/worktree_swarm.py`):** Runs Best-of-N candidate patches in real isolated Git worktrees with `UAP_MOCK_EXTERNAL_IO=1` guard and automatic worktree cleanup.
- **Autonomous Kanban Board, Ceremony Killer & Sketch-to-Agent Compiler (`src/uap/studio/kanban.py`):** Linear-style Kanban columns, Context-Switch Snapshots with 3-bullet resume briefs, Passive Tracker Standup/PR drafts, and visual Sketch-to-Workflow compilation.
- **Zero-Token Event Watchers, Morning Pulse & Pocket Gateway Bridge (`src/uap/proactive/watchers.py`):** Sub-millisecond local urgency classifier (Claude Duet fix), live Morning Pulse executive health digest, and Telegram/Slack/Discord/WhatsApp `/pulse`, `/approve`, `/reject` webhook handler.
- **Everyday Software Suites (`src/uap/suites/everyday.py`):** NotebookLM-style Strict Grounding Mode with exact `[file:line]` citations, SM-2 Anki Spaced-Repetition Flashcards, Reverse-API `cURL` Network Harvester, and zero-token local CSV Analytics.
- **Web Studio UI v0.3:** Added live Coding Powerhouse, Kanban & Sketchpad, Morning Pulse & Pocket Gateway, and Everyday Suites panels.

## [0.2.0] - Phase 2 Studio UI Overhaul, In-UI Key Manager, Multi-Agent Builder & Live Connectors + MCP
### Added
- Redesigned dark-glass Web Studio UI v0.2 with Adaptive Persona Switcher and interactive draggable Obsidian-style Knowledge Graph.
- In-UI Providers & API Keys Manager (`src/uap/router/provider_store.py`) with live `Test Connection` diagnostics.
- Custom Multi-Agent Builder & Shared Blackboard Teams (`src/uap/agents/studio_agents.py`).
- Universal Live Connectors Hub (`src/uap/connectors/hub.py`) for SQLite DBs, GitHub CI, Vercel, HTTP health, and local folders.
- Top 15 Verified 1-Click MCP Presets, SHA-256 Rug-Pull Lock, Zero-Token Tool Router, and A2A `/.well-known/agent-card.json`.

## [0.1.0] - Phase 1 Core Platform
### Added
- Core BYOK Router, Security Firewall (PII Airlock, Egress Leak Detector, Dual-Plane Taint, SHA-256 Hash-Locked Approvals, Shadow Mode), Git-backed Obsidian `.vault/` + SQLite FTS5, Explore -> Freeze -> Self-Heal Workflows + Step-N Replay, Hardware Governor, and CLI.
