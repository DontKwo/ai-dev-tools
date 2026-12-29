# Pi CLI comparison

## What was compared

I ran Antigravity CLI 1.6.4, Codex CLI 0.180.0, Claude Code 2.1.358, and the managed Pi launcher in separate Windows terminals pointed at the same scratch workspace. The images come from actual console screen buffers, including their displayed colors. Account emails and URL strings were masked. This comparison covers terminal workflows and quota visibility. It does not measure model accuracy, generation speed, or subscription cost on a common coding task.

| Client | Best observed workflow | Pi equivalent |
| --- | --- | --- |
| Antigravity | Quota by model group, with weekly and 5-hour allowances, resets, and explicitly disabled windows. The onboarding also previews tool statuses and diffs in different themes. | `/usage` uses native Antigravity window labels for linked accounts. It shows cached limits first, refreshes them, and lets you compare Codex and Antigravity accounts without leaving Pi. `Ctrl+O` reveals execution details. |
| Codex | `/status` brings model, remaining limits, and configuration together. The command palette makes review and permissions easy to find. | `/usage` handles provider quota, `/context` shows available context, and Pi's `/session` reports session totals. `/diff` reviews the working tree without a model call. The `code-review` skill is available for a review with a model. |
| Claude Code | A visible plan-mode indicator, clear project trust, and local session statistics even when the usage endpoint is unavailable. | `/plan` limits the model to inspection tools and survives reopening the session. Pi retains project trust, `/session`, and `/tree`. Usage distinguishes saved data, unavailable data, and disabled windows. |

## Terminal captures

- **Antigravity:** [Native usage output](pi-cli-captures/antigravity-usage.png) and [theme preview](pi-cli-captures/antigravity-home.png). The named account returned explicit weekly limits and disabled 5-hour windows. I used `agy usage` for the quota capture; the isolated interactive client stopped at its first-run screen without any data-use opt-in.
- **Codex:** [Session status](pi-cli-captures/codex-usage.png) and [command discovery](pi-cli-captures/codex-home.png). The status view shows both reset windows and the selected model.
- **Claude Code:** [Plan-mode footer](pi-cli-captures/claude-home.png) and [usage, with rate-limit feedback](pi-cli-captures/claude-usage.png). The local session totals remained visible. Provider quota percentages could not be verified while the usage endpoint was rate limited.
- **Pi:** [Before the collapse fix](pi-cli-captures/pi-before-collapse.png), [collapsed](pi-cli-captures/pi-collapsed.png), [expanded with Ctrl+O](pi-cli-captures/pi-expanded.png), [live usage](pi-cli-captures/pi-usage.png), and [local Git review](pi-cli-captures/pi-diff.png).

## What changed in Pi

- **Tool output:** Model tool calls and local `!` and `!!` commands show a short status by default. Failures keep the exit status visible. `Ctrl+O` shows the command, arguments, and output, then hides them again. Pi cannot control a separate PowerShell window.
- **Usage:** `/usage` opens the active linked account; `/usage all` compares all linked accounts. Tab changes the account, R refreshes, and Esc closes. It reports remaining percentages and reset times. Antigravity groups retain the provider's explicit disabled states. Reading quotas does not start a model turn.
- **Local review:** `/diff` shows tracked changes and untracked names. `/diff patch` opens a bounded staged and unstaged patch. Both work without sending the repository to a model.
- **Context and planning:** `/context` shows the available context estimate for the selected model. `/plan` restricts model tools to inspection; turning it off restores the prior tool list. The policy limits Pi's model tools. Operating-system permissions remain unchanged. Pi still supports switching or resuming providers with a compact handoff.

## What the Pi session review showed

I inspected aggregate counts from 13 recent local Pi sessions with 54 text prompts. The sample had 1,232 tool results, including 121 over 10,000 characters and 115 marked as errors. Fifteen identical shell calls repeated within the same user turn. Nine sessions mentioned testing or verification, and five mentioned quota, speed, or context. These counts describe only the selected sessions.

The managed Pi instructions now ask the agent to start with a small repro, filter long output at the source, change a relevant input before retrying, and reuse unchanged evidence. Continuations start with the saved plan, handoff, and diff. Long runs check quota and context first. The agent leaves raw commands in expandable details and keeps the user-selected model and permissions.

## Limits of the comparison

The verified advantages are local, quota-free inspection commands, compact cross-provider handoffs, and one place to compare linked account limits. The earlier [two-task benchmark](../PI_WORKFLOW.md#coding-benchmark) recorded faster completion for Pi on those fixtures. It excluded Claude Code and cannot establish an overall speed, cost, or coding-quality winner. Provider-native sandboxes, remote control, and proprietary quota views were not cloned. Plan mode does not promise file undo, and Claude Code subscriptions are not queried by Pi's linked-account quota panel.

## Related Documentation

- [Project overview](../../README.md)
- [Pi workflow](../PI_WORKFLOW.md)
- [Profile configuration](profiles.md)
