"""Universal Live Connectors Hub — Databases, Hosting (Vercel/Servers), GitHub CI/CD, APIs & Local Folders."""

from __future__ import annotations

import ipaddress
import json
import re
import socket
import sqlite3
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import urlsplit

import httpx

from uap.core.storage import LocalDatabase, utc_now_iso
from uap.memory.vault import MemoryVault


READ_ONLY_SQL_RE = re.compile(r"^\s*(SELECT|PRAGMA|EXPLAIN)\b", re.IGNORECASE)
FORBIDDEN_SQL_RE = re.compile(
    r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|REPLACE|TRUNCATE|ATTACH|DETACH|VACUUM)\b",
    re.IGNORECASE,
)


def _pin_http_health_url(url: str) -> tuple[str, str, bytes]:
    parsed = urlsplit(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("HTTP health URLs must use http:// or https:// and include a hostname.")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError("HTTP health URLs must not contain embedded credentials.")
    try:
        port = parsed.port
    except ValueError as exc:
        raise ValueError("HTTP health URL has an invalid port.") from exc

    host = parsed.hostname.rstrip(".").encode("idna").decode("ascii").lower()
    if host == "localhost" or host.endswith((".localhost", ".local", ".internal", ".home.arpa")):
        raise ValueError("HTTP health URLs cannot target local or internal hostnames.")

    try:
        addresses = [ipaddress.ip_address(host)]
    except ValueError:
        if "." not in host:
            raise ValueError("HTTP health URLs must use a public hostname.")
        try:
            lookup_port = port or (443 if parsed.scheme == "https" else 80)
            addresses = [
                ipaddress.ip_address(result[4][0].split("%", 1)[0])
                for result in socket.getaddrinfo(host, lookup_port, type=socket.SOCK_STREAM)
            ]
        except (OSError, UnicodeError) as exc:
            raise ValueError("HTTP health URL hostname could not be safely resolved.") from exc
        except ValueError as exc:
            raise ValueError("HTTP health URL has an invalid port or hostname.") from exc

    if not addresses or any(not address.is_global for address in addresses):
        raise ValueError("HTTP health URLs cannot resolve to private, reserved, or local IP addresses.")

    address = addresses[0].compressed
    address_host = f"[{address}]" if ":" in address else address
    original_host = f"[{host}]" if ":" in host else host
    host_header = original_host + (f":{port}" if port else "")
    pinned_netloc = address_host + (f":{port}" if port else "")
    pinned_url = parsed._replace(netloc=pinned_netloc).geturl()
    return pinned_url, host_header, host.encode("ascii")


def _validate_http_health_url(url: str) -> str:
    _pin_http_health_url(url)
    return url


class ConnectorsHub:
    """
    Universal hub for connecting & monitoring live external resources:
    - sqlite_db: Live SQLite schema inspector & safe read-only SELECT query runner
    - github_repo: Live GitHub repository & GitHub Actions CI status monitor
    - vercel: Live Vercel project & deployment health monitor
    - http_health: Any frontend/backend server, API, or hosting endpoint health monitor
    - local_folder: Zero-migration Obsidian/local folder mount into .vault/
    """

    def __init__(
        self,
        db: LocalDatabase,
        vault: MemoryVault,
        transport: Optional[httpx.AsyncBaseTransport] = None,
    ) -> None:
        self.db = db
        self.vault = vault
        self.transport = transport

    def create_connector(
        self,
        kind: str,
        name: str,
        config: Dict[str, Any],
        category: str = "developer",
        secret_value: str = "",
    ) -> Dict[str, Any]:
        valid_kinds = {"sqlite_db", "github_repo", "vercel", "http_health", "local_folder"}
        if kind not in valid_kinds:
            raise ValueError(f"Unsupported connector kind '{kind}'. Supported: {sorted(valid_kinds)}")
        if kind == "http_health":
            _validate_http_health_url(str(config.get("url", "")).strip())

        cid = f"conn_{uuid.uuid4().hex[:10]}"
        now = utc_now_iso()
        self.db.execute(
            """
            INSERT INTO connectors
                (id, kind, name, category, config_json, secret_value, status, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, 'configured', ?, ?)
            """,
            (cid, kind, name.strip(), category, json.dumps(config), secret_value.strip(), now, now),
        )
        return self.get_connector(cid)  # type: ignore[return-value]

    def get_connector(self, connector_id: str, include_secret: bool = False) -> Optional[Dict[str, Any]]:
        row = self.db.query_one("SELECT * FROM connectors WHERE id = ?", (connector_id,))
        if not row:
            return None
        row["config"] = json.loads(row.pop("config_json"))
        row["last_result"] = json.loads(row["last_result_json"]) if row.get("last_result_json") else None
        secret = row.pop("secret_value", "")
        row["has_secret"] = bool(secret)
        if include_secret:
            row["_secret"] = secret
        return row

    def list_connectors(self) -> List[Dict[str, Any]]:
        rows = self.db.query_all("SELECT * FROM connectors ORDER BY created_at DESC")
        out = []
        for r in rows:
            r["config"] = json.loads(r.pop("config_json"))
            r["last_result"] = json.loads(r["last_result_json"]) if r.get("last_result_json") else None
            r["has_secret"] = bool(r.pop("secret_value", ""))
            out.append(r)
        return out

    def delete_connector(self, connector_id: str) -> Dict[str, Any]:
        self.db.execute("DELETE FROM connectors WHERE id = ?", (connector_id,))
        return {"deleted": connector_id}

    def _save_check(self, cid: str, status: str, result: Dict[str, Any]) -> Dict[str, Any]:
        now = utc_now_iso()
        self.db.execute(
            """
            UPDATE connectors
            SET status = ?, last_checked_at = ?, last_result_json = ?, updated_at = ?
            WHERE id = ?
            """,
            (status, now, json.dumps(result, default=str), now, cid),
        )
        return self.get_connector(cid)  # type: ignore[return-value]

    async def check_connector(self, connector_id: str) -> Dict[str, Any]:
        conn = self.get_connector(connector_id, include_secret=True)
        if not conn:
            raise KeyError(f"Connector '{connector_id}' not found")

        kind = conn["kind"]
        cfg = conn["config"]
        secret = conn.get("_secret", "")

        if kind == "sqlite_db":
            db_path = Path(str(cfg.get("path", ""))).expanduser().resolve()
            if not db_path.exists():
                return self._save_check(connector_id, "error", {"ok": False, "error": f"SQLite file not found: {db_path}"})
            try:
                uri = f"file:{db_path.as_posix()}?mode=ro"
                sc = sqlite3.connect(uri, uri=True)
                tables = [r[0] for r in sc.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
                counts = {}
                for t in tables[:30]:
                    try:
                        counts[t] = sc.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0]
                    except Exception:
                        counts[t] = -1
                sc.close()
                return self._save_check(
                    connector_id, "healthy", {"ok": True, "path": str(db_path), "tables": tables, "row_counts": counts}
                )
            except Exception as exc:
                return self._save_check(connector_id, "error", {"ok": False, "error": str(exc)})

        if kind == "local_folder":
            folder_path = str(cfg.get("path", ""))
            try:
                mounted = self.vault.mount_external_folder(folder_path, conn["name"])
                return self._save_check(connector_id, "healthy", {"ok": True, **mounted})
            except Exception as exc:
                return self._save_check(connector_id, "error", {"ok": False, "error": str(exc)})

        async with httpx.AsyncClient(timeout=15.0, transport=self.transport) as client:
            if kind == "github_repo":
                repo = str(cfg.get("repo", "")).strip()  # owner/name
                headers = {"Accept": "application/vnd.github+json", "User-Agent": "Unified-Agent-Platform"}
                if secret:
                    headers["Authorization"] = f"Bearer {secret}"
                try:
                    r_repo = await client.get(f"https://api.github.com/repos/{repo}", headers=headers)
                    r_runs = await client.get(f"https://api.github.com/repos/{repo}/actions/runs?per_page=3", headers=headers)
                    r_repo.raise_for_status()
                    repo_data = r_repo.json()
                    runs = r_runs.json().get("workflow_runs", []) if r_runs.status_code == 200 else []
                    latest_ci = [
                        {"name": x.get("name"), "status": x.get("status"), "conclusion": x.get("conclusion"), "sha": str(x.get("head_sha", ""))[:7]}
                        for x in runs[:3]
                    ]
                    return self._save_check(
                        connector_id,
                        "healthy",
                        {
                            "ok": True,
                            "repo": repo,
                            "stars": repo_data.get("stargazers_count", 0),
                            "open_issues": repo_data.get("open_issues_count", 0),
                            "default_branch": repo_data.get("default_branch", "main"),
                            "latest_ci_runs": latest_ci,
                        },
                    )
                except Exception as exc:
                    return self._save_check(connector_id, "error", {"ok": False, "error": str(exc)})

            if kind == "vercel":
                project_id = str(cfg.get("project_id", "")).strip()
                headers = {"Authorization": f"Bearer {secret}"} if secret else {}
                try:
                    resp = await client.get(
                        "https://api.vercel.com/v6/deployments",
                        params={"projectId": project_id, "limit": 3} if project_id else {"limit": 3},
                        headers=headers,
                    )
                    resp.raise_for_status()
                    deps = [
                        {"url": d.get("url"), "state": d.get("state"), "created": d.get("created")}
                        for d in resp.json().get("deployments", [])[:3]
                    ]
                    return self._save_check(connector_id, "healthy", {"ok": True, "deployments": deps})
                except Exception as exc:
                    return self._save_check(connector_id, "error", {"ok": False, "error": str(exc)})

            if kind == "http_health":
                url = str(cfg.get("url", "")).strip()
                pinned_url, host_header, sni_hostname = _pin_http_health_url(url)
                headers = {"Authorization": f"Bearer {secret}"} if secret else {}
                headers["Host"] = host_header
                try:
                    async with httpx.AsyncClient(
                        timeout=15.0,
                        transport=self.transport,
                        trust_env=False,
                    ) as health_client:
                        request = health_client.build_request(
                            "GET",
                            pinned_url,
                            headers=headers,
                            extensions={"sni_hostname": sni_hostname},
                        )
                        resp = await health_client.send(request, follow_redirects=False)
                    ok = resp.status_code < 400
                    return self._save_check(
                        connector_id,
                        "healthy" if ok else "degraded",
                        {"ok": ok, "url": url, "http_status": resp.status_code, "preview": resp.text[:200]},
                    )
                except Exception as exc:
                    return self._save_check(connector_id, "error", {"ok": False, "url": url, "error": str(exc)})

        return self._save_check(connector_id, "error", {"ok": False, "error": "Unsupported connector"})

    def query_sqlite_readonly(self, connector_id: str, sql: str, limit: int = 50) -> Dict[str, Any]:
        """Execute a strictly read-only SELECT/PRAGMA query against a connected SQLite database."""
        conn = self.get_connector(connector_id)
        if not conn or conn["kind"] != "sqlite_db":
            raise KeyError(f"SQLite connector '{connector_id}' not found")
        if not 1 <= limit <= 500:
            raise ValueError("Query limit must be between 1 and 500 rows.")
        if not READ_ONLY_SQL_RE.match(sql) or FORBIDDEN_SQL_RE.search(sql):
            raise PermissionError("Read-only guard: Only SELECT/PRAGMA/EXPLAIN queries are allowed here.")

        db_path = Path(str(conn["config"].get("path", ""))).expanduser().resolve()
        uri = f"file:{db_path.as_posix()}?mode=ro"
        sc = sqlite3.connect(uri, uri=True)
        sc.row_factory = sqlite3.Row
        try:
            rows = [dict(r) for r in sc.execute(sql).fetchmany(limit)]
            return {"connector_id": connector_id, "row_count": len(rows), "rows": rows}
        finally:
            sc.close()
