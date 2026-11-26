# Security Policy

## Architectural Security Guarantees

Unified Agent Platform is engineered around four hard security guardrails:
1. **Local PII & Secret Airlock:** Sensitive tokens, API keys, emails, and private IPs are deterministically scrubbed before prompts leave your machine and restored locally.
2. **Egress-Only Leak Detection:** Outbound HTTP requests are scanned for secret leakage without breaking legitimate local coding file writes.
3. **Dual-Plane Taint Tracking:** Data from external untrusted sources is tagged `EXTERNAL_UNTRUSTED` and cannot directly trigger privileged shell or filesystem mutations without explicit approval.
4. **SHA-256 Hash-Locked Approvals & Shadow Mode:** Every approved privileged action is bound to a SHA-256 hash of its exact payload and environment snapshot; any mutation before execution is rejected. Shadow Mode intercepts write actions into a reviewable Shadow Inbox.

## Reporting a Vulnerability

Please **do not** open a public GitHub issue for security vulnerabilities.
Instead, use GitHub's **Private Vulnerability Reporting** ("Report a vulnerability" under the Security tab) or contact the project maintainer directly. Include reproduction steps, affected version/commit, and impact assessment.
