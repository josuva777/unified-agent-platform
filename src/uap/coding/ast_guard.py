"""Zero-Token AST Codebase Graph, Shift-Left Symbol Injection & Anti-Bloat Duplication Guard."""

from __future__ import annotations

import ast
import re
from pathlib import Path
from typing import Any, Dict, List


SKIP_DIRS = {".git", ".venv", "venv", "node_modules", "__pycache__", ".pytest_cache", "dist", "build"}
JS_TS_FUNC_RE = re.compile(r"^\s*(?:export\s+)?(?:async\s+)?(?:function\s+([A-Za-z_]\w*)\s*\(([^)]*)\)|class\s+([A-Za-z_]\w*))")
RUST_FUNC_RE = re.compile(r"^\s*(?:pub\s+)?(?:async\s+)?(?:fn\s+([A-Za-z_]\w*)\s*\(([^)]*)\)|struct\s+([A-Za-z_]\w*))")


def index_repository_ast(repo_path: str, max_files: int = 300) -> Dict[str, Any]:
    """
    Scan a local repository for $0.00 LLM tokens using Python AST + lightweight
    JS/TS/Rust signature extractors. Returns all discovered functions, classes, and file map.
    """
    root = Path(repo_path).expanduser().resolve()
    if not root.exists() or not root.is_dir():
        raise FileNotFoundError(f"Repository path not found: {root}")

    symbols: List[Dict[str, Any]] = []
    files_scanned = 0

    for path in root.rglob("*"):
        if files_scanned >= max_files:
            break
        if not path.is_file() or any(part in SKIP_DIRS for part in path.parts):
            continue
        ext = path.suffix.lower()
        if ext not in {".py", ".js", ".ts", ".tsx", ".rs"}:
            continue

        rel = path.relative_to(root).as_posix()
        files_scanned += 1
        try:
            source = path.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue

        if ext == ".py":
            try:
                tree = ast.parse(source, filename=rel)
            except SyntaxError:
                continue
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    args = [a.arg for a in node.args.args]
                    symbols.append(
                        {
                            "name": node.name,
                            "kind": "async_function" if isinstance(node, ast.AsyncFunctionDef) else "function",
                            "file": rel,
                            "line": node.lineno,
                            "signature": f"def {node.name}({', '.join(args)})",
                        }
                    )
                elif isinstance(node, ast.ClassDef):
                    symbols.append(
                        {
                            "name": node.name,
                            "kind": "class",
                            "file": rel,
                            "line": node.lineno,
                            "signature": f"class {node.name}",
                        }
                    )
        else:
            regex = RUST_FUNC_RE if ext == ".rs" else JS_TS_FUNC_RE
            for lineno, line in enumerate(source.splitlines(), start=1):
                m = regex.match(line)
                if m:
                    name = m.group(1) or m.group(3)
                    params = (m.group(2) or "").strip()
                    kind = "class_or_struct" if m.group(3) else "function"
                    symbols.append(
                        {
                            "name": name,
                            "kind": kind,
                            "file": rel,
                            "line": lineno,
                            "signature": f"{name}({params})" if kind == "function" else f"type {name}",
                        }
                    )

    return {
        "repo_path": str(root),
        "files_scanned": files_scanned,
        "symbol_count": len(symbols),
        "tokens_used": 0,
        "symbols": symbols,
    }


def build_shift_left_symbol_prompt(repo_path: str, task_description: str, top_k: int = 8) -> Dict[str, Any]:
    """
    Shift-Left Pre-Prompt Symbol Injection (Anti-Bloat Guard):
    Finds existing local helpers matching the user's task BEFORE the LLM writes code,
    so the agent reuses existing functions instead of generating 400 lines of duplicate boilerplate.
    """
    index = index_repository_ast(repo_path)
    query_tokens = set(re.findall(r"[a-z0-9]+", task_description.lower()))
    scored = []
    for sym in index["symbols"]:
        sym_tokens = set(re.findall(r"[a-z0-9]+", f"{sym['name']} {sym['file']}".lower()))
        # Also split snake_case / camelCase parts
        parts = set(re.findall(r"[a-z]+", re.sub(r"([A-Z])", r"_\1", sym["name"]).lower()))
        score = len(query_tokens & (sym_tokens | parts))
        if score > 0:
            scored.append((score, sym))
    scored.sort(key=lambda x: x[0], reverse=True)
    matched = [s for _, s in scored[:top_k]]
    injection_lines = [
        f"- {s['file']}:{s['line']} -> `{s['signature']}`" for s in matched
    ]
    prompt_block = (
        "Existing codebase helpers (REUSE THESE instead of re-implementing):\n" + "\n".join(injection_lines)
        if injection_lines
        else "No overlapping existing helpers detected."
    )
    return {
        "matched_count": len(matched),
        "matched_symbols": matched,
        "prompt_injection": prompt_block,
    }


def check_diff_for_duplication(repo_path: str, proposed_code: str) -> Dict[str, Any]:
    """
    Anti-Bloat AST Duplication Gate:
    Inspects proposed Python code for function/class definitions that duplicate
    existing helpers already present in the repository.
    """
    index = index_repository_ast(repo_path)
    existing_by_name: Dict[str, List[Dict[str, Any]]] = {}
    for sym in index["symbols"]:
        existing_by_name.setdefault(sym["name"].lower(), []).append(sym)

    proposed_names: List[str] = []
    try:
        tree = ast.parse(proposed_code)
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                proposed_names.append(node.name)
    except SyntaxError:
        proposed_names = re.findall(r"\b(?:def|function|fn|class)\s+([A-Za-z_]\w*)", proposed_code)

    duplicates = []
    for name in proposed_names:
        hits = existing_by_name.get(name.lower())
        if hits:
            duplicates.append({"proposed_symbol": name, "existing_locations": hits[:3]})

    return {
        "approved": len(duplicates) == 0,
        "duplicate_count": len(duplicates),
        "duplicates": duplicates,
        "recommendation": (
            "Diff is clean (no duplicate helpers)."
            if not duplicates
            else "Anti-Bloat Guard rejected diff: reuse the existing repository helper(s) listed above."
        ),
    }
