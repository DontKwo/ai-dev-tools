# Pi workflow

Run `adt pi setup` with Node.js 22.18 or newer and `@earendil-works/pi-coding-agent` installed through npm. The command installs a Pi launcher in `~/.local/bin`, updates the Pi profile's supplemental instructions, and registers the bundled ai-dev-tools skills and MCP server. Run `adt pi setup --profile-only` to apply the profile changes to a Pi installation that uses a different launcher.

Use `pi -b` to pick a configured T3 account. Plain `pi` opens the default profile with the same managed terminal commands. The launcher reads T3 account configuration and reuses Pi's existing sign-ins. Pi credentials and model access stay in their respective profile directories.

- The account picker updates each account's 5-hour and weekly usage as it arrives. Use the arrow keys or a number, then Enter to open the selected account. Press R to refresh or Esc to exit. Recent readings display as cached while checking or when a refresh fails. `pi -b --list` prints a live table for scripts and plain terminals.
- `/settings` includes **Quota recovery**. **Ask** is the initial default. The other policies can prompt for an account, switch automatically, wait on the current account, or wait for the short window and ask about switching when the weekly limit is exhausted. `--on-limit` can override the saved option for a run.
- `/resume` remembers the selected tab. **Project** and **All Projects** open saved Pi conversations. **Codex**, **Claude**, and **Antigravity** import a bounded handoff into Pi from readable local history. Use Tab and Shift+Tab to change tabs.
- `/usage` shows remaining short-window and weekly limits. `/usage all` compares linked accounts. Tab changes the account, R refreshes, and Esc closes.
- `/diff` previews local Git changes. `/plan` limits model tools to inspection, and `/context` shows the context estimate. `/effort` and `/thinking` open the model-aware picker.
- Tool commands and output stay collapsed until you press Ctrl+O. For a cross-account switch with a compact session, use `/handoff`.

## Comparison

Codex's published base instructions explicitly cover persistence, progress updates, and scoped project instructions. Pi's supplemental prompt brings those behaviors into the local task loop and adds a concrete end-to-end verification rule. [Codex base instructions](https://github.com/openai/codex/blob/main/codex-rs/protocol/src/prompts/base_instructions/default.md) · [Pi documentation](https://github.com/earendil-works/pi)

Antigravity documents project instructions through `GEMINI.md` or `AGENTS.md`, an execution mode for planning, and searchable conversation triage. The Pi launcher borrows the interaction ideas of account visibility, a title-first picker and compact progress, using Pi's own terminal components. The comparison of Antigravity's instructions covers documented and locally configured rules. [Antigravity CLI migration guide](https://antigravity.google/docs/cli/gcli-migration/) · [Antigravity Agent View](https://antigravity.google/docs/cli/agent-view/)

## Coding benchmark

Run `node packages/pi-launcher/benchmark.mjs` from the checkout. Set `PI_BENCH_ACCOUNT` to a T3 profile ID, `AGENT_LAUNCHER_PI_ROOT` to the installed Pi package directory, and `PI_BENCH_CODEX` and `PI_BENCH_AGY` to native executables. Set `PI_BENCH_CODEX_HOME` when using a separate Codex account. The benchmark creates independent scratch projects and reports timings, hidden assertions and provider usage to a temporary directory. `PI_BENCH_MODEL` and `PI_BENCH_AGY_MODEL` select the model IDs.

The first run on Windows compared two repair tasks with the existing full agent profiles. Pi and Codex used Sol 6.2 at high effort. Antigravity used Gemini Neon High. All six runs passed their independent assertions.

| Agent | Retry policy | Session index | Mean time to first activity | Hidden fixtures passed |
| --- | ---: | ---: | ---: | ---: |
| Pi | 45.2 s | 96.8 s | 3.6 s | 2/2 |
| Codex | 50.5 s | 113.9 s | 8.4 s | 2/2 |
| Antigravity | 68.1 s | 135.4 s | Unrecorded | 2/2 |

Across both tasks, Pi reported 5,291 output tokens, Codex 6,455, and Antigravity 23,555. Pi reported 27,909 uncached input tokens and 144,408 cache reads. Codex reported 335,264 total input tokens including 309,806 cached. Antigravity reported 68,602 input tokens and 204,651 cache reads. These are provider counters with different cache accounting and tokenizers. This run measures two local tasks, and the code quality assertions tied across the three agents.

The repeat run also passed every fixture. Mean completion time was 68.1 seconds for Pi, 106.9 for Codex, and 118.2 for Antigravity. Antigravity emitted its first step in 4.4 seconds on average, compared with 7.3 for Pi and 7.9 for Codex. First activity follows each CLI's own event format.

## Related Documentation

- [Project overview](../README.md)
- [Terminal comparison with screenshots](power-users/pi-cli-comparison.md)

