---
name: security-audit
description: Audit static injection flaws, unsafe deserialization, hardcoded credentials, path traversal, and undeclared or hallucinated dependencies.
---

# Defensive Security & Dependency Audit

Perform systematic static security, secret, and dependency audits before merges.

## Audit Checklist

1. Injection vulnerabilities: Reject `eval()`, `exec()`, raw `innerHTML`, `shell=True` with dynamic strings, and non-parameterized SQL formatting.
2. Deserialization: Require `yaml.safe_load()` / `SafeLoader` and reject untrusted `pickle.loads()` or `marshal.loads()`.
3. Credentials and secrets: Ensure zero hardcoded API keys, private keys, tokens, or personal paths anywhere in source or diffs.
4. Access control and host guards: Constrain file paths within allowed roots and enforce strict `Host`/`Origin` checks on local HTTP APIs.
5. Undeclared and hallucinated packages: Verify every imported third-party package is declared in `pyproject.toml` / `package.json` / `Cargo.toml` and never AI-hallucinated.

## Automation

- CLI: `adt lint . --only 92,93,94,95,100`, `aisec .`, `aideps .`
- MCP: `run_linter`, `scan_secrets`, `scan_hallucinated_dependencies`
