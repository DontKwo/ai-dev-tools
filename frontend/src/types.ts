export interface GuiState {
  workspace: string;
  scope: string;
  write_mode: string;
  profile_level: string;
  skip_rules: string;
  tools: Record<string, boolean>;
  targets: Record<string, boolean>;
  mcp_enabled: boolean;
  mcp_server_name: string;
  skills_enabled: boolean;
  skill_bundle: string;
  git_hook_enabled: boolean;
  git_pre_push_enabled: boolean;
  git_hook_command: string;
}

export type TabKey = "tools" | "profile" | "features" | "hooks";

export const TAB_ORDER: TabKey[] = ["tools", "profile", "features", "hooks"];

export const TARGET_DEFAULT_LABELS = [
  "claude_md",
  "gemini_md",
  "agents_md",
  "cursorrules",
  "clinerules",
  "windsurfrules",
  "aider_conventions",
  "copilot_instructions",
  "rules",
  "kiro_steering",
];

export function isStandaloneStaticHost(): boolean {
  const proto = window.location.protocol;
  const host = window.location.hostname;
  return (
    proto === "file:" ||
    host === "dontkwo.github.io" ||
    host.endsWith(".github.io") ||
    host === "appassets.androidplatform.net"
  );
}

export function buildTomlConfig(
  guiState: GuiState,
  toolKeys: string[],
  targetKeys: string[]
): string {
  const activeTools = toolKeys.filter((k) => guiState.tools[k]).map((k) => `"${k}"`);
  const activeTargets = targetKeys.filter((k) => guiState.targets[k]).map((k) => `"${k}"`);
  const skipNums = guiState.skip_rules
    .split(",")
    .map((part) => Number(part.trim()))
    .filter((num) => Number.isInteger(num) && num > 0);
  return [
    "[tools]",
    `configured = [${activeTools.join(", ")}]`,
    "",
    "[skills]",
    `enabled = ${guiState.skills_enabled ? "true" : "false"}`,
    `bundle = "${guiState.skill_bundle}"`,
    `targets = [${activeTargets.join(", ")}]`,
    "",
    "[linter]",
    `profile = "${guiState.profile_level}"`,
    `level = "${guiState.profile_level}"`,
    "diff_only = true",
    `skip = [${skipNums.join(", ")}]`,
    "",
    "[mcp]",
    `enabled = ${guiState.mcp_enabled ? "true" : "false"}`,
    `server_name = "${guiState.mcp_server_name}"`,
    "",
    "[hooks]",
    `git_pre_commit = ${guiState.git_hook_enabled ? "true" : "false"}`,
    `git_pre_push = ${guiState.git_pre_push_enabled ? "true" : "false"}`,
    `command = "${guiState.git_hook_command}"`,
  ].join("\n");
}
