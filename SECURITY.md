# Security Policy

## Architectural Security Guarantees

Unified Agent Platform is engineered around four hard security guardrails:
1. **Local PII & Secret Airlock:** Sensitive tokens, API keys, emails, and private IPs are deterministically scrubbed before prompts leave your machine and restored locally.
2. **Egress-Only Leak Detection:** Outbound HTTP requests are scanned for secret leakage without breaking legitimate local coding file writes.
3. **Dual-Plane Taint Tracking:** Data from external untrusted sources is tagged `EXTERNAL_UNTRUSTED` and cannot directly trigger privileged shell or filesystem mutations without explicit approval.
4. **SHA-256 Hash-Locked Approvals & Shadow Mode:** Every approved privileged action is bound to a SHA-256 hash of its exact payload and environment snapshot; any mutation before execution is rejected. Shadow Mode intercepts write actions into a reviewable Shadow Inbox.

## Control-Plane Exposure

- The server binds to loopback by default. Non-loopback deployments must configure a unique `UAP_API_TOKEN` of at least 32 characters; protected API routes require it as a bearer token. `/api/health` remains public for readiness checks.
- Docker Compose binds the published port to `127.0.0.1` and requires `UAP_API_TOKEN`.
- The speculative swarm endpoint executes candidate tests as the server process. It is disabled unless `UAP_API_TOKEN` is configured; only trusted token holders should be granted access. Candidate files, count, command arguments, and timeout are bounded, but execution is not sandboxed.
- The swarm runner sets `UAP_MOCK_EXTERNAL_IO=1` as a cooperative hint only. It does not prevent tests from making network requests or causing other external side effects.
- HTTP health connectors accept only HTTP(S) URLs that resolve exclusively to globally routable IP addresses, pin each request to a validated address while preserving the original Host/SNI, reject local/internal destinations and embedded credentials, disable environment proxies, and do not follow redirects.
- Studio API data is HTML-escaped, executable inline handlers are removed, and the Studio uses a hash-based script Content Security Policy.

## Reporting a Vulnerability

Please **do not** open a public GitHub issue for security vulnerabilities.
Instead, use GitHub's **Private Vulnerability Reporting** ("Report a vulnerability" under the Security tab) or contact the project maintainer directly. Include reproduction steps, affected version/commit, and impact assessment.
