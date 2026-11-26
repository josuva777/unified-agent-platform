"""Local-First PII Airlock, Egress-Only Secret Leak Detector, and Dual-Plane Taint Tracking."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Dict, List, Tuple


class EgressLeakBlockedError(RuntimeError):
    """Raised when an outbound HTTP request would leak raw secrets/keys."""


TAINT_USER_DIRECT = "USER_DIRECT"
TAINT_EXTERNAL_UNTRUSTED = "EXTERNAL_UNTRUSTED"


_PII_PATTERNS: List[Tuple[str, re.Pattern[str]]] = [
    ("API_KEY", re.compile(r"\b(?:sk-or-v1-[A-Za-z0-9_-]{16,}|sk-[A-Za-z0-9_-]{20,}|AIza[0-9A-Za-z_-]{30,}|ghp_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16})\b")),
    ("JWT", re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b")),
    ("EMAIL", re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")),
    ("SSN", re.compile(r"\b\d{3}-\d{2}-\d{4}\b")),
    ("PHONE", re.compile(r"\b(?:\+\d{1,3}[-.\s]?)?(?:\(?\d{3}\)?[-.\s]?)\d{3}[-.\s]?\d{4}\b")),
    ("INTERNAL_IP", re.compile(r"\b(?:10\.\d{1,3}\.\d{1,3}\.\d{1,3}|192\.168\.\d{1,3}\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3})\b")),
]

_SECRET_EGRESS_PATTERNS: List[Tuple[str, re.Pattern[str]]] = [
    ("OPENAI_OR_OPENROUTER_KEY", re.compile(r"\b(?:sk-or-v1-[A-Za-z0-9_-]{16,}|sk-[A-Za-z0-9_-]{20,})\b")),
    ("GEMINI_API_KEY", re.compile(r"\bAIza[0-9A-Za-z_-]{30,}\b")),
    ("GITHUB_PAT", re.compile(r"\b(?:ghp|gho|ghu|ghs)_[A-Za-z0-9]{20,}\b")),
    ("AWS_ACCESS_KEY", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("PRIVATE_KEY_BLOCK", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")),
]


@dataclass
class AirlockSession:
    """Holds deterministic token->secret mappings for a single request/response cycle."""

    forward_map: Dict[str, str] = field(default_factory=dict)
    reverse_map: Dict[str, str] = field(default_factory=dict)
    counters: Dict[str, int] = field(default_factory=dict)

    def scrub(self, text: str) -> str:
        """Replace PII/secrets with deterministic placeholders like [EMAIL_1]."""
        result = text
        for label, pattern in _PII_PATTERNS:
            def _replace(match: re.Match[str], lbl: str = label) -> str:
                raw = match.group(0)
                if raw in self.forward_map:
                    return self.forward_map[raw]
                idx = self.counters.get(lbl, 0) + 1
                self.counters[lbl] = idx
                token = f"[{lbl}_{idx}]"
                self.forward_map[raw] = token
                self.reverse_map[token] = raw
                return token

            result = pattern.sub(_replace, result)
        return result

    def restore(self, text: str) -> str:
        """Restore original local values after cloud LLM returns placeholders."""
        result = text
        for token, raw in self.reverse_map.items():
            result = result.replace(token, raw)
        return result

    @property
    def redacted_count(self) -> int:
        return len(self.reverse_map)


def scan_egress_for_secrets(payload_text: str) -> List[str]:
    """
    Scan an outbound HTTP payload for raw secrets/keys.
    Per IronClaw Issue #6676 guardrail, this gate is enforced strictly at
    external HTTP egress boundaries — NEVER on local file writes.
    """
    findings: List[str] = []
    for name, pattern in _SECRET_EGRESS_PATTERNS:
        if pattern.search(payload_text):
            findings.append(name)
    return findings


def assert_egress_safe(payload_text: str) -> None:
    findings = scan_egress_for_secrets(payload_text)
    if findings:
        raise EgressLeakBlockedError(
            f"Outbound HTTP egress blocked — raw secret detected: {', '.join(findings)}"
        )


def classify_taint(source: str) -> str:
    """Tag data provenance for Dual-Plane adaptive security."""
    trusted_sources = {"user", "local_file", "human_vault", "cli", "studio_ui"}
    return TAINT_USER_DIRECT if source.lower() in trusted_sources else TAINT_EXTERNAL_UNTRUSTED
