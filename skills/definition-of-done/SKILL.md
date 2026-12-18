---
name: definition-of-done
description: Pre-flight verification checklist and PR summary package with merge danger rating before opening a pull request.
---

# Definition of Done

Finalize changes, verify quality gates, and prepare a clear pull request package before proposing a merge.

## Verification Gates

1. Automated tests: Run the project test suite (`aitools test` and full platform tests) with zero skipped or relaxed assertions.
2. Linter and style: Run `aitools lint . --level strict` (`ailint . --level strict --full`) and confirm `None. Lint clean.`.
3. Security and dependencies: Confirm zero secret leaks (`aisec --diff`), clean dependencies (`aideps`), and strict Host/Origin guards on local APIs.
4. Documentation links: Run `ailinks .` to verify zero broken local links or heading anchors.
5. User interface (when UI exists): Run `ui-redesign` (`aitools ui audit`), inspect headless screenshots across `360px` and `1280px` viewports in light and dark themes, and verify Rules 116-154 (`>= 46px` touch targets, styled file inputs, `< 400ms` latency, no console flash on Windows).
6. Startup, assets, and platform sanity: Confirm lazy loading on heavy imports (Rule 146), cached lookups (Rule 147), clean release builds (`lto`/`strip`, Rule 148), compatible OS CI targets, and HTTP 200 on live Pages and release URLs (Rule 153).
7. Clean diff: Confirm no temporary debug logs or unexpected root artifacts remain.
8. CI/CD polling: Poll remote GitHub Actions and CodeQL checks after push until every required job passes.

## PR Summary Structure

- Summary: Concise overview plus a compact table or diagram when faster than prose.
- Before and after: Measurable behavioral or platform deltas.
- Verification: Exact commands run and observed counts (list unverified items under `Not verified`).
- Merge danger: `Door` (`Two-way` vs `One-way`) and `Blast radius` (`Low` / `Medium` / `High`).
- Assumptions, risks, and follow-ups: Settled defaults and deferred owner actions.

Run `/session-wrap-up` after PR preparation when durable repository lessons belong in `memory/`.
