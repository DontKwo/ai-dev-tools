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

export type TabKey = "tools" | "instructions" | "explainer" | "profile" | "features" | "hooks";

export const TAB_ORDER: TabKey[] = ["tools", "profile", "features", "hooks", "instructions", "explainer"];

export interface InstructionFileEntry {
  id: string;
  tool_key: string;
  tool_name: string;
  scope: "global" | "workspace";
  path: string;
  display_path: string;
  filename: string;
  exists: boolean;
  has_backup: boolean;
  size_bytes: number;
  line_count: number;
  modified_at: string;
  has_managed_block: boolean;
  matches_shipped: boolean;
  preview_excerpt: string;
}

export interface PlainSection {
  heading: string;
  rules: string[];
}

export interface InstructionReadResult {
  path: string;
  exists: boolean;
  has_backup: boolean;
  content: string;
  default_template: string;
  sections: PlainSection[];
}

export interface DiffLine {
  type: "meta" | "hunk" | "add" | "del" | "context";
  text: string;
}

export interface RuleBreakdownRow {
  code: number;
  category: string;
  summary: string;
  fix: string;
  state: "active" | "disabled_by_you" | "skipped_by_profile" | "enabled_by_you";
}

export interface DiffResult {
  title: string;
  identical: boolean;
  left_label: string;
  right_label: string;
  stats: { added: number; removed: number };
  unified_diff: string;
  lines: DiffLine[];
  rule_breakdown?: RuleBreakdownRow[];
  profile_summary?: {
    profile: string;
    level: string;
    diff_only: boolean;
    active_rule_count: number;
    total_rule_count: number;
  };
  custom_summary?: {
    path: string;
    remove_count: number;
    replace_count: number;
    allowed_vars_count: number;
    banned_vars_count: number;
    banned_imports_count: number;
    file_guards_count: number;
    ignore_paths_count: number;
    rule_overrides_count: number;
  };
}

export interface BehaviorCard {
  topic: string;
  points: string[];
}

export interface AssistantSummary {
  tool_key: string;
  tool_name: string;
  status_plain: string;
  status_kind: "both" | "workspace" | "global" | "inactive";
  existing_count: number;
  total_locations: number;
  has_customizations: boolean;
  files: InstructionFileEntry[];
}

export interface ActivePlanEntry {
  path: string;
  filename: string;
  title: string;
  workspace: string;
  status: string;
  completed_steps: number;
  total_steps: number;
  next_step: string;
  steps: Array<{ number: number; title: string; status: string }>;
  modified_at: string;
}

export interface ExplainResult {
  workspace: string;
  home: string;
  profile: string;
  level: string;
  assistants: AssistantSummary[];
  behavior_cards: BehaviorCard[];
  mcp_connections: Array<{ label: string; path: string; exists: boolean; has_adt: boolean }>;
  skill_locations: Array<{ label: string; path: string; skill_count: number }>;
  active_plans: ActivePlanEntry[];
  git_hooks: { pre_commit: boolean; pre_push: boolean };
}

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
