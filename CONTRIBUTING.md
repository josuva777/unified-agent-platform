# Contributing to Unified Agent Platform

Thank you for contributing! This project follows a strict **zero-fake, zero-placeholder, test-verified** engineering standard.

## Rules for Contributors
1. **Permissive Licensing Only:** All contributions are licensed under Apache-2.0. Never copy code from AGPL, GPL, or closed-source projects (for example, do not import AGPL components such as `zerorouter`).
2. **No Dead UI or Stubbed Features:** Every API endpoint, CLI command, and UI control must be backed by real, tested execution logic.
3. **Tests Required:** Run `pytest -v` before opening a pull request. Every bug fix must include a regression test.
4. **Low-RAM Discipline:** Keep idle core memory usage lightweight so 4 GB–8 GB machines remain responsive.

## Development Setup
```bash
cd frontend
npm ci
npm run build
cd ..
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
pytest -v
```

For frontend work, leave `uap serve` running in one terminal and start
`npm --prefix frontend run dev` in another. Vite serves the React/TypeScript
Studio and proxies API requests to the local FastAPI server.
