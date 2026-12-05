# Security Policy

## Reporting a Vulnerability

Please do **not** open a public GitHub issue for security vulnerabilities involving gateway authentication, local path traversal, token hashing, or unintended data egress.

Instead, report vulnerabilities privately through GitHub Security Advisories on the `localflow-ai` repository with:
- A concise description of the issue and affected component
- Steps to reproduce or a minimal proof of concept
- Any suggested remediation

We aim to acknowledge reports within 72 hours.

## Security Design Guarantees

- **Loopback by default**: `LOCALFLOW_HOST` defaults strictly to `127.0.0.1`.
- **Mandatory LAN auth**: Binding outside loopback refuses startup unless `LOCALFLOW_LAN_TOKEN_REQUIRED` is satisfied with at least one hashed gateway token (`lf_...` stored as SHA-256).
- **Offline-first enforcement**: `LOCALFLOW_OFFLINE_MODE=true` blocks outbound Hugging Face metadata lookups and external model downloads.
- **Zero prompt persistence**: SQLite stores hardware snapshots, benchmark metadata, and gateway latency/status audit records without storing private prompt bodies.
- **Path & license safety**: Download destinations reject `..` traversal and null bytes; gated models require explicit license acceptance before pulling.
