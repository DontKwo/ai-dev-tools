---
name: secret-sanitizer
description: Scan code, env files, and git diffs for leaked secrets, API keys, and tokens before commits or PRs.
---

# Secret Sanitizer

Detect or mask leaked credentials before code leaves the workstation.

## Command

```bash
aitools secrets [target] [--diff | --staged] [--mask] [--stdin]
```

## Monitored Secrets

- Private cryptographic keys (`BEGIN RSA PRIVATE KEY`, etc.)
- API tokens (OpenAI, Anthropic, GitHub, AWS, Google, Stripe)
- Database connection URIs containing embedded passwords
- JWT tokens and high-entropy secret assignments

