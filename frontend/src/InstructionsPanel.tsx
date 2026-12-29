import React, { useMemo, useState } from "react";
import * as stylex from "@stylexjs/stylex";
import { RubberBandScroll } from "@dontkwo/astryx-ui";
import { astryxTokens } from "@dontkwo/astryx-ui/tokens.stylex";
import { MarkdownPreview } from "./MarkdownPreview";
import { TOOL_LABELS } from "./ruleCatalog";
import type { DiffResult, InstructionFileEntry } from "./types";

const styles = stylex.create({
  hidden: {
    display: "none",
  },
  stack: {
    display: "flex",
    flexDirection: "column",
    gap: astryxTokens.sp3,
    minWidth: 0,
  },
  controlsGrid: {
    display: "grid",
    gridTemplateColumns: {
      default: "repeat(2, minmax(0, 1fr))",
      "@media (max-width: 40rem)": "minmax(0, 1fr)",
    },
    gap: astryxTokens.sp2,
    minWidth: 0,
  },
  rowFlex: {
    display: "flex",
    flexWrap: "wrap",
    alignItems: "center",
    gap: astryxTokens.sp2,
    minWidth: 0,
  },
  fieldCol: {
    display: "flex",
    flexDirection: "column",
    gap: astryxTokens.sp1,
    minWidth: 0,
  },
  fullWidth: {
    width: "100%",
    minWidth: 0,
  },
  metaNote: {
    margin: 0,
    fontSize: astryxTokens.textSm,
    color: astryxTokens.muted,
    userSelect: "text",
    overflowWrap: "anywhere",
  },
  splitEditor: {
    display: "grid",
    gridTemplateColumns: {
      default: "repeat(2, minmax(0, 1fr))",
      "@media (max-width: 48rem)": "minmax(0, 1fr)",
    },
    gap: astryxTokens.sp3,
    minWidth: 0,
  },
  textarea: {
    width: "100%",
    minHeight: "17rem",
    padding: astryxTokens.sp3,
    backgroundColor: astryxTokens.bg,
    color: astryxTokens.text,
    borderWidth: astryxTokens.borderW,
    borderStyle: "solid",
    borderColor: astryxTokens.border,
    borderRadius: astryxTokens.radius,
    fontFamily: '"JetBrains Mono", "Cascadia Mono", Consolas, monospace',
    fontSize: astryxTokens.textSm,
    lineHeight: 1.5,
    resize: "vertical",
  },
  previewPane: {
    minHeight: "17rem",
    maxHeight: "24rem",
    padding: astryxTokens.sp3,
    backgroundColor: astryxTokens.bg,
    borderWidth: astryxTokens.borderW,
    borderStyle: "solid",
    borderColor: astryxTokens.border,
    borderRadius: astryxTokens.radius,
    minWidth: 0,
  },
  diffPane: {
    maxHeight: "22rem",
    padding: astryxTokens.sp2,
    backgroundColor: astryxTokens.bg,
    borderWidth: astryxTokens.borderW,
    borderStyle: "solid",
    borderColor: astryxTokens.border,
    borderRadius: astryxTokens.radius,
    fontFamily: '"JetBrains Mono", "Cascadia Mono", Consolas, monospace',
    fontSize: astryxTokens.textSm,
    userSelect: "text",
  },
  diffLine: {
    padding: astryxTokens.sp1,
    whiteSpace: "pre-wrap",
    overflowWrap: "anywhere",
    borderRadius: astryxTokens.radius,
  },
  diffAdd: {
    backgroundColor: astryxTokens.surfaceAlt,
    color: astryxTokens.success,
  },
  diffDel: {
    backgroundColor: astryxTokens.surfaceAlt,
    color: astryxTokens.danger,
  },
  diffHunk: {
    color: astryxTokens.accent,
    fontWeight: 600,
  },
  diffMeta: {
    color: astryxTokens.muted,
  },
  ruleRow: {
    padding: astryxTokens.padRow,
    borderWidth: astryxTokens.borderW,
    borderStyle: "solid",
    borderColor: astryxTokens.border,
    borderRadius: astryxTokens.radius,
    backgroundColor: astryxTokens.bg,
    userSelect: "text",
    fontSize: astryxTokens.textSm,
  },
  ruleList: {
    maxHeight: "14rem",
    display: "flex",
    flexDirection: "column",
    gap: astryxTokens.sp1,
  },
  btnActive: {
    backgroundColor: astryxTokens.surfaceAlt,
    borderColor: astryxTokens.accent,
  },
});

export function InstructionsPanel({
  active,
  busy,
  files,
  toolFilter,
  scopeFilter,
  selectedPath,
  editorContent,
  editorDirty,
  hasBackup,
  defaultTemplate,
  diffResult,
  diffKind,
  compareToolA,
  compareToolB,
  standaloneMode,
  onToolFilterChange,
  onScopeFilterChange,
  onSelectFile,
  onRefresh,
  onEditorChange,
  onLoadDefaultTemplate,
  onSaveFile,
  onRestoreBackup,
  onRunDiff,
  onCompareToolsChange,
}: {
  active: boolean;
  busy: boolean;
  files: InstructionFileEntry[];
  toolFilter: string;
  scopeFilter: string;
  selectedPath: string;
  editorContent: string;
  editorDirty: boolean;
  hasBackup: boolean;
  defaultTemplate: string;
  diffResult: DiffResult | null;
  diffKind: string;
  compareToolA: string;
  compareToolB: string;
  standaloneMode: boolean;
  onToolFilterChange: (nextTool: string) => void;
  onScopeFilterChange: (nextScope: string) => void;
  onSelectFile: (filePath: string) => void;
  onRefresh: () => void;
  onEditorChange: (nextText: string) => void;
  onLoadDefaultTemplate: () => void;
  onSaveFile: () => void;
  onRestoreBackup: () => void;
  onRunDiff: (kind: string) => void;
  onCompareToolsChange: (toolA: string, toolB: string) => void;
}): React.ReactElement {
  const [subView, setSubView] = useState<"edit" | "diff">("edit");
  const [ruleSearch, setRuleSearch] = useState<string>("");

  const filteredFiles = useMemo((): InstructionFileEntry[] => {
    return files.filter((item) => {
      if (scopeFilter === "existing") {
        return item.exists;
      }
      if (scopeFilter === "workspace" || scopeFilter === "global") {
        return item.scope === scopeFilter;
      }
      return true;
    });
  }, [files, scopeFilter]);

  const selectedMeta = useMemo(
    (): InstructionFileEntry | undefined =>
      filteredFiles.find((f) => f.path === selectedPath) || files.find((f) => f.path === selectedPath),
    [filteredFiles, files, selectedPath]
  );

  const filteredRuleBreakdown = useMemo(() => {
    const rows = diffResult?.rule_breakdown || [];
    const query = ruleSearch.trim().toLowerCase();
    if (!query) {
      return rows;
    }
    return rows.filter(
      (row) =>
        String(row.code).includes(query) ||
        row.category.toLowerCase().includes(query) ||
        row.summary.toLowerCase().includes(query) ||
        row.state.toLowerCase().includes(query)
    );
  }, [diffResult, ruleSearch]);

  const panelSx = stylex.props(!active && styles.hidden);
  const panelClass = [active ? "ui-mask-reveal" : "hidden", panelSx.className].filter(Boolean).join(" ") || undefined;

  return (
    <section id="panel-instructions" role="tabpanel" aria-labelledby="tab-instructions" className={panelClass} style={panelSx.style}>
      {active ? (
        <div {...stylex.props(styles.stack)}>
        <div {...stylex.props(styles.controlsGrid)}>
          <div {...stylex.props(styles.fieldCol)}>
            <label htmlFor="instructionToolSelect">AI Assistant</label>
            <select
              data-testid="instructions.tool_select"
              id="instructionToolSelect"
              disabled={busy}
              value={toolFilter}
              onChange={(ev): void => onToolFilterChange(ev.target.value)}
              {...stylex.props(styles.fullWidth)}
            >
              <option value="all">All AI Assistants</option>
              {TOOL_LABELS.map((item) => (
                <option key={item.key} value={item.key}>
                  {item.label}
                </option>
              ))}
            </select>
          </div>
          <div {...stylex.props(styles.fieldCol)}>
            <label htmlFor="instructionScopeSelect">File Filter</label>
            <select
              data-testid="instructions.scope_select"
              id="instructionScopeSelect"
              disabled={busy}
              value={scopeFilter}
              onChange={(ev): void => onScopeFilterChange(ev.target.value)}
              {...stylex.props(styles.fullWidth)}
            >
              <option value="all">All Instruction Locations</option>
              <option value="existing">Only Existing Files</option>
              <option value="workspace">This Project (Workspace)</option>
              <option value="global">Global (Your Computer)</option>
            </select>
          </div>
        </div>

        <div {...stylex.props(styles.rowFlex)}>
          <div {...stylex.props(styles.fieldCol, { flex: "1 1 16rem" } as never)}>
            <label htmlFor="instructionFileSelect">Instruction File ({filteredFiles.length} found)</label>
            <select
              data-testid="instructions.file_select"
              id="instructionFileSelect"
              disabled={busy || filteredFiles.length === 0}
              value={selectedPath}
              onChange={(ev): void => onSelectFile(ev.target.value)}
              {...stylex.props(styles.fullWidth)}
            >
              {filteredFiles.length === 0 ? (
                <option value="">No instruction files match filter</option>
              ) : (
                filteredFiles.map((item) => (
                  <option key={item.id} value={item.path}>
                    {item.tool_name} ({item.scope}) - {item.display_path} {item.exists ? `[${item.line_count} lines]` : "[not created]"}
                  </option>
                ))
              )}
            </select>
          </div>
          <button
            type="button"
            data-testid="instructions.refresh_btn"
            disabled={busy}
            onClick={onRefresh}
          >
            Scan Files
          </button>
        </div>

        {selectedMeta ? (
          <p {...stylex.props(styles.metaNote)}>
            <strong>{selectedMeta.tool_name}</strong> ({selectedMeta.scope}) at <code>{selectedMeta.path}</code>
            {selectedMeta.exists
              ? ` | ${selectedMeta.line_count} lines | ${selectedMeta.matches_shipped ? "Matches shipped template" : "Customized"}`
              : " | Not created yet (edit and save to create)"}
            {editorDirty ? " | Unsaved edits" : ""}
          </p>
        ) : standaloneMode ? (
          <p {...stylex.props(styles.metaNote)}>
            Browser static mode cannot scan local disk directly. Launch `adt gui` locally or paste a Desktop Host-Bridge URL under More options.
          </p>
        ) : null}

        <div {...stylex.props(styles.rowFlex)}>
          <button
            type="button"
            data-testid="instructions.view_edit"
            disabled={busy}
            onClick={(): void => setSubView("edit")}
            {...stylex.props(subView === "edit" && styles.btnActive)}
          >
            Edit &amp; Live Preview
          </button>
          <button
            type="button"
            data-testid="instructions.view_diff"
            disabled={busy}
            onClick={(): void => {
              setSubView("diff");
              onRunDiff(diffKind);
            }}
            {...stylex.props(subView === "diff" && styles.btnActive)}
          >
            Compare &amp; Diff
          </button>
          {subView === "edit" ? (
            <>
              <button
                type="button"
                data-testid="instructions.load_template_btn"
                disabled={busy || !defaultTemplate}
                onClick={onLoadDefaultTemplate}
              >
                Load Shipped Template
              </button>
              <button
                type="button"
                data-testid="instructions.restore_btn"
                disabled={busy || !hasBackup}
                onClick={onRestoreBackup}
              >
                Restore Backup
              </button>
              <button
                type="button"
                data-testid="instructions.save_btn"
                className="ui-btn-primary ui-pulse-confirm"
                disabled={busy || !selectedPath || standaloneMode}
                onClick={onSaveFile}
              >
                Save Changes
              </button>
            </>
          ) : null}
        </div>

        {subView === "edit" ? (
          <div {...stylex.props(styles.splitEditor)}>
            <div {...stylex.props(styles.fieldCol)}>
              <label htmlFor="instructionEditorInput">Markdown / Rule Editor</label>
              <textarea
                data-testid="instructions.editor_textarea"
                id="instructionEditorInput"
                disabled={busy}
                value={editorContent}
                placeholder="Select an instruction file above or click Load Shipped Template to start editing..."
                onChange={(ev): void => onEditorChange(ev.target.value)}
                {...stylex.props(styles.textarea)}
              />
            </div>
            <div {...stylex.props(styles.fieldCol)}>
              <span>
                <strong>Live Preview</strong>
              </span>
              <RubberBandScroll>
                <div id="instructionLivePreview" {...stylex.props(styles.previewPane)}>
                  <MarkdownPreview content={editorContent} />
                </div>
              </RubberBandScroll>
            </div>
          </div>
        ) : (
          <div {...stylex.props(styles.stack)}>
            <div {...stylex.props(styles.rowFlex)}>
              <div {...stylex.props(styles.fieldCol, { flex: "1 1 16rem" } as never)}>
                <label htmlFor="diffKindSelect">What to Compare</label>
                <select
                  data-testid="instructions.diff_kind_select"
                  id="diffKindSelect"
                  disabled={busy}
                  value={diffKind}
                  onChange={(ev): void => onRunDiff(ev.target.value)}
                  {...stylex.props(styles.fullWidth)}
                >
                  <option value="template">Selected File vs Shipped Default Template</option>
                  <option value="starter">Selected File vs Starter Template</option>
                  <option value="linter_custom">Your Custom Linter Rules vs Shipped Example</option>
                  <option value="profile_rules">Active Profile &amp; 155 Linter Rules vs Defaults</option>
                  <option value="tool_compare">Compare Two AI Assistants</option>
                </select>
              </div>
              <button
                type="button"
                data-testid="instructions.run_diff_btn"
                disabled={busy}
                onClick={(): void => onRunDiff(diffKind)}
              >
                Refresh Diff
              </button>
            </div>

            {diffKind === "tool_compare" ? (
              <div {...stylex.props(styles.controlsGrid)}>
                <div {...stylex.props(styles.fieldCol)}>
                  <label htmlFor="compareToolASelect">First Assistant</label>
                  <select
                    data-testid="instructions.compare_a_select"
                    id="compareToolASelect"
                    disabled={busy}
                    value={compareToolA}
                    onChange={(ev): void => onCompareToolsChange(ev.target.value, compareToolB)}
                  >
                    {TOOL_LABELS.map((item) => (
                      <option key={item.key} value={item.key}>
                        {item.label}
                      </option>
                    ))}
                  </select>
                </div>
                <div {...stylex.props(styles.fieldCol)}>
                  <label htmlFor="compareToolBSelect">Second Assistant</label>
                  <select
                    data-testid="instructions.compare_b_select"
                    id="compareToolBSelect"
                    disabled={busy}
                    value={compareToolB}
                    onChange={(ev): void => onCompareToolsChange(compareToolA, ev.target.value)}
                  >
                    {TOOL_LABELS.map((item) => (
                      <option key={item.key} value={item.key}>
                        {item.label}
                      </option>
                    ))}
                  </select>
                </div>
              </div>
            ) : null}

            {diffResult ? (
              <>
                <p {...stylex.props(styles.metaNote)}>
                  <strong>{diffResult.title}</strong> | +{diffResult.stats.added} added, -{diffResult.stats.removed} removed
                  {diffResult.identical ? " (Identical to shipped default)" : ""}
                </p>
                <RubberBandScroll>
                  <div id="diffOutputPane" {...stylex.props(styles.diffPane)}>
                    {diffResult.identical ? (
                      <p {...stylex.props(styles.metaNote)}>No differences found. Active configuration matches shipped defaults.</p>
                    ) : (
                      diffResult.lines.map((line, lineIdx) => {
                        const lineStyle =
                          line.type === "add"
                            ? styles.diffAdd
                            : line.type === "del"
                            ? styles.diffDel
                            : line.type === "hunk"
                            ? styles.diffHunk
                            : line.type === "meta"
                            ? styles.diffMeta
                            : undefined;
                        return (
                          <div key={`diff-${lineIdx}`} {...stylex.props(styles.diffLine, lineStyle)}>
                            {line.text || " "}
                          </div>
                        );
                      })
                    )}
                  </div>
                </RubberBandScroll>

                {diffResult.rule_breakdown && diffResult.rule_breakdown.length > 0 ? (
                  <div {...stylex.props(styles.stack)}>
                    <div {...stylex.props(styles.fieldCol)}>
                      <label htmlFor="ruleBreakdownSearch">
                        Linter Rules Status ({diffResult.profile_summary?.active_rule_count ?? 0}/
                        {diffResult.profile_summary?.total_rule_count ?? diffResult.rule_breakdown.length} active)
                      </label>
                      <input
                        data-testid="instructions.rule_filter_input"
                        id="ruleBreakdownSearch"
                        type="text"
                        disabled={busy}
                        placeholder="Search rule number, category, or status (active, disabled)"
                        value={ruleSearch}
                        onChange={(ev): void => setRuleSearch(ev.target.value)}
                      />
                    </div>
                    <RubberBandScroll>
                      <div {...stylex.props(styles.ruleList)}>
                        {filteredRuleBreakdown.slice(0, 60).map((row) => (
                          <div key={`rule-${row.code}`} {...stylex.props(styles.ruleRow)}>
                            <strong>
                              Rule {row.code} [{row.state.replace(/_/g, " ")}]
                            </strong>{" "}
                            <span>
                              ({row.category}) {row.summary}
                            </span>
                          </div>
                        ))}
                      </div>
                    </RubberBandScroll>
                  </div>
                ) : null}
              </>
            ) : (
              <p {...stylex.props(styles.metaNote)}>Select a comparison type and click Refresh Diff.</p>
            )}
          </div>
        )}
      </div>
      ) : null}
    </section>
  );
}
