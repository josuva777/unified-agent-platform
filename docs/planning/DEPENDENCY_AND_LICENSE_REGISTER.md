# Dependency & License Register

Unified Agent Platform core is licensed under **Apache-2.0** (clean-room permissive).

## Phase 1 Runtime Dependencies (Verified Permissive)
| Package | Purpose | License | Status |
| --- | --- | --- | --- |
| Python 3.10+ stdlib (`sqlite3`, `hashlib`, `subprocess`, `ast`, `re`, `json`) | Embedded WAL/FTS5 storage, SHA-256 hashing, Git integration, AST validation | PSF-2.0 | Active |
| `fastapi` | Local HTTP API & control plane | MIT | Active |
| `uvicorn` | ASGI server | BSD-3-Clause | Active |
| `httpx` | Async BYOK HTTP router with native TLS (no `curl` shell-out) | BSD-3-Clause | Active |
| `pydantic` | Strict schema validation & structured contracts | MIT | Active |
| `pytest` (dev) | Automated test verification | MIT | Active |

## Explicit License Exclusions (Hard Guardrails)
* **`zeroclaw-labs/zerorouter`** — **GNU AGPL v3.0** — Strictly excluded from core.
* **`ThinkOffApp/ClawWatch`** — **GNU AGPL v3.0** — Strictly excluded from core.
* **Obsidian** — **Proprietary / Closed-Source** — Never copied or bundled; we implement a clean-room open-source Markdown vault that stays 100% file-format compatible.
* **Fair-code / Source-Available engines (e.g., n8n source)** — Never copied; clean-room deterministic DAG engine implemented under Apache-2.0.
