import React from "react";
import * as stylex from "@stylexjs/stylex";
import { astryxTokens } from "@dontkwo/astryx-ui/tokens.stylex";
import { TARGET_LABELS, TOOL_LABELS } from "./ruleCatalog";
import type { GuiState, TabKey } from "./types";

const styles = stylex.create({
  hidden: {
    display: "none",
  },
  splitGrid: {
    display: "grid",
    gridTemplateColumns: {
      default: "repeat(2, minmax(0, 1fr))",
      "@media (max-width: 40rem)": "minmax(0, 1fr)",
    },
    gap: astryxTokens.sp4,
    minWidth: 0,
  },
  heading: {
    margin: 0,
    marginBottom: astryxTokens.sp2,
    fontSize: astryxTokens.textMd,
    fontWeight: 600,
  },
  subtitle: {
    margin: 0,
    marginBottom: astryxTokens.sp2,
    fontSize: astryxTokens.textSm,
    color: astryxTokens.muted,
    userSelect: "text",
  },
  checkList: {
    display: "grid",
    gridTemplateColumns: {
      default: "repeat(auto-fill, minmax(min(10.625rem, 100%), 1fr))",
      "@media (max-width: 40rem)": "minmax(0, 1fr)",
    },
    gap: astryxTokens.sp2,
    minWidth: 0,
  },
  checkItem: {
    display: "flex",
    alignItems: "center",
    gap: astryxTokens.gapTight,
    minHeight: astryxTokens.ctlMin,
    minWidth: 0,
    maxWidth: "100%",
    padding: astryxTokens.padControl,
    borderRadius: astryxTokens.radius,
    borderWidth: astryxTokens.borderW,
    borderStyle: "solid",
    borderColor: astryxTokens.border,
    cursor: "pointer",
    overflowWrap: "anywhere",
  },
  checkbox: {
    width: "1.625rem",
    height: "1.625rem",
    minWidth: "1.625rem",
    minHeight: "1.625rem",
    flexShrink: 0,
    margin: 0,
  },
  fieldStack: {
    display: "flex",
    flexDirection: "column",
    gap: astryxTokens.sp3,
  },
  fieldRow: {
    display: "flex",
    flexDirection: "column",
    gap: astryxTokens.sp2,
  },
  fieldInput: {
    width: "100%",
  },
});

function mergePanelProps(active: boolean): { className: string | undefined; style: React.CSSProperties | undefined } {
  const sx = stylex.props(!active && styles.hidden);
  const className = [active ? "ui-mask-reveal" : "hidden", sx.className].filter(Boolean).join(" ") || undefined;
  return { className, style: sx.style };
}

export function ToolsPanel({
  active,
  busy,
  stateReady,
  guiState,
  activeToolCount,
  updateField,
}: {
  active: boolean;
  busy: boolean;
  stateReady: boolean;
  guiState: GuiState;
  activeToolCount: number;
  updateField: (updater: (prev: GuiState) => GuiState) => void;
}): React.ReactElement {
  return (
    <section id="panel-tools" role="tabpanel" aria-labelledby="tab-tools" {...mergePanelProps(active)}>
      <div {...stylex.props(styles.splitGrid)}>
        <div>
          <h2 {...stylex.props(styles.heading)}>AI Assistants</h2>
          {(() => {
            const hideNotice = activeToolCount > 0;
            const sx = stylex.props(styles.subtitle, hideNotice && styles.hidden);
            return (
              <p
                id="noToolsNotice"
                data-testid="main.no_tools_notice"
                style={sx.style}
                className={[hideNotice ? "hidden" : "", sx.className].filter(Boolean).join(" ") || undefined}
              >
                Choose at least one assistant
              </p>
            );
          })()}
          <div id="toolsList" {...stylex.props(styles.checkList)}>
            {stateReady
              ? TOOL_LABELS.map((item) => (
                  <label key={item.key} {...stylex.props(styles.checkItem)}>
                    <input
                      type="checkbox"
                      disabled={busy}
                      data-testid={`tools.${item.key}`}
                      checked={Boolean(guiState.tools[item.key])}
                      onChange={(ev: React.ChangeEvent<HTMLInputElement>): void => {
                        const checked = ev.target.checked;
                        updateField((prev) => ({ ...prev, tools: { ...prev.tools, [item.key]: checked } }));
                      }}
                      {...stylex.props(styles.checkbox)}
                    />
                    <span>{item.label}</span>
                  </label>
                ))
              : null}
          </div>
        </div>
        <div>
          <h2 {...stylex.props(styles.heading)}>Instruction Files</h2>
          <div id="targetsList" {...stylex.props(styles.checkList)}>
            {TARGET_LABELS.map((item) => (
              <label key={item.key} {...stylex.props(styles.checkItem)}>
                <input
                  type="checkbox"
                  disabled={busy}
                  data-testid={`targets.${item.key}`}
                  checked={Boolean(guiState.targets[item.key])}
                  onChange={(ev: React.ChangeEvent<HTMLInputElement>): void => {
                    const checked = ev.target.checked;
                    updateField((prev) => ({ ...prev, targets: { ...prev.targets, [item.key]: checked } }));
                  }}
                  {...stylex.props(styles.checkbox)}
                />
                <span>{item.label}</span>
              </label>
            ))}
          </div>
        </div>
      </div>
    </section>
  );
}

export function ProfilePanel({
  active,
  busy,
  guiState,
  updateField,
}: {
  active: boolean;
  busy: boolean;
  guiState: GuiState;
  updateField: (updater: (prev: GuiState) => GuiState) => void;
}): React.ReactElement {
  return (
    <section id="panel-profile" role="tabpanel" aria-labelledby="tab-profile" {...mergePanelProps(active)}>
      <div {...stylex.props(styles.splitGrid)}>
        <div {...stylex.props(styles.fieldStack)}>
          <h2 {...stylex.props(styles.heading)}>Configuration Scope &amp; Mode</h2>
          <div {...stylex.props(styles.fieldRow)}>
            <label htmlFor="scopeSelect">Scope</label>
            <select
              data-testid="profile.scope_select"
              id="scopeSelect"
              disabled={busy}
              value={guiState.scope}
              onChange={(ev): void => updateField((prev) => ({ ...prev, scope: ev.target.value }))}
              {...stylex.props(styles.fieldInput)}
            >
              <option value="workspace">Workspace (Recommended)</option>
              <option value="global">Global User Directory</option>
              <option value="both">Both (Workspace + Global)</option>
            </select>
          </div>
          <div {...stylex.props(styles.fieldRow)}>
            <label htmlFor="writeModeSelect">Write Mode</label>
            <select
              data-testid="profile.write_mode_select"
              id="writeModeSelect"
              disabled={busy}
              value={guiState.write_mode}
              onChange={(ev): void => updateField((prev) => ({ ...prev, write_mode: ev.target.value }))}
              {...stylex.props(styles.fieldInput)}
            >
              <option value="append">Append (Safe Managed Block)</option>
              <option value="overwrite">Overwrite (With .bak Backup)</option>
              <option value="skip">Skip Existing Files</option>
            </select>
          </div>
        </div>
        <div {...stylex.props(styles.fieldStack)}>
          <h2 {...stylex.props(styles.heading)}>Strictness Profile</h2>
          <div {...stylex.props(styles.fieldRow)}>
            <label htmlFor="profileSelect">Profile Level</label>
            <select
              data-testid="profile.level_select"
              id="profileSelect"
              disabled={busy}
              value={guiState.profile_level}
              onChange={(ev): void => updateField((prev) => ({ ...prev, profile_level: ev.target.value }))}
              {...stylex.props(styles.fieldInput)}
            >
              <option value="strict">Strict (All 155 Rules)</option>
              <option value="standard">Standard (Core AST &amp; Hygiene)</option>
              <option value="safe">Safe (Safety &amp; Secrets Only)</option>
              <option value="minimal">Minimal (Core Hygiene)</option>
              <option value="full">Full (Strict + Runtime Evidence)</option>
            </select>
          </div>
          <div {...stylex.props(styles.fieldRow)}>
            <label htmlFor="skipRulesInput">Skip Rule Codes</label>
            <input
              data-testid="profile.skip_input"
              id="skipRulesInput"
              type="text"
              disabled={busy}
              placeholder="e.g. 10, 38"
              value={guiState.skip_rules}
              onChange={(ev): void => updateField((prev) => ({ ...prev, skip_rules: ev.target.value }))}
              {...stylex.props(styles.fieldInput)}
            />
          </div>
        </div>
      </div>
    </section>
  );
}

export function FeaturesPanel({
  active,
  busy,
  guiState,
  updateField,
}: {
  active: boolean;
  busy: boolean;
  guiState: GuiState;
  updateField: (updater: (prev: GuiState) => GuiState) => void;
}): React.ReactElement {
  return (
    <section id="panel-features" role="tabpanel" aria-labelledby="tab-features" {...mergePanelProps(active)}>
      <div {...stylex.props(styles.splitGrid)}>
        <div {...stylex.props(styles.fieldStack)}>
          <h2 {...stylex.props(styles.heading)}>Model Context Protocol (MCP)</h2>
          <label {...stylex.props(styles.checkItem)}>
            <input
              data-testid="features.mcp_toggle"
              id="mcpEnabled"
              type="checkbox"
              disabled={busy}
              checked={guiState.mcp_enabled}
              onChange={(ev): void => updateField((prev) => ({ ...prev, mcp_enabled: ev.target.checked }))}
              {...stylex.props(styles.checkbox)}
            />
            <span>Enable Local MCP Server</span>
          </label>
          <div {...stylex.props(styles.fieldRow)}>
            <label htmlFor="mcpNameInput">Server Name</label>
            <input
              data-testid="features.mcp_name"
              id="mcpNameInput"
              type="text"
              disabled={busy}
              value={guiState.mcp_server_name}
              onChange={(ev): void => updateField((prev) => ({ ...prev, mcp_server_name: ev.target.value }))}
              {...stylex.props(styles.fieldInput)}
            />
          </div>
        </div>
        <div {...stylex.props(styles.fieldStack)}>
          <h2 {...stylex.props(styles.heading)}>Agent Skills</h2>
          <label {...stylex.props(styles.checkItem)}>
            <input
              data-testid="features.skills_toggle"
              id="skillsEnabled"
              type="checkbox"
              disabled={busy}
              checked={guiState.skills_enabled}
              onChange={(ev): void => updateField((prev) => ({ ...prev, skills_enabled: ev.target.checked }))}
              {...stylex.props(styles.checkbox)}
            />
            <span>Install Autonomous Agent Skills</span>
          </label>
          <div {...stylex.props(styles.fieldRow)}>
            <label htmlFor="bundleSelect">Skill Bundle</label>
            <select
              data-testid="features.bundle_select"
              id="bundleSelect"
              disabled={busy}
              value={guiState.skill_bundle}
              onChange={(ev): void => updateField((prev) => ({ ...prev, skill_bundle: ev.target.value }))}
              {...stylex.props(styles.fieldInput)}
            >
              <option value="all">All (29 Skills)</option>
              <option value="core">Core Quality</option>
              <option value="architecture">Architecture &amp; UI Craft</option>
              <option value="context">Context &amp; Docs</option>
              <option value="workflow">Workflows &amp; Triage</option>
              <option value="none">None</option>
            </select>
          </div>
        </div>
      </div>
    </section>
  );
}

export function HooksPanel({
  active,
  busy,
  guiState,
  updateField,
}: {
  active: boolean;
  busy: boolean;
  guiState: GuiState;
  updateField: (updater: (prev: GuiState) => GuiState) => void;
}): React.ReactElement {
  return (
    <section id="panel-hooks" role="tabpanel" aria-labelledby="tab-hooks" {...mergePanelProps(active)}>
      <div {...stylex.props(styles.fieldStack)}>
        <h2 {...stylex.props(styles.heading)}>Git Hooks &amp; Linter Command</h2>
        <div {...stylex.props(styles.splitGrid)}>
          <label {...stylex.props(styles.checkItem)}>
            <input
              data-testid="hooks.pre_commit_toggle"
              id="preCommitToggle"
              type="checkbox"
              disabled={busy}
              checked={guiState.git_hook_enabled}
              onChange={(ev): void => updateField((prev) => ({ ...prev, git_hook_enabled: ev.target.checked }))}
              {...stylex.props(styles.checkbox)}
            />
            <span>Enable Git pre-commit lint gate</span>
          </label>
          <label {...stylex.props(styles.checkItem)}>
            <input
              data-testid="hooks.pre_push_toggle"
              id="prePushToggle"
              type="checkbox"
              disabled={busy}
              checked={guiState.git_pre_push_enabled}
              onChange={(ev): void => updateField((prev) => ({ ...prev, git_pre_push_enabled: ev.target.checked }))}
              {...stylex.props(styles.checkbox)}
            />
            <span>Enable Git pre-push safety gate</span>
          </label>
        </div>
        <div {...stylex.props(styles.fieldRow)}>
          <label htmlFor="cmdInput">Hook Command</label>
          <input
            data-testid="hooks.cmd_input"
            id="cmdInput"
            type="text"
            disabled={busy}
            value={guiState.git_hook_command}
            onChange={(ev): void => updateField((prev) => ({ ...prev, git_hook_command: ev.target.value }))}
            {...stylex.props(styles.fieldInput)}
          />
        </div>
      </div>
    </section>
  );
}

export type { TabKey };
