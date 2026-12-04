from __future__ import annotations

import json
import re
import socket
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
import httpx

from uap.api.server import create_app
from uap.core.config import Settings
from uap.router.provider_store import redact_provider_error, validate_provider_base_url


def _client(tmp_path: Path, *, host: str = "127.0.0.1", api_token: str = "") -> TestClient:
    settings = Settings(
        host=host,
        api_token=api_token,
        data_dir=tmp_path / "data",
        vault_dir=tmp_path / "vault",
        providers={},
    )
    return TestClient(create_app(settings=settings), client=("192.0.2.10", 12345))


def test_remote_control_plane_requires_bearer_token(tmp_path: Path) -> None:
    client = _client(tmp_path, host="0.0.0.0", api_token="a" * 40)

    assert client.get("/api/health").status_code == 200
    assert client.get("/api/hardware").status_code == 401
    assert client.post("/api/coding/swarm-race", json={}).status_code == 401
    assert client.get("/api/hardware", headers={"Authorization": "Bearer wrong"}).status_code == 401
    assert client.get("/api/hardware", headers={"Authorization": "Bearer " + "a" * 40}).status_code == 200


def test_unconfigured_remote_control_plane_is_blocked(tmp_path: Path) -> None:
    client = _client(tmp_path, host="0.0.0.0")

    assert client.get("/api/hardware").status_code == 403
    assert client.post("/api/coding/swarm-race", json={}).status_code == 403
    local_client = _client(tmp_path / "local")
    assert local_client.post(
        "/api/coding/swarm-race",
        json={"repo_path": ".", "candidates": [{"file_edits": {}}], "test_command": ["pytest"]},
    ).status_code == 403


def test_provider_base_url_validation_and_error_redaction() -> None:
    assert validate_provider_base_url("http://127.0.0.1:11434/v1/") == "http://127.0.0.1:11434/v1"
    assert validate_provider_base_url("http://localhost:11434/v1") == "http://localhost:11434/v1"
    assert validate_provider_base_url("https://provider.example/v1") == "https://provider.example/v1"

    for url in (
        "http://provider.example/v1",
        "http://192.168.1.10/v1",
        "ftp://provider.example/v1",
        "https://user:pass@provider.example/v1",
        "https://provider.example/v1?key=secret",
    ):
        try:
            validate_provider_base_url(url)
        except ValueError:
            pass
        else:
            raise AssertionError(f"Unsafe provider URL was accepted: {url}")

    secret = "key+/value"
    encoded_secret = "key%2B%2Fvalue"
    error = redact_provider_error(f"request failed?key={encoded_secret} ({secret})", [secret])
    assert secret not in error
    assert encoded_secret not in error
    assert error.count("[REDACTED]") == 2


def test_http_health_connector_rejects_private_and_unsafe_urls(tmp_path: Path) -> None:
    client = TestClient(
        create_app(
            settings=Settings(
                data_dir=tmp_path / "data",
                vault_dir=tmp_path / "vault",
                providers={},
            )
        )
    )
    for url in (
        "http://127.0.0.1/admin",
        "http://[::1]/admin",
        "http://localhost/admin",
        "http://user:pass@example.com/health",
        "file:///etc/passwd",
    ):
        response = client.post(
            "/api/connectors",
            json={"kind": "http_health", "name": "unsafe", "config": {"url": url}},
        )
        assert response.status_code == 400

    private_dns_result = (
        socket.AF_INET,
        socket.SOCK_STREAM,
        6,
        "",
        ("127.0.0.1", 443),
    )
    with patch("uap.connectors.hub.socket.getaddrinfo", return_value=[private_dns_result]):
        response = client.post(
            "/api/connectors",
            json={
                "kind": "http_health",
                "name": "rebinding",
                "config": {"url": "https://rebind.example/health"},
            },
        )
    assert response.status_code == 400


def test_http_health_connector_does_not_follow_redirects(tmp_path: Path) -> None:
    requested_urls: list[str] = []

    def redirect_to_local(request: httpx.Request) -> httpx.Response:
        requested_urls.append(str(request.url))
        return httpx.Response(302, headers={"Location": "http://127.0.0.1/admin"})

    client = TestClient(
        create_app(
            settings=Settings(
                data_dir=tmp_path / "data",
                vault_dir=tmp_path / "vault",
                providers={},
            ),
            transport=httpx.MockTransport(redirect_to_local),
        )
    )
    connector = client.post(
        "/api/connectors",
        json={"kind": "http_health", "name": "redirect", "config": {"url": "https://1.1.1.1/health"}},
    ).json()

    result = client.post(f"/api/connectors/{connector['id']}/check").json()

    assert result["last_result"]["http_status"] == 302
    assert requested_urls == ["https://1.1.1.1/health"]


def test_http_health_connector_pins_resolved_ip(tmp_path: Path) -> None:
    requests: list[tuple[str, str, bytes]] = []

    def respond(request: httpx.Request) -> httpx.Response:
        requests.append(
            (
                str(request.url),
                request.headers["host"],
                request.extensions["sni_hostname"],
            )
        )
        return httpx.Response(200)

    client = TestClient(
        create_app(
            settings=Settings(
                data_dir=tmp_path / "data",
                vault_dir=tmp_path / "vault",
                providers={},
            ),
            transport=httpx.MockTransport(respond),
        )
    )
    public_dns_result = (
        socket.AF_INET,
        socket.SOCK_STREAM,
        6,
        "",
        ("93.184.216.34", 443),
    )
    with patch("uap.connectors.hub.socket.getaddrinfo", return_value=[public_dns_result]):
        connector = client.post(
            "/api/connectors",
            json={
                "kind": "http_health",
                "name": "pinned",
                "config": {"url": "https://health.example.com/health"},
            },
        ).json()
        result = client.post(f"/api/connectors/{connector['id']}/check")

    assert result.status_code == 200
    assert requests == [
        ("https://93.184.216.34/health", "health.example.com", b"health.example.com")
    ]


def test_studio_uses_restrictive_content_security_policy(tmp_path: Path) -> None:
    client = TestClient(
        create_app(
            settings=Settings(
                data_dir=tmp_path / "data",
                vault_dir=tmp_path / "vault",
                providers={},
            )
        )
    )
    response = client.get("/")
    csp = response.headers["content-security-policy"]
    script_policy = csp.split("script-src ", 1)[1].split(";", 1)[0]
    script_sources = re.findall(r'<script\b[^>]*\bsrc="([^"]+)"', response.text)
    style_sources = re.findall(r'<link\b[^>]*\bhref="([^"]+\.css)"', response.text)
    tauri_config = json.loads(
        (Path(__file__).parents[1] / "desktop" / "tauri" / "tauri.conf.json").read_text(encoding="utf-8")
    )

    assert response.status_code == 200
    assert "'unsafe-inline'" not in script_policy
    assert script_policy == "'self'"
    assert script_sources and style_sources
    for source in script_sources + style_sources:
        asset_path = "/" + source.removeprefix("./").lstrip("/")
        assert client.get(asset_path).status_code == 200
    assert "script-src 'self'" in csp
    assert "script-src 'self'" in tauri_config["app"]["security"]["csp"]
    assert not re.search(r"\son[a-z]+\s*=", response.text, re.IGNORECASE)
