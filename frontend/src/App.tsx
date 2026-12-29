import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import * as stylex from "@stylexjs/stylex";
import {
  AppShell,
  ErrorBanner,
  RubberBandScroll,
  SplitPaneLayout,
  ThemeToggle,
  ToolbarWithDisclosure,
  useConfirmPulse,
} from "@dontkwo/astryx-ui";
import { astryxTokens } from "@dontkwo/astryx-ui/tokens.stylex";
import { CatalogDialog } from "./CatalogDialog";
import { ExplainerPanel } from "./ExplainerPanel";
import { InstructionsPanel } from "./InstructionsPanel";
import { FeaturesPanel, HooksPanel, ProfilePanel, ToolsPanel } from "./Panels";
import { TARGET_LABELS, TOOL_LABELS } from "./ruleCatalog";
import {
  type DiffResult,
  type ExplainResult,
  type GuiState,
  type InstructionFileEntry,
  type InstructionReadResult,
  type TabKey,
  TAB_ORDER,
  buildTomlConfig,
  isStandaloneStaticHost,
} from "./types";

const TOOL_KEYS = TOOL_LABELS.map((item) => item.key);
const TARGET_KEYS = TARGET_LABELS.map((item) => item.key);

const DEFAULT_STATE: GuiState = {
  workspace: ".",
  scope: "workspace",
  write_mode: "append",
  profile_level: "strict",
  skip_rules: "",
  tools: Object.fromEntries(TOOL_KEYS.map((key) => [key, true])),
  targets: Object.fromEntries(TARGET_KEYS.map((key) => [key, true])),
  mcp_enabled: true,
  mcp_server_name: "ai-dev-tools",
  skills_enabled: true,
  skill_bundle: "all",
  git_hook_enabled: true,
  git_pre_push_enabled: true,
  git_hook_command: "uv run --no-project python scripts/ai_linter.py . --diff",
};

const styles = stylex.create({
  workspaceStrip: {
    display: "flex",
    flexDirection: "column",
    gap: astryxTokens.sp2,
    paddingBottom: astryxTokens.sp3,
    borderBottomWidth: astryxTokens.borderW,
    borderBottomStyle: "solid",
    borderBottomColor: astryxTokens.border,
  },
  rowFlex: {
    display: "flex",
    flexWrap: "wrap",
    alignItems: "center",
    gap: astryxTokens.sp2,
    minWidth: 0,
    maxWidth: "100%",
  },
  growInput: {
    flex: astryxTokens.growInputFlex,
    minWidth: 0,
    maxWidth: "100%",
  },
  tabBar: {
    display: "flex",
    flexWrap: "wrap",
    alignItems: "center",
    gap: astryxTokens.sp2,
    paddingBottom: astryxTokens.sp3,
    marginBottom: astryxTokens.sp3,
    borderBottomWidth: astryxTokens.borderW,
    borderBottomStyle: "solid",
    borderBottomColor: astryxTokens.border,
  },
  tabBtn: {
    borderColor: "transparent",
  },
  tabBtnActive: {
    backgroundColor: astryxTokens.surfaceAlt,
    borderColor: astryxTokens.border,
  },
  rightColumn: {
    display: "flex",
    flexDirection: "column",
    gap: astryxTokens.sp3,
    minWidth: 0,
    maxWidth: "100%",
  },
  previewBox: {
    margin: 0,
    padding: astryxTokens.sp3,
    backgroundColor: astryxTokens.bg,
    borderWidth: astryxTokens.borderW,
    borderStyle: "solid",
    borderColor: astryxTokens.border,
    borderRadius: astryxTokens.radius,
    fontFamily: '"JetBrains Mono", "Cascadia Mono", Consolas, monospace',
    fontSize: astryxTokens.textSm,
    maxHeight: astryxTokens.previewMax,
    maxWidth: "100%",
    overscrollBehavior: "contain",
    whiteSpace: "pre-wrap",
    wordBreak: "break-word",
  },
  hidden: {
    display: "none",
  },
});

export function App(): React.ReactElement {
  const [theme, setTheme] = useState<"dark" | "light">(() =>
    window.localStorage.getItem("adt_theme") === "light" ? "light" : "dark"
  );
  const [guiState, setGuiState] = useState<GuiState>(DEFAULT_STATE);
  const [activeTab, setActiveTab] = useState<TabKey>("tools");
  const [busy, setBusy] = useState<boolean>(false);
  const [stateReady, setStateReady] = useState<boolean>(false);
  const [statusText, setStatusText] = useState<string>("Ready");
  const [statusError, setStatusError] = useState<boolean>(false);
  const [showRetry, setShowRetry] = useState<boolean>(false);
  const [previewText, setPreviewText] = useState<string>(
    "Click Preview Changes to calculate workspace diffs."
  );
  const [previewFresh, setPreviewFresh] = useState<boolean>(false);
  const [hasPreviewRun, setHasPreviewRun] = useState<boolean>(false);
  const [bridgeUrl, setBridgeUrl] = useState<string>("");
  const [csrfToken, setCsrfToken] = useState<string>("");
  const [catalogOpen, setCatalogOpen] = useState<boolean>(false);
  const [copiedToml, setCopiedToml] = useState<boolean>(false);
  const [instructionFiles, setInstructionFiles] = useState<InstructionFileEntry[]>([]);
  const [toolFilter, setToolFilter] = useState<string>("all");
  const [scopeFilter, setScopeFilter] = useState<string>("all");
  const [selectedInstructionPath, setSelectedInstructionPath] = useState<string>("");
  const [editorContent, setEditorContent] = useState<string>("");
  const [savedEditorContent, setSavedEditorContent] = useState<string>("");
  const [hasBackup, setHasBackup] = useState<boolean>(false);
  const [defaultTemplate, setDefaultTemplate] = useState<string>("");
  const [diffResult, setDiffResult] = useState<DiffResult | null>(null);
  const [diffKind, setDiffKind] = useState<string>("template");
  const [compareToolA, setCompareToolA] = useState<string>("claude");
  const [compareToolB, setCompareToolB] = useState<string>("antigravity");
  const [explanation, setExplanation] = useState<ExplainResult | null>(null);
  const { pulsing, triggerPulse } = useConfirmPulse();

  const tabRefs = useRef<Record<TabKey, HTMLButtonElement | null>>({
    tools: null,
    profile: null,
    features: null,
    hooks: null,
    instructions: null,
    explainer: null,
  });

  const apiBase = useMemo((): string => bridgeUrl.trim().replace(/\/$/, ""), [bridgeUrl]);

  useEffect(() => {
    document.documentElement.setAttribute("data-theme", theme);
    window.localStorage.setItem("adt_theme", theme);
  }, [theme]);

  const markPreviewStale = useCallback((): void => {
    setPreviewFresh(false);
    setHasPreviewRun((wasRun) => {
      if (wasRun) {
        setPreviewText((prev) =>
          prev.includes("[Stale preview - click Preview Changes to refresh]")
            ? prev
            : `[Stale preview - click Preview Changes to refresh]\n\n${prev}`
        );
      }
      return wasRun;
    });
  }, []);

  const updateField = useCallback(
    (updater: (prev: GuiState) => GuiState): void => {
      setGuiState((prev) => updater(prev));
      markPreviewStale();
    },
    [markPreviewStale]
  );

  const loadInitialState = useCallback(async (): Promise<void> => {
    if (isStandaloneStaticHost() && !apiBase) {
      setStateReady(true);
      setStatusText("Standalone Studio ready (.aitools.toml export)");
      setStatusError(false);
      setShowRetry(false);
      return;
    }
    setBusy(true);
    try {
      const resp = await fetch(`${apiBase}/api/state`);
      const payload = (await resp.json()) as {
        ok?: boolean;
        state?: GuiState;
        token?: string;
        error?: string;
      };
      if (!resp.ok || !payload.ok || !payload.state) {
        throw new Error(payload.error || `HTTP ${resp.status}`);
      }
      if (payload.token) {
        setCsrfToken(payload.token);
      }
      setGuiState(payload.state);
      setStateReady(true);
      setStatusText("Ready");
      setStatusError(false);
      setShowRetry(false);
    } catch (err: unknown) {
      setStatusText(err instanceof Error ? err.message : "Failed to load state");
      setStatusError(true);
      setShowRetry(true);
    } finally {
      setBusy(false);
    }
  }, [apiBase]);

  const loadInitialStateRef = useRef(loadInitialState);
  loadInitialStateRef.current = loadInitialState;

  useEffect(() => {
    (window as unknown as Record<string, unknown>).loadInitialState = loadInitialState;
  }, [loadInitialState]);

  useEffect(() => {
    void loadInitialStateRef.current();
  }, []);

  const postHeaders = useMemo(
    (): Record<string, string> => ({
      "Content-Type": "application/json",
      ...(csrfToken ? { "X-ADT-Token": csrfToken } : {}),
    }),
    [csrfToken]
  );

  const loadSelectedInstruction = useCallback(
    async (filePath: string, wsOverride?: string): Promise<void> => {
      if (!filePath || (isStandaloneStaticHost() && !apiBase)) {
        return;
      }
      setBusy(true);
      try {
        const resp = await fetch(`${apiBase}/api/instructions/read`, {
          method: "POST",
          headers: postHeaders,
          body: JSON.stringify({ workspace: wsOverride || guiState.workspace, path: filePath }),
        });
        const payload = (await resp.json()) as { ok?: boolean; error?: string } & Partial<InstructionReadResult>;
        if (!resp.ok || !payload.ok) {
          throw new Error(payload.error || `HTTP ${resp.status}`);
        }
        const initialText = payload.exists ? payload.content || "" : payload.default_template || "";
        setSelectedInstructionPath(payload.path || filePath);
        setEditorContent(initialText);
        setSavedEditorContent(initialText);
        setHasBackup(Boolean(payload.has_backup));
        setDefaultTemplate(payload.default_template || "");
        setStatusText(`Loaded ${payload.path || filePath}`);
        setStatusError(false);
      } catch (err: unknown) {
        setStatusText(err instanceof Error ? err.message : "Failed to read instruction file");
        setStatusError(true);
      } finally {
        setBusy(false);
      }
    },
    [apiBase, guiState.workspace, postHeaders]
  );

  const loadInstructionsList = useCallback(
    async (nextTool?: string): Promise<void> => {
      if (isStandaloneStaticHost() && !apiBase) {
        return;
      }
      const chosenTool = nextTool ?? toolFilter;
      setBusy(true);
      try {
        const qs = new URLSearchParams({
          workspace: guiState.workspace,
          tool: chosenTool,
        });
        const resp = await fetch(`${apiBase}/api/instructions?${qs.toString()}`);
        const payload = (await resp.json()) as {
          ok?: boolean;
          files?: InstructionFileEntry[];
          error?: string;
        };
        if (!resp.ok || !payload.ok || !payload.files) {
          throw new Error(payload.error || `HTTP ${resp.status}`);
        }
        setInstructionFiles(payload.files);
        const preferred =
          payload.files.find((f) => f.exists && f.scope === "workspace") ||
          payload.files.find((f) => f.exists) ||
          payload.files[0];
        if (preferred) {
          const readResp = await fetch(`${apiBase}/api/instructions/read`, {
            method: "POST",
            headers: postHeaders,
            body: JSON.stringify({ workspace: guiState.workspace, path: preferred.path }),
          });
          const readPayload = (await readResp.json()) as { ok?: boolean; error?: string } & Partial<InstructionReadResult>;
          if (readResp.ok && readPayload.ok) {
            const initialText = readPayload.exists ? readPayload.content || "" : readPayload.default_template || "";
            setSelectedInstructionPath(preferred.path);
            setEditorContent(initialText);
            setSavedEditorContent(initialText);
            setHasBackup(Boolean(readPayload.has_backup));
            setDefaultTemplate(readPayload.default_template || "");
          }
        } else {
          setSelectedInstructionPath("");
          setEditorContent("");
          setSavedEditorContent("");
        }
        setStatusError(false);
      } catch (err: unknown) {
        setStatusText(err instanceof Error ? err.message : "Failed to scan instruction files");
        setStatusError(true);
      } finally {
        setBusy(false);
      }
    },
    [apiBase, guiState.workspace, postHeaders, selectedInstructionPath, toolFilter]
  );

  const loadExplanation = useCallback(async (): Promise<void> => {
    if (isStandaloneStaticHost() && !apiBase) {
      return;
    }
    setBusy(true);
    try {
      const qs = new URLSearchParams({ workspace: guiState.workspace });
      const resp = await fetch(`${apiBase}/api/explain?${qs.toString()}`);
      const payload = (await resp.json()) as {
        ok?: boolean;
        explanation?: ExplainResult;
        error?: string;
      };
      if (!resp.ok || !payload.ok || !payload.explanation) {
        throw new Error(payload.error || `HTTP ${resp.status}`);
      }
      setExplanation(payload.explanation);
      setStatusError(false);
    } catch (err: unknown) {
      setStatusText(err instanceof Error ? err.message : "Failed to load AI overview");
      setStatusError(true);
    } finally {
      setBusy(false);
    }
  }, [apiBase, guiState.workspace]);

  const handleSaveInstruction = async (): Promise<void> => {
    if (!selectedInstructionPath || (isStandaloneStaticHost() && !apiBase)) {
      return;
    }
    if (!window.confirm(`Save changes to ${selectedInstructionPath}? Existing files receive a .bak backup automatically.`)) {
      setStatusText("Save cancelled");
      setStatusError(false);
      return;
    }
    setBusy(true);
    try {
      const resp = await fetch(`${apiBase}/api/instructions/save`, {
        method: "POST",
        headers: postHeaders,
        body: JSON.stringify({
          workspace: guiState.workspace,
          path: selectedInstructionPath,
          content: editorContent,
        }),
      });
      const payload = (await resp.json()) as { ok?: boolean; backup_path?: string; error?: string };
      if (!resp.ok || !payload.ok) {
        throw new Error(payload.error || `HTTP ${resp.status}`);
      }
      setSavedEditorContent(editorContent);
      if (payload.backup_path) {
        setHasBackup(true);
      }
      setStatusText(`Saved ${selectedInstructionPath}`);
      setStatusError(false);
      triggerPulse();
      void loadInstructionsList();
    } catch (err: unknown) {
      setStatusText(err instanceof Error ? err.message : "Save failed");
      setStatusError(true);
    } finally {
      setBusy(false);
    }
  };

  const handleRestoreBackup = async (): Promise<void> => {
    if (!selectedInstructionPath || (isStandaloneStaticHost() && !apiBase)) {
      return;
    }
    if (!window.confirm(`Restore the latest .bak backup for ${selectedInstructionPath}?`)) {
      return;
    }
    setBusy(true);
    try {
      const resp = await fetch(`${apiBase}/api/instructions/restore`, {
        method: "POST",
        headers: postHeaders,
        body: JSON.stringify({ workspace: guiState.workspace, path: selectedInstructionPath }),
      });
      const payload = (await resp.json()) as { ok?: boolean; content?: string; error?: string };
      if (!resp.ok || !payload.ok) {
        throw new Error(payload.error || `HTTP ${resp.status}`);
      }
      const restored = payload.content || "";
      setEditorContent(restored);
      setSavedEditorContent(restored);
      setStatusText(`Restored backup for ${selectedInstructionPath}`);
      setStatusError(false);
      triggerPulse();
    } catch (err: unknown) {
      setStatusText(err instanceof Error ? err.message : "Restore failed");
      setStatusError(true);
    } finally {
      setBusy(false);
    }
  };

  const handleRunDiff = async (
    kind: string,
    toolAOverride?: string,
    toolBOverride?: string
  ): Promise<void> => {
    setDiffKind(kind);
    if (isStandaloneStaticHost() && !apiBase) {
      setStatusText("Live file diffing requires Desktop mode or a Host-Bridge URL.");
      return;
    }
    setBusy(true);
    try {
      const resp = await fetch(`${apiBase}/api/diff`, {
        method: "POST",
        headers: postHeaders,
        body: JSON.stringify({
          workspace: guiState.workspace,
          kind,
          path: selectedInstructionPath,
          tool_a: toolAOverride || compareToolA,
          tool_b: toolBOverride || compareToolB,
          profile: guiState.profile_level,
        }),
      });
      const payload = (await resp.json()) as { ok?: boolean; diff?: DiffResult; error?: string };
      if (!resp.ok || !payload.ok || !payload.diff) {
        throw new Error(payload.error || `HTTP ${resp.status}`);
      }
      setDiffResult(payload.diff);
      setStatusText(`Diff ready: ${payload.diff.title}`);
      setStatusError(false);
      triggerPulse();
    } catch (err: unknown) {
      setStatusText(err instanceof Error ? err.message : "Diff failed");
      setStatusError(true);
    } finally {
      setBusy(false);
    }
  };

  const handleDeletePlan = async (planPath: string): Promise<void> => {
    if (isStandaloneStaticHost() && !apiBase) {
      return;
    }
    if (!window.confirm(`Delete temporary plan ${planPath}?`)) {
      return;
    }
    setBusy(true);
    try {
      const resp = await fetch(`${apiBase}/api/plans/delete`, {
        method: "POST",
        headers: postHeaders,
        body: JSON.stringify({ workspace: guiState.workspace, path: planPath, force: true }),
      });
      const payload = (await resp.json()) as { ok?: boolean; error?: string };
      if (!resp.ok || !payload.ok) {
        throw new Error(payload.error || `HTTP ${resp.status}`);
      }
      setStatusText("Deleted temporary plan.");
      setStatusError(false);
      triggerPulse();
      void loadExplanation();
    } catch (err: unknown) {
      setStatusText(err instanceof Error ? err.message : "Failed to delete plan");
      setStatusError(true);
    } finally {
      setBusy(false);
    }
  };

  const handleTabKeyDown = (ev: React.KeyboardEvent<HTMLButtonElement>, currentKey: TabKey): void => {
    const idx = TAB_ORDER.indexOf(currentKey);
    if (ev.key === "ArrowRight") {
      ev.preventDefault();
      const nextKey = TAB_ORDER[(idx + 1) % TAB_ORDER.length];
      setActiveTab(nextKey);
      tabRefs.current[nextKey]?.focus();
    } else if (ev.key === "ArrowLeft") {
      ev.preventDefault();
      const prevKey = TAB_ORDER[(idx - 1 + TAB_ORDER.length) % TAB_ORDER.length];
      setActiveTab(prevKey);
      tabRefs.current[prevKey]?.focus();
    }
  };

  const handleBrowse = async (): Promise<void> => {
    if (isStandaloneStaticHost() && !apiBase) {
      setStatusText("Local folder browsing requires Desktop mode or a Host-Bridge URL.");
      setStatusError(false);
      return;
    }
    setBusy(true);
    try {
      const resp = await fetch(`${apiBase}/api/browse`, { method: "POST", headers: postHeaders, body: "{}" });
      const payload = (await resp.json()) as { ok?: boolean; cancelled?: boolean; state?: GuiState; error?: string };
      if (!resp.ok) {
        throw new Error(payload.error || `HTTP ${resp.status}`);
      }
      if (payload.ok && !payload.cancelled && payload.state) {
        setGuiState(payload.state);
        markPreviewStale();
        setStatusText("Workspace folder updated.");
        setStatusError(false);
        triggerPulse();
      }
    } catch (err: unknown) {
      setStatusText(err instanceof Error ? err.message : "Browse failed");
      setStatusError(true);
    } finally {
      setBusy(false);
    }
  };

  const handleAutoDetect = async (): Promise<void> => {
    if (isStandaloneStaticHost() && !apiBase) {
      setStatusText("Auto-detected browser preset.");
      triggerPulse();
      return;
    }
    setBusy(true);
    try {
      const resp = await fetch(`${apiBase}/api/detect`, {
        method: "POST",
        headers: postHeaders,
        body: JSON.stringify(guiState),
      });
      const payload = (await resp.json()) as { ok?: boolean; state?: GuiState; summary?: string; error?: string };
      if (!resp.ok || !payload.ok || !payload.state) {
        throw new Error(payload.error || `HTTP ${resp.status}`);
      }
      setGuiState(payload.state);
      markPreviewStale();
      setStatusText(`Auto-detect: ${payload.summary || "done"}`);
      setStatusError(false);
      triggerPulse();
    } catch (err: unknown) {
      setStatusText(err instanceof Error ? err.message : "Auto-detect failed");
      setStatusError(true);
    } finally {
      setBusy(false);
    }
  };

  const handlePreset = async (presetName: string): Promise<void> => {
    if (isStandaloneStaticHost() && !apiBase) {
      updateField((prev) => ({
        ...prev,
        profile_level: presetName === "minimal" ? "safe" : presetName === "full" ? "strict" : presetName,
        git_hook_enabled: presetName === "full" || presetName === "strict",
        skill_bundle: presetName === "minimal" ? "none" : "all",
        mcp_enabled: presetName !== "minimal",
        skills_enabled: presetName !== "minimal",
      }));
      triggerPulse();
      return;
    }
    setBusy(true);
    try {
      const resp = await fetch(`${apiBase}/api/preset`, {
        method: "POST",
        headers: postHeaders,
        body: JSON.stringify({ name: presetName, state: guiState }),
      });
      const payload = (await resp.json()) as { ok?: boolean; state?: GuiState; error?: string };
      if (!resp.ok || !payload.ok || !payload.state) {
        throw new Error(payload.error || `HTTP ${resp.status}`);
      }
      setGuiState(payload.state);
      markPreviewStale();
      setStatusText(`Preset loaded: ${presetName}`);
      setStatusError(false);
      triggerPulse();
    } catch (err: unknown) {
      setStatusText(err instanceof Error ? err.message : "Preset failed");
      setStatusError(true);
    } finally {
      setBusy(false);
    }
  };

  const handlePreview = async (): Promise<void> => {
    if (isStandaloneStaticHost() && !apiBase) {
      setPreviewText(buildTomlConfig(guiState, TOOL_KEYS, TARGET_KEYS));
      setPreviewFresh(true);
      setHasPreviewRun(true);
      setStatusText("Generated .aitools.toml preview locally.");
      setStatusError(false);
      triggerPulse();
      return;
    }
    setBusy(true);
    try {
      const resp = await fetch(`${apiBase}/api/preview`, {
        method: "POST",
        headers: postHeaders,
        body: JSON.stringify(guiState),
      });
      const payload = (await resp.json()) as { ok?: boolean; preview?: string; error?: string };
      if (!resp.ok || !payload.ok) {
        throw new Error(payload.error || `HTTP ${resp.status}`);
      }
      setPreviewText(payload.preview || "");
      setPreviewFresh(true);
      setHasPreviewRun(true);
      setStatusText("Preview updated");
      setStatusError(false);
      triggerPulse();
    } catch (err: unknown) {
      setStatusText(err instanceof Error ? err.message : "Preview failed");
      setStatusError(true);
      setPreviewFresh(false);
    } finally {
      setBusy(false);
    }
  };

  const handleApply = async (): Promise<void> => {
    if (!previewFresh) {
      setStatusText("Click Preview Changes before applying configuration.");
      setStatusError(true);
      return;
    }
    if (guiState.write_mode === "overwrite" || guiState.scope !== "workspace") {
      if (!window.confirm("Confirm writing or overwriting workspace and global AI configuration files?")) {
        setStatusText("Apply cancelled");
        setStatusError(false);
        return;
      }
    }
    if (isStandaloneStaticHost() && !apiBase) {
      const blob = new Blob([buildTomlConfig(guiState, TOOL_KEYS, TARGET_KEYS)], {
        type: "text/plain;charset=utf-8",
      });
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = ".aitools.toml";
      anchor.click();
      URL.revokeObjectURL(url);
      setStatusText("Exported .aitools.toml");
      setStatusError(false);
      triggerPulse();
      return;
    }
    setBusy(true);
    try {
      const resp = await fetch(`${apiBase}/api/apply`, {
        method: "POST",
        headers: postHeaders,
        body: JSON.stringify(guiState),
      });
      const payload = (await resp.json()) as { ok?: boolean; message?: string; error?: string };
      if (!resp.ok || !payload.ok) {
        throw new Error(payload.error || payload.message || `HTTP ${resp.status}`);
      }
      setStatusText(payload.message || "Applied configuration");
      setStatusError(false);
      triggerPulse();
    } catch (err: unknown) {
      setStatusText(err instanceof Error ? err.message : "Apply failed");
      setStatusError(true);
    } finally {
      setBusy(false);
    }
  };

  const handleUninstall = async (): Promise<void> => {
    if (!window.confirm("Restore backups and remove AI-Dev-Tools workspace hooks and blocks?")) {
      setStatusText("Uninstall cancelled");
      setStatusError(false);
      return;
    }
    if (isStandaloneStaticHost() && !apiBase) {
      setStatusText("Uninstall requires Desktop mode or Host-Bridge URL.");
      return;
    }
    setBusy(true);
    try {
      const resp = await fetch(`${apiBase}/api/uninstall`, {
        method: "POST",
        headers: postHeaders,
        body: JSON.stringify(guiState),
      });
      const payload = (await resp.json()) as { ok?: boolean; message?: string; error?: string };
      if (!resp.ok || !payload.ok) {
        throw new Error(payload.error || payload.message || `HTTP ${resp.status}`);
      }
      setStatusText(payload.message || "Uninstalled configuration");
      setStatusError(false);
      triggerPulse();
    } catch (err: unknown) {
      setStatusText(err instanceof Error ? err.message : "Uninstall failed");
      setStatusError(true);
    } finally {
      setBusy(false);
    }
  };

  const handleShutdown = async (): Promise<void> => {
    setBusy(true);
    try {
      await fetch(`${apiBase}/api/shutdown`, { method: "POST", headers: postHeaders, body: "{}" });
    } catch {
      setStatusText("Closed");
    } finally {
      setBusy(false);
    }
    window.close();
  };

  const handleCopyToml = async (): Promise<void> => {
    try {
      await navigator.clipboard.writeText(buildTomlConfig(guiState, TOOL_KEYS, TARGET_KEYS));
      setCopiedToml(true);
      triggerPulse();
      window.setTimeout(() => setCopiedToml(false), 1200);
    } catch {
      setPreviewText(buildTomlConfig(guiState, TOOL_KEYS, TARGET_KEYS));
    }
  };

  const activeToolCount = useMemo(
    (): number => TOOL_LABELS.filter((item) => guiState.tools[item.key]).length,
    [guiState.tools]
  );

  return (
    <RubberBandScroll>
      <AppShell
        markText="ADT"
        title="AI-Dev-Tools Setup Assistant"
        subtitle="Configure 155 linter rules, 29 skills, MCP settings, and git hooks locally."
        headerActions={
          <>
            <ThemeToggle
              theme={theme}
              testId="main.toggle_theme"
              onToggle={(): void => setTheme((prev) => (prev === "dark" ? "light" : "dark"))}
            />
            <button
              type="button"
              data-testid="main.exit_app"
              data-frequency="rare"
              onClick={(): void => { void handleShutdown(); }}
            >
              Close
            </button>
          </>
        }
      >
        <section {...stylex.props(styles.workspaceStrip)}>
          <div {...stylex.props(styles.rowFlex)}>
            <label htmlFor="workspaceInput">
              <strong>Target Workspace</strong>
            </label>
            <input
              data-testid="main.workspace_input"
              id="workspaceInput"
              type="text"
              disabled={busy}
              aria-label="Target Workspace Path"
              value={guiState.workspace}
              onChange={(ev): void => {
                const nextWs = ev.target.value;
                updateField((prev) => ({ ...prev, workspace: nextWs }));
              }}
              {...stylex.props(styles.growInput)}
            />
            <button
              type="button"
              data-testid="main.browse_workspace"
              id="browseWorkspaceBtn"
              disabled={busy}
              onClick={(): void => { void handleBrowse(); }}
            >
              Browse
            </button>
            <button
              type="button"
              data-testid="main.auto_detect"
              disabled={busy}
              onClick={(): void => { void handleAutoDetect(); }}
            >
              Auto-Detect
            </button>
          </div>
          <div {...stylex.props(styles.rowFlex)} aria-label="Rule Presets">
            <span>
              <strong>Presets:</strong>
            </span>
            {(["full", "strict", "standard", "safe", "minimal"] as const).map((presetName) => (
              <button
                key={presetName}
                type="button"
                data-testid={`main.preset_${presetName}`}
                disabled={busy}
                onClick={(): void => { void handlePreset(presetName); }}
              >
                {presetName[0].toUpperCase() + presetName.slice(1)}
              </button>
            ))}
          </div>
        </section>

        <SplitPaneLayout
          primary={
            <>
              <nav {...stylex.props(styles.tabBar)} role="tablist" aria-label="Configuration Sections">
                {(
                  [
                    ["tools", "AI Assistants"],
                    ["profile", "Linter & Scope"],
                    ["features", "Skills & MCP"],
                    ["hooks", "Git Hooks"],
                    ["instructions", "Instructions & Diff"],
                    ["explainer", "How AIs Work"],
                  ] as Array<[TabKey, string]>
                ).map(([key, label]) => (
                  <button
                    key={key}
                    ref={(elem): void => {
                      tabRefs.current[key] = elem;
                    }}
                    type="button"
                    disabled={busy}
                    data-testid={`main.tab_${key}`}
                    data-frequency="frequent"
                    id={`tab-${key}`}
                    role="tab"
                    aria-selected={activeTab === key}
                    aria-controls={`panel-${key}`}
                    tabIndex={activeTab === key ? 0 : -1}
                    onClick={(): void => {
                      setActiveTab(key);
                      if (key === "instructions" && instructionFiles.length === 0) {
                        void loadInstructionsList();
                      } else if (key === "explainer" && !explanation) {
                        void loadExplanation();
                      }
                    }}
                    onKeyDown={(ev): void => handleTabKeyDown(ev, key)}
                    {...stylex.props(styles.tabBtn, activeTab === key && styles.tabBtnActive)}
                  >
                    {label}
                  </button>
                ))}
              </nav>

              <ToolsPanel
                active={activeTab === "tools"}
                busy={busy}
                stateReady={stateReady}
                guiState={guiState}
                activeToolCount={activeToolCount}
                updateField={updateField}
              />
              <ProfilePanel
                active={activeTab === "profile"}
                busy={busy}
                guiState={guiState}
                updateField={updateField}
              />
              <FeaturesPanel
                active={activeTab === "features"}
                busy={busy}
                guiState={guiState}
                updateField={updateField}
              />
              <HooksPanel
                active={activeTab === "hooks"}
                busy={busy}
                guiState={guiState}
                updateField={updateField}
              />
              <InstructionsPanel
                active={activeTab === "instructions"}
                busy={busy}
                files={instructionFiles}
                toolFilter={toolFilter}
                scopeFilter={scopeFilter}
                selectedPath={selectedInstructionPath}
                editorContent={editorContent}
                editorDirty={editorContent !== savedEditorContent}
                hasBackup={hasBackup}
                defaultTemplate={defaultTemplate}
                diffResult={diffResult}
                diffKind={diffKind}
                compareToolA={compareToolA}
                compareToolB={compareToolB}
                standaloneMode={isStandaloneStaticHost() && !apiBase}
                onToolFilterChange={(nextTool): void => {
                  setToolFilter(nextTool);
                  void loadInstructionsList(nextTool);
                }}
                onScopeFilterChange={setScopeFilter}
                onSelectFile={(path): void => {
                  void loadSelectedInstruction(path);
                }}
                onRefresh={(): void => {
                  void loadInstructionsList();
                }}
                onEditorChange={setEditorContent}
                onLoadDefaultTemplate={(): void => {
                  if (defaultTemplate) {
                    setEditorContent(defaultTemplate);
                    setStatusText("Loaded shipped template into editor (unsaved).");
                    setStatusError(false);
                  }
                }}
                onSaveFile={(): void => {
                  void handleSaveInstruction();
                }}
                onRestoreBackup={(): void => {
                  void handleRestoreBackup();
                }}
                onRunDiff={(kind): void => {
                  void handleRunDiff(kind);
                }}
                onCompareToolsChange={(toolA, toolB): void => {
                  setCompareToolA(toolA);
                  setCompareToolB(toolB);
                  void handleRunDiff("tool_compare", toolA, toolB);
                }}
              />
              <ExplainerPanel
                active={activeTab === "explainer"}
                busy={busy}
                explanation={explanation}
                standaloneMode={isStandaloneStaticHost() && !apiBase}
                onRefresh={(): void => {
                  void loadExplanation();
                }}
                onInspectAssistant={(toolKey): void => {
                  setToolFilter(toolKey);
                  setActiveTab("instructions");
                  void loadInstructionsList(toolKey);
                }}
                onDeletePlan={(planPath): void => {
                  void handleDeletePlan(planPath);
                }}
              />
            </>
          }
          secondary={
            <div {...stylex.props(styles.rightColumn)}>
              <ToolbarWithDisclosure
                primaryActions={[
                  <button
                    key="preview"
                    type="button"
                    data-testid="main.preview_btn"
                    disabled={busy}
                    onClick={(): void => { void handlePreview(); }}
                  >
                    Preview Changes
                  </button>,
                  <button
                    key="apply"
                    type="button"
                    data-testid="main.apply_btn"
                    disabled={busy}
                    data-pulse={pulsing ? "confirmed" : "idle"}
                    className="ui-btn-primary ui-pulse-confirm"
                    onClick={(): void => { void handleApply(); }}
                  >
                    Apply Configuration
                  </button>,
                  <button
                    key="uninstall"
                    type="button"
                    data-testid="main.uninstall_btn"
                    disabled={busy}
                    onClick={(): void => { void handleUninstall(); }}
                  >
                    Uninstall
                  </button>,
                  <button
                    key="catalog"
                    type="button"
                    disabled={busy}
                    data-testid="main.open_catalog"
                    data-frequency="occasional"
                    onClick={(): void => setCatalogOpen(true)}
                  >
                    Rules &amp; Skills Catalog
                  </button>,
                  <button
                    key="retry"
                    type="button"
                    data-testid="main.retry_load"
                    id="retryLoadBtn"
                    onClick={(): void => { void loadInitialState(); }}
                    {...(() => {
                    const retrySx = stylex.props(!showRetry && styles.hidden);
                    return {
                      style: retrySx.style,
                      className: [!showRetry ? "hidden" : "", retrySx.className].filter(Boolean).join(" ") || undefined,
                    };
                  })()}
                  >
                    Retry
                  </button>,
                ]}
                secondaryActions={
                  <>
                    <button
                      type="button"
                      disabled={busy}
                      data-testid="more.copy_toml"
                      onClick={(): void => { void handleCopyToml(); }}
                    >
                      <span>{copiedToml ? "Copied .aitools.toml" : "Copy .aitools.toml"}</span>
                    </button>
                    <input
                      disabled={busy}
                      data-testid="more.bridge_url"
                      type="url"
                      aria-label="Desktop Host-Bridge URL"
                      placeholder="Optional Bridge Host URL (port 8765)"
                      value={bridgeUrl}
                      onChange={(ev): void => setBridgeUrl(ev.target.value)}
                    />
                    <button
                      type="button"
                      disabled={busy}
                      data-testid="more.connect_bridge"
                      onClick={(): void => { void loadInitialState(); }}
                    >
                      Connect Bridge
                    </button>
                  </>
                }
              />

              <ErrorBanner id="statusBanner" message={statusText} isError={statusError} />

              <RubberBandScroll>
                <pre id="previewPanel" data-fresh={previewFresh ? "true" : "false"} {...stylex.props(styles.previewBox)}>
                  {hasPreviewRun || previewText ? previewText : ""}
                </pre>
              </RubberBandScroll>
            </div>
          }
        />

        <CatalogDialog open={catalogOpen} onClose={(): void => setCatalogOpen(false)} />
      </AppShell>
    </RubberBandScroll>
  );
}
