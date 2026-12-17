import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ExpandMorph,
  IconCrossfade,
  MaskRevealDialog,
  MoreOptionsMenu,
  RubberBandScroll,
  useConfirmPulse,
} from "./MotionPrimitives";
import { ACTIVE_SKILLS, RULE_HIGHLIGHTS, TARGET_LABELS, TOOL_LABELS } from "./ruleCatalog";

interface GuiState {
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

type TabKey = "tools" | "profile" | "features" | "hooks";
const TAB_ORDER: TabKey[] = ["tools", "profile", "features", "hooks"];

const DEFAULT_TOOLS: Record<string, boolean> = Object.fromEntries(TOOL_LABELS.map((item) => [item.key, true]));
const DEFAULT_TARGETS: Record<string, boolean> = Object.fromEntries(TARGET_LABELS.map((item) => [item.key, true]));

const DEFAULT_STATE: GuiState = {
  workspace: ".",
  scope: "workspace",
  write_mode: "append",
  profile_level: "strict",
  skip_rules: "",
  tools: DEFAULT_TOOLS,
  targets: DEFAULT_TARGETS,
  mcp_enabled: true,
  mcp_server_name: "ai-dev-tools",
  skills_enabled: true,
  skill_bundle: "all",
  git_hook_enabled: true,
  git_pre_push_enabled: true,
  git_hook_command: "uv run --no-project python scripts/ai_linter.py . --diff",
};

function buildTomlConfig(guiState: GuiState): string {
  const activeTools = TOOL_LABELS.filter((item) => guiState.tools[item.key]).map((item) => `"${item.key}"`);
  const activeTargets = TARGET_LABELS.filter((item) => guiState.targets[item.key]).map((item) => `"${item.key}"`);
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

function isStandaloneStaticHost(): boolean {
  const proto = window.location.protocol;
  const host = window.location.hostname;
  return proto === "file:" || host === "dontkwo.github.io" || host.endsWith(".github.io") || host === "appassets.androidplatform.net";
}

function SunGlyph(): React.ReactElement {
  return (
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
      <circle cx="12" cy="12" r="4" />
      <path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M4.93 19.07l1.41-1.41M17.66 6.34l1.41-1.41" />
    </svg>
  );
}

function MoonGlyph(): React.ReactElement {
  return (
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
      <path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z" />
    </svg>
  );
}

export function App(): React.ReactElement {
  const [theme, setTheme] = useState<"dark" | "light">(() => {
    const saved = window.localStorage.getItem("adt_theme");
    return saved === "light" ? "light" : "dark";
  });
  const [guiState, setGuiState] = useState<GuiState>(DEFAULT_STATE);
  const [activeTab, setActiveTab] = useState<TabKey>("tools");
  const [busy, setBusy] = useState<boolean>(false);
  const [stateReady, setStateReady] = useState<boolean>(false);
  const [statusText, setStatusText] = useState<string>("Ready");
  const [statusError, setStatusError] = useState<boolean>(false);
  const [showRetry, setShowRetry] = useState<boolean>(false);
  const [previewText, setPreviewText] = useState<string>("Click Preview Changes to calculate workspace diffs.");
  const [previewFresh, setPreviewFresh] = useState<boolean>(false);
  const [hasPreviewRun, setHasPreviewRun] = useState<boolean>(false);
  const [bridgeUrl, setBridgeUrl] = useState<string>("");
  const [csrfToken, setCsrfToken] = useState<string>("");
  const [catalogOpen, setCatalogOpen] = useState<boolean>(false);
  const [ruleFilter, setRuleFilter] = useState<string>("");
  const [copiedToml, setCopiedToml] = useState<boolean>(false);
  const { pulsing, triggerPulse } = useConfirmPulse();
  const tabRefs = useRef<Record<TabKey, HTMLButtonElement | null>>({
    tools: null,
    profile: null,
    features: null,
    hooks: null,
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
      const payload = (await resp.json()) as { ok?: boolean; state?: GuiState; token?: string; error?: string };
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
      const msg = err instanceof Error ? err.message : "Failed to load state";
      setStatusText(msg);
      setStatusError(true);
      setShowRetry(true);
    } finally {
      setBusy(false);
    }
  }, [apiBase]);

  useEffect(() => {
    (window as unknown as Record<string, unknown>).loadInitialState = loadInitialState;
    void loadInitialState();
  }, [loadInitialState]);

  const handleToggleTheme = (): void => {
    setTheme((prev) => (prev === "dark" ? "light" : "dark"));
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

  const postHeaders = useMemo(
    (): Record<string, string> => ({
      "Content-Type": "application/json",
      ...(csrfToken ? { "X-ADT-Token": csrfToken } : {}),
    }),
    [csrfToken]
  );

  const handleBrowse = async (): Promise<void> => {
    if (isStandaloneStaticHost() && !apiBase) {
      setStatusText("Local folder browsing requires Desktop mode or a Host-Bridge URL.");
      setStatusError(false);
      return;
    }
    setBusy(true);
    try {
      const resp = await fetch(`${apiBase}/api/browse`, {
        method: "POST",
        headers: postHeaders,
        body: JSON.stringify({}),
      });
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
      setPreviewText(buildTomlConfig(guiState));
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
      const blob = new Blob([buildTomlConfig(guiState)], { type: "text/plain;charset=utf-8" });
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
      await navigator.clipboard.writeText(buildTomlConfig(guiState));
      setCopiedToml(true);
      triggerPulse();
      window.setTimeout(() => setCopiedToml(false), 1200);
    } catch {
      setPreviewText(buildTomlConfig(guiState));
    }
  };

  const activeToolCount = useMemo(
    (): number => TOOL_LABELS.filter((item) => guiState.tools[item.key]).length,
    [guiState.tools]
  );

  const filteredRules = useMemo((): typeof RULE_HIGHLIGHTS => {
    const query = ruleFilter.trim().toLowerCase();
    if (!query) {
      return RULE_HIGHLIGHTS;
    }
    return RULE_HIGHLIGHTS.filter(
      (item) =>
        String(item.code).includes(query) ||
        item.category.toLowerCase().includes(query) ||
        item.summary.toLowerCase().includes(query)
    );
  }, [ruleFilter]);

  return (
    <RubberBandScroll>
      <main className="app-shell">
        <header className="topbar">
          <div className="brand-row">
            <div className="brand-mark" aria-hidden="true">ADT</div>
            <div>
              <h1 className="brand-title">AI-Dev-Tools Setup Assistant</h1>
              <p className="brand-subtitle ui-selectable-text">
                Configure 145 linter rules, 29 skills, MCP server settings, and git hooks locally.
              </p>
            </div>
          </div>
          <div className="row-flex">
            <button type="button" data-testid="main.toggle_theme" disabled={busy} data-frequency="frequent" onClick={handleToggleTheme} aria-label="Toggle Light or Dark Theme">
              <IconCrossfade active={theme === "dark"} whenActive={<SunGlyph />} whenIdle={<MoonGlyph />} label="Theme icon" />
              <span>{theme === "dark" ? "Light theme" : "Dark theme"}</span>
            </button>
            <button type="button" data-testid="main.exit_app" data-frequency="rare" onClick={(): void => { void handleShutdown(); }}>
              Close
            </button>
          </div>
        </header>

        <section className="surface-band">
          <div className="row-flex">
            <label htmlFor="workspaceInput">
              <strong>Target Workspace</strong>
            </label>
            <input
              data-testid="main.workspace_input"
              id="workspaceInput"
              className="grow"
              type="text"
              disabled={busy}
              aria-label="Target Workspace Path"
              value={guiState.workspace}
              onChange={(ev: React.ChangeEvent<HTMLInputElement>): void => {
                const nextWs = ev.target.value;
                updateField((prev) => ({ ...prev, workspace: nextWs }));
              }}
            />
            <button type="button" data-testid="main.browse_workspace" id="browseWorkspaceBtn" disabled={busy} onClick={(): void => { void handleBrowse(); }}>
              Browse
            </button>
            <button type="button" data-testid="main.auto_detect" disabled={busy} onClick={(): void => { void handleAutoDetect(); }}>
              Auto-Detect
            </button>
          </div>

          <div className="row-flex" style={{ marginTop: 12 }} aria-label="Rule Presets">
            <span>
              <strong>Presets:</strong>
            </span>
            <button type="button" data-testid="main.preset_full" disabled={busy} onClick={(): void => { void handlePreset("full"); }}>
              Full
            </button>
            <button type="button" data-testid="main.preset_strict" disabled={busy} onClick={(): void => { void handlePreset("strict"); }}>
              Strict
            </button>
            <button type="button" data-testid="main.preset_standard" disabled={busy} onClick={(): void => { void handlePreset("standard"); }}>
              Standard
            </button>
            <button type="button" data-testid="main.preset_safe" disabled={busy} onClick={(): void => { void handlePreset("safe"); }}>
              Safe
            </button>
            <button type="button" data-testid="main.preset_minimal" disabled={busy} onClick={(): void => { void handlePreset("minimal"); }}>
              Minimal
            </button>
          </div>
        </section>

        <nav className="tabs" role="tablist" aria-label="Configuration Sections">
          <button
            ref={(elem): void => {
              tabRefs.current.tools = elem;
            }}
            type="button"
            disabled={busy}
            data-testid="main.tab_tools"
            data-frequency="frequent"
            id="tab-tools"
            role="tab"
            aria-selected={activeTab === "tools"}
            aria-controls="panel-tools"
            tabIndex={activeTab === "tools" ? 0 : -1}
            className={`tab-btn ${activeTab === "tools" ? "active" : ""}`.trim()}
            onClick={(): void => setActiveTab("tools")}
            onKeyDown={(ev): void => handleTabKeyDown(ev, "tools")}
          >
            AI Assistants
          </button>
          <button
            ref={(elem): void => {
              tabRefs.current.profile = elem;
            }}
            type="button"
            disabled={busy}
            data-testid="main.tab_profile"
            data-frequency="frequent"
            id="tab-profile"
            role="tab"
            aria-selected={activeTab === "profile"}
            aria-controls="panel-profile"
            tabIndex={activeTab === "profile" ? 0 : -1}
            className={`tab-btn ${activeTab === "profile" ? "active" : ""}`.trim()}
            onClick={(): void => setActiveTab("profile")}
            onKeyDown={(ev): void => handleTabKeyDown(ev, "profile")}
          >
            Linter &amp; Scope
          </button>
          <button
            ref={(elem): void => {
              tabRefs.current.features = elem;
            }}
            type="button"
            disabled={busy}
            data-testid="main.tab_features"
            data-frequency="frequent"
            id="tab-features"
            role="tab"
            aria-selected={activeTab === "features"}
            aria-controls="panel-features"
            tabIndex={activeTab === "features" ? 0 : -1}
            className={`tab-btn ${activeTab === "features" ? "active" : ""}`.trim()}
            onClick={(): void => setActiveTab("features")}
            onKeyDown={(ev): void => handleTabKeyDown(ev, "features")}
          >
            Skills &amp; MCP
          </button>
          <button
            ref={(elem): void => {
              tabRefs.current.hooks = elem;
            }}
            type="button"
            disabled={busy}
            data-testid="main.tab_hooks"
            data-frequency="frequent"
            id="tab-hooks"
            role="tab"
            aria-selected={activeTab === "hooks"}
            aria-controls="panel-hooks"
            tabIndex={activeTab === "hooks" ? 0 : -1}
            className={`tab-btn ${activeTab === "hooks" ? "active" : ""}`.trim()}
            onClick={(): void => setActiveTab("hooks")}
            onKeyDown={(ev): void => handleTabKeyDown(ev, "hooks")}
          >
            Git Hooks
          </button>
          <button
            type="button"
            disabled={busy}
            data-testid="main.open_catalog"
            data-frequency="occasional"
            onClick={(): void => setCatalogOpen(true)}
          >
            Rules &amp; Skills Catalog
          </button>
        </nav>

        <section id="panel-tools" role="tabpanel" aria-labelledby="tab-tools" className={`surface-band ui-mask-reveal ${activeTab === "tools" ? "" : "hidden"}`.trim()}>
          <div className="split-grid">
            <div>
              <h2 style={{ marginTop: 0, fontSize: 16 }}>AI Assistants</h2>
              <p
                id="noToolsNotice"
                data-testid="main.no_tools_notice"
                className={`brand-subtitle ui-selectable-text ${activeToolCount > 0 ? "hidden" : ""}`.trim()}
              >
                Choose at least one assistant
              </p>
              <div id="toolsList" className="check-list">
                {stateReady ? TOOL_LABELS.map((item) => (
                  <label key={item.key} className="check-item">
                    <input
                      type="checkbox"
                      disabled={busy}
                      data-testid={`tools.${item.key}`}
                      checked={Boolean(guiState.tools[item.key])}
                      onChange={(ev: React.ChangeEvent<HTMLInputElement>): void => {
                        const checked = ev.target.checked;
                        updateField((prev) => ({
                          ...prev,
                          tools: { ...prev.tools, [item.key]: checked },
                        }));
                      }}
                    />
                    <span>{item.label}</span>
                  </label>
                )) : null}
              </div>
            </div>
            <div>
              <h2 style={{ marginTop: 0, fontSize: 16 }}>Instruction Files</h2>
              <div id="targetsList" className="check-list">
                {TARGET_LABELS.map((item) => (
                  <label key={item.key} className="check-item">
                    <input
                      type="checkbox"
                      disabled={busy}
                      data-testid={`targets.${item.key}`}
                      checked={Boolean(guiState.targets[item.key])}
                      onChange={(ev: React.ChangeEvent<HTMLInputElement>): void => {
                        const checked = ev.target.checked;
                        updateField((prev) => ({
                          ...prev,
                          targets: { ...prev.targets, [item.key]: checked },
                        }));
                      }}
                    />
                    <span>{item.label}</span>
                  </label>
                ))}
              </div>
            </div>
          </div>
        </section>

        <section id="panel-profile" role="tabpanel" aria-labelledby="tab-profile" className={`surface-band ui-mask-reveal ${activeTab === "profile" ? "" : "hidden"}`.trim()}>
          <div className="split-grid">
            <div className="field-stack">
              <h2 style={{ margin: 0, fontSize: 16 }}>Configuration Scope &amp; Mode</h2>
              <div className="field-row">
                <label htmlFor="scopeSelect">Scope</label>
                <select
                  data-testid="profile.scope_select"
                  id="scopeSelect"
                  disabled={busy}
                  value={guiState.scope}
                  onChange={(ev: React.ChangeEvent<HTMLSelectElement>): void => {
                    const nextScope = ev.target.value;
                    updateField((prev) => ({ ...prev, scope: nextScope }));
                  }}
                >
                  <option value="workspace">Workspace (Recommended)</option>
                  <option value="global">Global User Directory</option>
                  <option value="both">Both (Workspace + Global)</option>
                </select>
              </div>
              <div className="field-row">
                <label htmlFor="writeModeSelect">Write Mode</label>
                <select
                  data-testid="profile.write_mode_select"
                  id="writeModeSelect"
                  disabled={busy}
                  value={guiState.write_mode}
                  onChange={(ev: React.ChangeEvent<HTMLSelectElement>): void => {
                    const nextMode = ev.target.value;
                    updateField((prev) => ({ ...prev, write_mode: nextMode }));
                  }}
                >
                  <option value="append">Append (Safe Managed Block)</option>
                  <option value="overwrite">Overwrite (With .bak Backup)</option>
                  <option value="skip">Skip Existing Files</option>
                </select>
              </div>
            </div>
            <div className="field-stack">
              <h2 style={{ margin: 0, fontSize: 16 }}>Strictness Profile</h2>
              <div className="field-row">
                <label htmlFor="profileSelect">Profile Level</label>
                <select
                  data-testid="profile.level_select"
                  id="profileSelect"
                  disabled={busy}
                  value={guiState.profile_level}
                  onChange={(ev: React.ChangeEvent<HTMLSelectElement>): void => {
                    const nextLevel = ev.target.value;
                    updateField((prev) => ({ ...prev, profile_level: nextLevel }));
                  }}
                >
                  <option value="strict">Strict (All 145 Rules)</option>
                  <option value="standard">Standard (Core AST &amp; Hygiene)</option>
                  <option value="safe">Safe (Safety &amp; Secrets Only)</option>
                  <option value="minimal">Minimal (Core Hygiene)</option>
                  <option value="full">Full (Strict + Runtime Evidence)</option>
                </select>
              </div>
              <div className="field-row">
                <label htmlFor="skipRulesInput">Skip Rule Codes</label>
                <input
                  data-testid="profile.skip_input"
                  id="skipRulesInput"
                  type="text"
                  disabled={busy}
                  placeholder="e.g. 10, 38"
                  value={guiState.skip_rules}
                  onChange={(ev: React.ChangeEvent<HTMLInputElement>): void => {
                    const nextSkip = ev.target.value;
                    updateField((prev) => ({ ...prev, skip_rules: nextSkip }));
                  }}
                />
              </div>
            </div>
          </div>
        </section>

        <section id="panel-features" role="tabpanel" aria-labelledby="tab-features" className={`surface-band ui-mask-reveal ${activeTab === "features" ? "" : "hidden"}`.trim()}>
          <div className="split-grid">
            <div className="field-stack">
              <h2 style={{ margin: 0, fontSize: 16 }}>Model Context Protocol (MCP)</h2>
              <label className="check-item">
                <input
                  data-testid="features.mcp_toggle"
                  id="mcpEnabled"
                  type="checkbox"
                  disabled={busy}
                  checked={guiState.mcp_enabled}
                  onChange={(ev: React.ChangeEvent<HTMLInputElement>): void => {
                    const enabled = ev.target.checked;
                    updateField((prev) => ({ ...prev, mcp_enabled: enabled }));
                  }}
                />
                <span>Enable Local MCP Server</span>
              </label>
              <div className="field-row">
                <label htmlFor="mcpNameInput">Server Name</label>
                <input
                  data-testid="features.mcp_name"
                  id="mcpNameInput"
                  type="text"
                  disabled={busy}
                  value={guiState.mcp_server_name}
                  onChange={(ev: React.ChangeEvent<HTMLInputElement>): void => {
                    const nextName = ev.target.value;
                    updateField((prev) => ({ ...prev, mcp_server_name: nextName }));
                  }}
                />
              </div>
            </div>
            <div className="field-stack">
              <h2 style={{ margin: 0, fontSize: 16 }}>Agent Skills</h2>
              <label className="check-item">
                <input
                  data-testid="features.skills_toggle"
                  id="skillsEnabled"
                  type="checkbox"
                  disabled={busy}
                  checked={guiState.skills_enabled}
                  onChange={(ev: React.ChangeEvent<HTMLInputElement>): void => {
                    const enabled = ev.target.checked;
                    updateField((prev) => ({ ...prev, skills_enabled: enabled }));
                  }}
                />
                <span>Install Autonomous Agent Skills</span>
              </label>
              <div className="field-row">
                <label htmlFor="bundleSelect">Skill Bundle</label>
                <select
                  data-testid="features.bundle_select"
                  id="bundleSelect"
                  disabled={busy}
                  value={guiState.skill_bundle}
                  onChange={(ev: React.ChangeEvent<HTMLSelectElement>): void => {
                    const nextBundle = ev.target.value;
                    updateField((prev) => ({ ...prev, skill_bundle: nextBundle }));
                  }}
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

        <section id="panel-hooks" role="tabpanel" aria-labelledby="tab-hooks" className={`surface-band ui-mask-reveal ${activeTab === "hooks" ? "" : "hidden"}`.trim()}>
          <div className="field-stack">
            <h2 style={{ margin: 0, fontSize: 16 }}>Git Hooks &amp; Linter Command</h2>
            <div className="split-grid">
              <label className="check-item">
                <input
                  data-testid="hooks.pre_commit_toggle"
                  id="preCommitToggle"
                  type="checkbox"
                  disabled={busy}
                  checked={guiState.git_hook_enabled}
                  onChange={(ev: React.ChangeEvent<HTMLInputElement>): void => {
                    const enabled = ev.target.checked;
                    updateField((prev) => ({ ...prev, git_hook_enabled: enabled }));
                  }}
                />
                <span>Enable Git pre-commit lint gate</span>
              </label>
              <label className="check-item">
                <input
                  data-testid="hooks.pre_push_toggle"
                  id="prePushToggle"
                  type="checkbox"
                  disabled={busy}
                  checked={guiState.git_pre_push_enabled}
                  onChange={(ev: React.ChangeEvent<HTMLInputElement>): void => {
                    const enabled = ev.target.checked;
                    updateField((prev) => ({ ...prev, git_pre_push_enabled: enabled }));
                  }}
                />
                <span>Enable Git pre-push safety gate</span>
              </label>
            </div>
            <div className="field-row">
              <label htmlFor="cmdInput">Hook Command</label>
              <input
                data-testid="hooks.cmd_input"
                id="cmdInput"
                type="text"
                disabled={busy}
                value={guiState.git_hook_command}
                onChange={(ev: React.ChangeEvent<HTMLInputElement>): void => {
                  const nextCmd = ev.target.value;
                  updateField((prev) => ({ ...prev, git_hook_command: nextCmd }));
                }}
              />
            </div>
          </div>
        </section>

        <section className="surface-band">
          <div className="action-bar">
            <div className="row-flex">
              <button type="button" data-testid="main.preview_btn" disabled={busy} onClick={(): void => { void handlePreview(); }}>
                Preview Changes
              </button>
              <button type="button" data-testid="main.apply_btn" disabled={busy} data-pulse={pulsing ? "confirmed" : "idle"} className="ui-btn-primary ui-pulse-confirm" onClick={(): void => { void handleApply(); }}>
                Apply Configuration
              </button>
              <button type="button" data-testid="main.uninstall_btn" disabled={busy} onClick={(): void => { void handleUninstall(); }}>
                Uninstall
              </button>
              <button type="button" data-testid="main.retry_load" id="retryLoadBtn" className={showRetry ? "" : "hidden"} onClick={(): void => { void loadInitialState(); }}>
                Retry
              </button>
            </div>

            <MoreOptionsMenu label="More options">
              <div className="row-flex">
                <button type="button" disabled={busy} data-testid="more.copy_toml" onClick={(): void => { void handleCopyToml(); }}>
                  <span>{copiedToml ? "Copied .aitools.toml" : "Copy .aitools.toml"}</span>
                </button>
                <input disabled={busy} data-testid="more.bridge_url" type="url" aria-label="Desktop Host-Bridge URL" placeholder="Optional Bridge Host URL (port 8765)" value={bridgeUrl} onChange={(ev: React.ChangeEvent<HTMLInputElement>): void => setBridgeUrl(ev.target.value)} />
                <button type="button" disabled={busy} data-testid="more.connect_bridge" onClick={(): void => { void loadInitialState(); }}>
                  Connect Bridge
                </button>
              </div>
            </MoreOptionsMenu>
          </div>

          <p
            id="statusBanner"
            role="status"
            aria-live="polite"
            className={`status-banner ui-selectable-text ${statusError ? "error" : ""}`.trim()}
            style={{ marginTop: 12 }}
          >
            {statusText}
          </p>

          <ExpandMorph open={true}>
            <RubberBandScroll className="preview-box" >
              <pre
                id="previewPanel"
                data-fresh={previewFresh ? "true" : "false"}
                style={{ margin: 0, fontFamily: "inherit", whiteSpace: "pre-wrap" }}
              >
                {hasPreviewRun || previewText ? previewText : ""}
              </pre>
            </RubberBandScroll>
          </ExpandMorph>
        </section>

        <MaskRevealDialog
          open={catalogOpen}
          title="145-Rule Linter & 29-Skill Reference"
          onClose={(): void => setCatalogOpen(false)}
        >
          <div className="field-stack">
            <input
              data-testid="catalog.filter_input"
              type="text"
              aria-label="Filter rules by code or keyword"
              placeholder="Filter rule code, motion law, or anti-slop ban"
              value={ruleFilter}
              onChange={(ev: React.ChangeEvent<HTMLInputElement>): void => setRuleFilter(ev.target.value)}
            />
            <RubberBandScroll className="catalog-list">
              {filteredRules.map((item) => (
                <div key={item.code} className="catalog-row ui-selectable-text">
                  <strong>
                    Rule {item.code} ({item.category}):
                  </strong>{" "}
                  <span>{item.summary}</span>
                </div>
              ))}
              {ACTIVE_SKILLS.map((skill) => (
                <div key={skill.name} className="catalog-row ui-selectable-text">
                  <strong>Skill {skill.name}:</strong> <span>{skill.purpose}</span>
                </div>
              ))}
            </RubberBandScroll>
          </div>
        </MaskRevealDialog>
      </main>
    </RubberBandScroll>
  );
}
