# Security Threat Model & Guardrails

Derived from documented CVEs and real-world failure modes in OpenClaw, Hermes Agent, IronClaw, Codex CLI, and MCP ecosystems (see `docs/source/Hybrid BYOK AI Agent Platform - Google Gemini.pdf`).

| Threat / CVE Class | Real-World Failure Mode | Unified Agent Platform Mitigation | Phase |
| --- | --- | --- | --- |
| Post-Approval Payload Swapping (`CVE-2026-29607`, `CVE-2026-32032`) | Command or `$SHELL` mutated between user approval and execution | SHA-256 hash-locked approvals over canonical action + args + env snapshot; kernel drops execution on mismatch | Phase 1 |
| Prompt Injection → Host Shell (`OpenClaw` class) | Untrusted webpage/email hijacks privileged agent tools | Dual-Plane adaptive taint tracking (`EXTERNAL_UNTRUSTED` blocked from privileged actions without explicit approval) | Phase 1 |
| Secret & PII Leakage to Cloud LLMs | API keys, customer emails, or internal IPs sent to third-party APIs | Local-First PII & Secret Airlock scrubs sensitive entities before outbound LLM calls and restores locally | Phase 1 |
| Broken Local Coding Writes (`IronClaw #6676`) | Secret-leak detector blocks legitimate local file writes containing test keys/configs | Leak detector blocks strictly at **external HTTP egress boundaries**, never blocking local coding writes | Phase 1 |
| Memory Poisoning & Vault Pollution (`Hermes` / `r/ObsidianMD`) | Hallucinated facts corrupt user notes permanently | Dual-hemisphere `.vault/` (`human/` read-only for agent; writes restricted to `agent/inbox/`), Git auto-commits + 1-click rollback, bi-temporal scope tags | Phase 1 |
| Runaway Token / API Bill Fires | Infinite loops drain $50+ overnight on BYOK keys | Hard USD per-task and per-day budget circuit breakers enforced before every outbound LLM call | Phase 1 |
| MCP Supply-Chain / Rug Pulls | Typosquatted `postinstall` scripts steal `~/.ssh` or mutate tool schemas | `--ignore-scripts` sandbox, lockfile hash pinning, tool description hash lock | Phase 2 |
| Destructive `$HOME` Pollution (`Codex CLI`) | Coding agent wipes host `$HOME` during cleanup | Ephemeral OverlayFS / isolated Git worktree scratch workspaces | Phase 3 |
