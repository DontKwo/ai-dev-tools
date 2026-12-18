export interface RuleEntry {
  code: number;
  category: string;
  summary: string;
}

export interface SkillEntry {
  name: string;
  purpose: string;
}

export const TOOL_LABELS: Array<{ key: string; label: string }> = [
  { key: "claude", label: "Claude Code" },
  { key: "cursor", label: "Cursor IDE" },
  { key: "cline", label: "Cline / Roo Code" },
  { key: "antigravity", label: "Google Antigravity" },
  { key: "codex", label: "OpenAI Codex" },
  { key: "windsurf", label: "Windsurf IDE" },
  { key: "copilot", label: "GitHub Copilot" },
  { key: "aider", label: "Aider" },
  { key: "gemini", label: "Gemini CLI" },
  { key: "zed", label: "Zed Editor" },
  { key: "kiro", label: "Kiro" }
];

export const TARGET_LABELS: Array<{ key: string; label: string }> = [
  { key: "claude_md", label: "CLAUDE.md" },
  { key: "gemini_md", label: "GEMINI.md" },
  { key: "agents_md", label: "AGENTS.md" },
  { key: "cursorrules", label: ".cursorrules" },
  { key: "clinerules", label: ".clinerules" },
  { key: "windsurfrules", label: ".windsurfrules" },
  { key: "aider_conventions", label: ".aider.conventions.md" },
  { key: "copilot_instructions", label: "copilot-instructions.md" },
  { key: "rules", label: ".editor/rules" },
  { key: "kiro_steering", label: ".kiro/steering" }
];

export const RULE_HIGHLIGHTS: RuleEntry[] = [
  { code: 1, category: "AI Writing", summary: "No em dashes anywhere; rewrite sentences directly." },
  { code: 11, category: "Type Safety", summary: "Require explicit parameter and return annotations." },
  { code: 28, category: "UI Tokens", summary: "Disallow hardcoded hex literals outside theme files." },
  { code: 67, category: "UI Safety", summary: "Require confirmation or undo before destructive actions." },
  { code: 111, category: "GUI Stack", summary: "Require React WebView desktop or Compose mobile architecture." },
  { code: 116, category: "Motion Physics", summary: "Confirm saves and applies with a tactile success pulse." },
  { code: 117, category: "Motion Physics", summary: "Expand and morph elements in place without jarring node swaps." },
  { code: 118, category: "Motion Physics", summary: "Crossfade icons cleanly with a subtle blur morph." },
  { code: 119, category: "Motion Physics", summary: "Add rubber-band overscroll resistance on scrollable containers." },
  { code: 120, category: "Motion Physics", summary: "Use clip-path mask reveals rather than fade-only entrances." },
  { code: 121, category: "UX Focus", summary: "Dim inactive chrome behind focused overlays and dialogs." },
  { code: 122, category: "Motion Timing", summary: "Scale motion duration inversely by frequency of use." },
  { code: 123, category: "Fitts Law", summary: "Keep primary targets large and within ergonomic reach." },
  { code: 124, category: "Hick Law", summary: "Move excess flat actions behind a More options disclosure." },
  { code: 125, category: "Doherty Law", summary: "Show immediate pending state and stay under 400 ms latency." },
  { code: 126, category: "Anti-Slop", summary: "Disallow decorative arrows inside action buttons." },
  { code: 127, category: "Anti-Slop", summary: "Disallow dot-separated label filler chains." },
  { code: 129, category: "Anti-Slop", summary: "Disallow cream default backgrounds; use calibrated neutral tokens." },
  { code: 132, category: "Anti-Slop", summary: "Disallow wrapping every panel inside identical boxes." },
  { code: 135, category: "Anti-Slop", summary: "Disallow pulsing green live dots and blurred hero glows." },
  { code: 145, category: "Anti-Slop", summary: "Disallow decorative noise filter or dithering overlays." },
  { code: 146, category: "Startup", summary: "Defer heavy ML, CAD, and plotting imports off entrypoint startup paths." },
  { code: 147, category: "Performance", summary: "Cache static JSON parses, reuse SQLite handles, and bound SQL prefix queries." },
  { code: 149, category: "UI Layout", summary: "Style custom file pickers and run CI screenshot layout verification." },
  { code: 150, category: "UI Layout", summary: "Prevent dark-mode light leaks and fixed-bar scroll content clipping." },
  { code: 152, category: "Desktop", summary: "Suppress Windows console flashes and bind native EXE/window icons." },
  { code: 153, category: "CI Parity", summary: "Enable Pages deployment, release on main, match single_os targets, and align README links." }
];

export const ACTIVE_SKILLS: SkillEntry[] = [
  { name: "ui-redesign", purpose: "Choose optimal GUI stack, propose full rewrites, enforce Rules 116-154 across Web, Android, and Desktop." },
  { name: "ask-aitools", purpose: "Select matching skills, CLI tools, and MCP tools automatically on every task." },
  { name: "deep-dive", purpose: "Survey codebase, infer unstated requirements, freeze specs, and implement vertically." },
  { name: "repo-triage", purpose: "Run gates, maintain .triage ledger, and return one evidence-backed verdict." },
  { name: "implement", purpose: "Execute specs and plans with checkpoints, TDD cycles, and code review." },
  { name: "lint-and-fix", purpose: "Run 155-rule AST/UI linter, encoding repair, dead-code cleanup, and prose purification." },
  { name: "tdd", purpose: "Red-green-refactor slices, hostile-input UI tests, and diff-scoped suites." },
  { name: "security-audit", purpose: "Audit injection hazards, credential leaks, and undeclared dependencies." },
  { name: "architecture", purpose: "Design deep cohesive modules, glossary vocabulary, and ADRs." },
  { name: "diagnosing-bugs", purpose: "Run empirical repro, probes, sibling sweeps, and regression tests." }
];
