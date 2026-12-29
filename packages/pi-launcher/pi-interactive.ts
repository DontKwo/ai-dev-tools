import { execFile } from 'node:child_process';
import { existsSync, rmSync, writeFileSync } from 'node:fs';
import { createRequire, enableCompileCache } from 'node:module';
import { homedir } from 'node:os';
import { isAbsolute, join, resolve } from 'node:path';
import { pathToFileURL } from 'node:url';
import { promisify } from 'node:util';
import type { AccountUsage } from './account-menu.ts';
import type { AccountsSubmenuHooks, AccountUiKit, SelectSubmenuOptions, TuiTextLike } from './account-settings.ts';
import type { ExternalSession } from './external-history.ts';
import type { CustomEditor, KeybindingsManager, SessionManager } from '@earendil-works/pi-coding-agent';
import type { Component, Container, SlashCommand } from '@earendil-works/pi-tui';
import { expandSkillAlias, parseCompact, promptAutocomplete, runAfterCompaction } from './prompt-commands.ts';
import { enablePromptSelection } from './prompt-selection.ts';
import { cell } from './usage-menu.ts';
import { compactTranscript, toolPhase, type Activity } from './transcript-view.ts';
import { readRecoveryMode, readResumeScope, recoveryLabels, recoveryModes, resumeScopes, updatePreferences, type ResumeScope } from './launcher-preferences.ts';

function truncateAnsi(text: string, width: number): string {
  if (width <= 0) return '';
  let out = '';
  let vis = 0;
  for (let i = 0; i < text.length; i += 1) {
    if (text[i] === '\x1b') {
      const match = /^\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07\x1b]*(?:\x07|\x1b\\)|[@-Z\\-_])/.exec(text.slice(i));
      if (match) {
        out += match[0];
        i += match[0].length - 1;
        continue;
      }
    }
    const cp = text.codePointAt(i)!;
    const ch = String.fromCodePoint(cp);
    const chLen = ch.length;
    if (vis + 1 > width) {
      if (width > 1 && out.length) return `${out.slice(0, -1)}\u2026`;
      return out;
    }
    out += ch;
    vis += 1;
    if (chLen > 1) i += chLen - 1;
  }
  return out;
}

function summarizeHistory(title: string): string {
  return title.replace(/\s+/g, ' ').trim();
}

enableCompileCache();

type Picker = { render(width: number): string[]; handleInput(data: string): void };
type SessionPicker = Picker & { mode: string; toggleScope(): void; cancelLoads(): void };
type SettingsPicker = Picker & { getSettingsList(): { items: { id: string }[] } };
type Selector = { component: Picker; focus: Picker; dispose?: () => void };
type SelectorFactory = (done: () => void) => Selector;
type SlashAutocomplete = { commands: SlashCommand[] };
const skillAliases = new WeakMap<object, ReadonlyMap<string, string>>();
type AssistantView = Component & {
  hasToolCalls: boolean; isStreaming: boolean; lastMessage?: { stopReason?: string };
  hideThinkingBlock: boolean; hiddenThinkingLabel: string;
  setHideThinkingBlock(hide: boolean): void; setHiddenThinkingLabel(label: string): void;
};
type BashView = Component & { status: 'running' | 'complete' | 'error' | 'cancelled'; exitCode?: number };
type ToolView = Component & { hideComponent?: boolean; toolName: string; isPartial?: boolean; result?: { isError?: boolean } };
type TranscriptRow = { text: string; width?: number; lines?: string[]; component: Component };
type DiagnosticMethod = 'addCacheWarmingUsage' | 'addCompactionCostNotice' | 'addCacheMissNotice' | 'maybeShowThinkingDropNotice';
type InteractiveInstance = {
  ui: { requestRender(force?: boolean): void; start(): void; stop(options?: { preserveScreen: boolean }): void; flash?(message: string): void; setShowHardwareCursor(enabled: boolean): void };
  renderer: { setCopyOnSelect?(enabled: boolean): void; onRightClickPaste?: () => void };
  settingsManager: { getFullscreenCopyOnSelect(): boolean; getShowHardwareCursor(): boolean };
  onRightClickPaste?: () => void;
  sessionManager: Pick<SessionManager, 'getCwd' | 'getCustomSessionDir' | 'getSessionDir' | 'isPersisted' | 'getBranch'>;
  keybindings: KeybindingsManager;
  defaultEditor: CustomEditor & { onSubmit: (text: string) => Promise<void> };
  editor: Pick<CustomEditor, 'getText' | 'setText'>;
  session: { isIdle: boolean; isStreaming: boolean; compact(customInstructions?: string): Promise<unknown> };
  chatContainer: Container;
  pendingMessagesContainer: Container;
  activeStatusIndicator?: { kind: string };
  toolOutputExpanded: boolean;
  hideThinkingBlock: boolean;
  hiddenThinkingLabel: string;
  createBaseAutocompleteProvider(): SlashAutocomplete;
  clearStatusIndicator(): void;
  showSelector(factory: SelectorFactory): void;
  showError(message: string): void;
  showStatus(message: string): void;
  lastStatusText?: Component;
  lastStatusSpacer?: Component;
  showExtensionNotify(message: string, type?: 'info' | 'warning' | 'error'): void;
  shutdown(): Promise<void>;
  setupEditorSubmitHandler(): void;
  setToolsExpanded(expanded: boolean): void;
  showLoadedResources(options: { force: boolean; showDiagnosticsWhenQuiet: boolean }): void;
  showSettingsSelector(): void;
  showSessionSelector(): void;
  handleResumeSession(path: string, ...args: unknown[]): Promise<{ cancelled: boolean }>;
} & Record<DiagnosticMethod, (...args: unknown[]) => void>;

let patchPromise: Promise<(args: string[]) => Promise<void>> | undefined;

async function patchPiRuntime(): Promise<(args: string[]) => Promise<void>> {
  const home = homedir();
  const directory = process.env.AGENT_LAUNCHER_SHARED_DIR || process.env.PI_CODING_AGENT_DIR || join(home, '.pi', 'agent');
  const piRoot = resolve(process.env.AGENT_LAUNCHER_PI_ROOT || join(process.env.AGENT_LAUNCHER_NPM || '', 'node_modules', '@earendil-works', 'pi-coding-agent'));
  const piModuleUrl = (path: string): string => pathToFileURL(join(piRoot, 'dist', path)).href;
  const requireFromPi = createRequire(join(piRoot, 'package.json'));

  const [bundle, tui] = await Promise.all([
    import(piModuleUrl('bundle/index.js')),
    import(pathToFileURL(requireFromPi.resolve('@earendil-works/pi-tui')).href) as Promise<typeof import('@earendil-works/pi-tui')>,
  ]);

  const themeKey = Symbol.for('@earendil-works/pi-coding-agent:theme');
  const theme = new Proxy({} as AccountUiKit['theme'], {
    get(_target: AccountUiKit['theme'], prop: PropertyKey): unknown {
      const active = (globalThis as Record<symbol, Record<PropertyKey, unknown> | undefined>)[themeKey];
      const value = active?.[prop];
      return typeof value === 'function' ? (value as (...args: unknown[]) => unknown).bind(active) : value;
    },
  });

  const { InteractiveMode, SessionManager: Sessions, AssistantMessageComponent, BashExecutionComponent, ToolExecutionComponent,
    SkillInvocationMessageComponent, copyToClipboard, getSelectListTheme, main } = bundle as {
    InteractiveMode: { prototype: InteractiveInstance };
    SessionManager: typeof SessionManager;
    AssistantMessageComponent: abstract new (...args: never[]) => AssistantView;
    BashExecutionComponent: abstract new (...args: never[]) => BashView;
    ToolExecutionComponent: abstract new (...args: never[]) => ToolView;
    SkillInvocationMessageComponent: abstract new (...args: never[]) => Component;
    copyToClipboard: (text: string) => Promise<void>;
    getSelectListTheme: AccountUiKit['getSelectListTheme'];
    main: (args: string[]) => Promise<void>;
  };

  type LoadedSettingsUi = {
    kit: AccountUiKit;
    AccountsSubmenu: typeof import('./account-settings.ts').AccountsSubmenu;
    createSelectMenu: typeof import('./account-settings.ts').createSelectMenu;
    matchesKey: AccountUiKit['matchesKey'];
    truncateToWidth: AccountUiKit['truncateToWidth'];
  };
  let kitPromise: Promise<LoadedSettingsUi> | undefined;
  const loadUi = (): Promise<LoadedSettingsUi> => {
    kitPromise ??= import('./account-settings.ts').then((settingsMod) => {
      const ui = tui as unknown as {
        Input: AccountUiKit['Input'];
        SelectList: AccountUiKit['SelectList'];
        Spacer: AccountUiKit['Spacer'];
        Text: AccountUiKit['Text'];
        matchesKey: AccountUiKit['matchesKey'];
        truncateToWidth: AccountUiKit['truncateToWidth'];
      };
      return {
        kit: { SelectList: ui.SelectList, Input: ui.Input, Text: ui.Text, Spacer: ui.Spacer, matchesKey: ui.matchesKey, truncateToWidth: ui.truncateToWidth, getSelectListTheme, theme },
        AccountsSubmenu: settingsMod.AccountsSubmenu,
        createSelectMenu: settingsMod.createSelectMenu,
        matchesKey: ui.matchesKey,
        truncateToWidth: ui.truncateToWidth,
      };
    });
    return kitPromise;
  };

  function lazySubmenu(
    build: (mods: Awaited<ReturnType<typeof loadUi>>) => TuiTextLike,
    requestRender: () => void,
    onEscapeWhileLoading?: () => void,
  ): TuiTextLike {
    let inner: TuiTextLike | undefined;
    const queuedKeys: string[] = [];
    void loadUi().then((mods) => {
      inner = build(mods);
      for (const key of queuedKeys.splice(0)) inner.handleInput?.(key);
      requestRender();
    });
    return {
      invalidate(): void { inner?.invalidate(); },
      render(width: number): string[] {
        return inner ? inner.render(width) : [truncateAnsi(theme.fg('muted', 'Loading...'), width)];
      },
      handleInput(data: string): void {
        if (inner) inner.handleInput?.(data);
        else if (data === '\x1b' && onEscapeWhileLoading) onEscapeWhileLoading();
        else queuedKeys.push(data);
      },
    };
  }
  const mode = InteractiveMode.prototype;

  const baseAutocomplete = mode.createBaseAutocompleteProvider;
  mode.createBaseAutocompleteProvider = function (this: InteractiveInstance): SlashAutocomplete {
    const provider = baseAutocomplete.call(this);
    const { visible, aliases } = promptAutocomplete(provider.commands);
    provider.commands = visible;
    skillAliases.set(this, aliases);
    return provider;
  };

  const detailRows = new WeakSet<Component>();
  function markDetails(instance: InteractiveInstance, add: () => void): void {
    const start = instance.chatContainer.children.length;
    add();
    for (const row of instance.chatContainer.children.slice(start)) detailRows.add(row);
  }
  for (const key of ['addCacheWarmingUsage', 'addCompactionCostNotice', 'addCacheMissNotice', 'maybeShowThinkingDropNotice'] as const) {
    const native = mode[key];
    mode[key] = function (this: InteractiveInstance, ...args: unknown[]): void {
      markDetails(this, () => native.apply(this, args));
    };
  }
  const notify = mode.showExtensionNotify;
  mode.showExtensionNotify = function (this: InteractiveInstance, message: string, type?: 'info' | 'warning' | 'error'): void {
    notify.call(this, message, type);
    if (this.session.isStreaming && (!type || type === 'info')) {
      if (this.lastStatusText) detailRows.add(this.lastStatusText);
      if (this.lastStatusSpacer) detailRows.add(this.lastStatusSpacer);
    }
  };
  const showStatus = mode.showStatus;
  mode.showStatus = function (this: InteractiveInstance, message: string): void {
    if (/^Tool output: (expanded|collapsed)$/.test(message)) return;
    showStatus.call(this, message);
    if (this.lastStatusText) detailRows.delete(this.lastStatusText);
    if (this.lastStatusSpacer) detailRows.delete(this.lastStatusSpacer);
  };
  const toolsExpanded = mode.setToolsExpanded;
  mode.setToolsExpanded = function (this: InteractiveInstance, expanded: boolean): void {
    const changed = this.toolOutputExpanded !== expanded;
    toolsExpanded.call(this, expanded);
    if (!changed) return;
    this.showLoadedResources({ force: expanded, showDiagnosticsWhenQuiet: true });
    this.ui.requestRender(true);
  };

  function extendSelector(instance: InteractiveInstance, open: () => void, decorate: (selector: Selector, done: () => void) => Selector): void {
    const show = instance.showSelector;
    instance.showSelector = (factory: SelectorFactory) => show.call(instance, (done: () => void) => decorate(factory(done), done));
    try { open(); } finally { delete (instance as Partial<InteractiveInstance>).showSelector; }
  }

  function activeAccountName(): string {
    return cell(process.env.AGENT_LAUNCHER_ACCOUNT || 'Default profile', 120).trimEnd();
  }

  function buildAccounts(instance: InteractiveInstance, done: (summary?: string) => void, mods: LoadedSettingsUi): TuiTextLike {
    const sharedDir = process.env.AGENT_LAUNCHER_SHARED_DIR || directory;
    return new mods.AccountsSubmenu(mods.kit, {
      home,
      sharedDir,
      activeAccountId: process.env.AGENT_LAUNCHER_ACCOUNT_ID,
      onDone: done,
      onActiveRenamed: (newName: string): void => {
        process.env.AGENT_LAUNCHER_ACCOUNT = newName;
        const hook = (globalThis as Record<symbol, unknown>)[Symbol.for('adt.pi.launcher.refreshAccount')];
        if (typeof hook === 'function') (hook as (name: string) => void)(newName);
        instance.ui.requestRender();
      },
      onSuspendTui: () => instance.ui.stop({ preserveScreen: true }),
      onResumeTui: (): void => {
        instance.ui.start();
        instance.ui.requestRender(true);
      },
      onRequestRender: () => instance.ui.requestRender(),
      onInvalidateUsageCache: (key: string) => rmSync(join(sharedDir, 'launcher-usage', `${key}.json`), { force: true }),
    } satisfies AccountsSubmenuHooks);
  }

  function showAccounts(instance: InteractiveInstance): void {
    instance.showSelector((done: () => void): Selector => {
      const component = lazySubmenu((mods) => buildAccounts(instance, done, mods), () => instance.ui.requestRender(), done);
      return { component: component as Picker, focus: component as Picker };
    });
  }

  const nativeSettings = mode.showSettingsSelector;
  const recoverySummary: Record<string, string> = {
    off: 'Off', ask: 'Ask', switch: 'Switch', auto: 'Auto switch', wait: 'Wait', 'wait-weekly': 'Wait / weekly ask',
  };

  mode.showSettingsSelector = function (this: InteractiveInstance): void {
    const sharedDir = process.env.AGENT_LAUNCHER_SHARED_DIR || directory;
    extendSelector(this, () => nativeSettings.call(this), (selector, done) => {
      const list = (selector.component as SettingsPicker).getSettingsList();
      for (const locked of ['fullscreen-copy-on-select', 'show-hardware-cursor']) {
        const index = list.items.findIndex(({ id }) => id === locked);
        if (index >= 0) list.items.splice(index, 1);
      }
      const override = process.env.AGENT_LAUNCHER_PI_ON_LIMIT;
      const active = readRecoveryMode(sharedDir, override);
      const activeAccount = activeAccountName();

      list.items.unshift(
        {
          id: 'launcher-handoff', label: 'Handoff', description: 'Open a compact session on this account or another.',
          currentValue: 'Open picker', values: ['Open picker'],
          submenu: (): TuiTextLike => lazySubmenu(({ kit }) => {
            queueMicrotask(() => { done(); showHandoffOverlay(this, ''); });
            return new kit.Text('Opening handoff picker...');
          }, () => this.ui.requestRender()),
        },
        {
          id: 'launcher-quota',
          label: 'Quota recovery',
          description: 'Behavior when a Pi session hits a usage or rate limit.',
          currentValue: recoverySummary[active],
          values: recoveryModes,
          submenu: (_value: string, close: (value?: string) => void): TuiTextLike => lazySubmenu(
            ({ kit, createSelectMenu }) => createSelectMenu(kit, {
              title: 'Quota recovery',
              description: 'Default policy saved to ~/.pi/agent/launcher-settings.json.',
              items: recoveryModes.map((id) => ({ value: id, label: recoveryLabels[id] })),
              currentValue: active,
              layout: { minPrimaryColumnWidth: 18, maxPrimaryColumnWidth: 40 },
              onSelect: (value: string): void => {
                try { updatePreferences(sharedDir, { quotaRecovery: value as (typeof recoveryModes)[number] }); }
                catch (error) {
                  close();
                  this.showError('Could not save quota recovery: ' + (error instanceof Error ? error.message : String(error)));
                  return;
                }
                close(recoverySummary[override ? active : value]);
              },
              onCancel: () => close(),
            } satisfies SelectSubmenuOptions),
            () => this.ui.requestRender(),
            () => close(),
          ),
        },
        {
          id: 'launcher-accounts',
          label: 'Accounts',
          description: 'Rename, add, remove, or reconnect linked accounts. Also available via /accounts.',
          currentValue: activeAccount,
          values: [activeAccount],
          submenu: (_value: string, close: (value?: string) => void): TuiTextLike => lazySubmenu(
            (mods) => buildAccounts(this, close, mods),
            () => this.ui.requestRender(),
            () => close(),
          ),
        },
      );
      return selector;
    });
  };

  function showDoctorOverlay(instance: InteractiveInstance): void {
    const sharedDir = process.env.AGENT_LAUNCHER_SHARED_DIR || directory;
    instance.showSelector((done: () => void): Selector => {
      let bodyLines = ['Running Pi doctor and MCP schema probe...'];
      const viewer = {
        focused: true,
        invalidate(): void {},
        render(width: number): string[] {
          return bodyLines.map((line) => truncateAnsi(line, width)).concat(['', truncateAnsi(theme.fg('muted', 'Esc or Enter to close'), width)]);
        },
        handleInput(data: string): void {
          if (data === '\x1b' || data === '\r' || data === '\n') done();
        },
      };
      void Promise.all([import('./mcp-audit.ts'), import('./account-store.ts')]).then(async ([auditMod, storeMod]) => {
        const accounts = storeMod.readStoredAccounts(home);
        const report = await auditMod.runPiDoctor(accounts, sharedDir);
        bodyLines = auditMod.formatDoctorReport(report).split('\n');
        instance.ui.requestRender();
      }).catch((error: unknown) => {
        bodyLines = [`Doctor check failed: ${error instanceof Error ? error.message : String(error)}`];
        instance.ui.requestRender();
      });
      return { component: viewer, focus: viewer };
    });
  }

  function showHandoffOverlay(instance: InteractiveInstance, nextAction: string): void {
    const sharedDir = process.env.AGENT_LAUNCHER_SHARED_DIR || directory;
    instance.showSelector((done: () => void): Selector => {
      let renderPicker: ((width: number) => string[]) | undefined;
      let handlePicker: ((input: string) => void) | undefined;
      let statusLine = 'Preparing handoff...';
      let errorText = '';
      let cancelled = false;
      const abort = new AbortController();
      const overlay = {
        focused: true,
        invalidate(): void {},
        render(width: number): string[] {
          const body = renderPicker ? renderPicker(width) : [truncateAnsi(theme.fg('muted', statusLine), width)];
          return errorText ? [truncateAnsi(theme.fg('error', errorText), width), ...body] : body;
        },
        handleInput(data: string): void {
          if (tui.matchesKey(data, 'escape')) done();
          else handlePicker?.(data);
        },
      };
      void Promise.all([import('./handoff.ts'), import('./account-store.ts'), import('./account-menu.ts')]).then(([handoffMod, storeMod, usageMod]) => {
        if (cancelled) return;
        const rawEntries = instance.sessionManager.getBranch();
        const handoff = handoffMod.buildCompactHandoff(rawEntries, {
          sourceAccount: process.env.AGENT_LAUNCHER_ACCOUNT || 'Default',
          sourceProvider: process.env.AGENT_LAUNCHER_PI_PROVIDER || 'pi',
          cwd: instance.sessionManager.getCwd(),
          nextAction: nextAction || undefined,
        });
        const persisted = instance.sessionManager.isPersisted();
        const handoffTarget = process.env.AGENT_LAUNCHER_SESSION_HANDOFF;
        const action = (id: string, name: string): AccountUsage & { id: string } =>
          ({ id, name, group: '', action: true, state: 'unavailable' });
        const current = process.env.AGENT_LAUNCHER_ACCOUNT_ID;
        const options: (AccountUsage & { id: string })[] = [
          ...(persisted ? [action(':fresh', 'Continue in a fresh Pi session')] : []), action(':keep', 'Save only'),
          ...(persisted && handoffTarget ? storeMod.readStoredAccounts(home).filter(({ id }) => id !== current)
            .map(({ id, name, driver }): AccountUsage & { id: string } =>
              ({ id, name, group: driver === 'codex' ? 'Codex' : 'Gemini', state: 'checking' })) : []),
        ];
        let active = 0;
        let refreshing = false;
        async function updateUsage(): Promise<void> {
          if (refreshing || !options.some((row) => !row.action)) return;
          refreshing = true;
          try {
            for (const kind of (process.env.PI_OFFLINE ? ['cached'] : ['cached', 'live'])) {
              const { stdout } = await run(process.execPath, [join(import.meta.dirname, 'launcher.ts'), 'pi', '-b', '--usage-json', kind],
                { signal: abort.signal, timeout: 20_000, windowsHide: true });
              const rows = JSON.parse(stdout) as (AccountUsage & { id: string })[];
              for (const option of options) {
                const row = rows.find(({ id }) => id === option.id);
                if (row) Object.assign(option, row);
              }
              if (!cancelled) instance.ui.requestRender();
            }
          } catch {
            if (!cancelled) {
              for (const option of options) if (!option.action) option.state = 'unavailable';
              instance.ui.requestRender();
            }
          } finally { refreshing = false; }
        }
        renderPicker = (width: number): string[] => usageMod.renderAccountMenu(options, active, width,
          Math.max(3, (process.stdout.rows || 24) - 3), !process.env.NO_COLOR, Date.now(), 'Handoff: Choose a destination');
        handlePicker = (input: string): void => {
          if (tui.matchesKey(input, 'up')) active = (active + options.length - 1) % options.length;
          else if (tui.matchesKey(input, 'down')) active = (active + 1) % options.length;
          else if (/^[1-9]$/.test(input) && Number(input) <= options.length) active = Number(input) - 1;
          else if (/^r$/i.test(input)) void updateUsage();
          else if (tui.matchesKey(input, 'enter')) {
            const { id } = options[active];
            try {
              if (id === ':keep') {
                const saved = handoffMod.saveCompactHandoff(sharedDir, handoff);
                done();
                instance.showStatus?.(`Saved handoff: ${saved.markdownPath}`);
                return;
              }
              const sessionPath = handoffMod.saveHandoffSession(instance.sessionManager.getSessionDir(), handoff);
              if (id === ':fresh') {
                done();
                void instance.handleResumeSession(sessionPath);
                return;
              }
              if (!handoffTarget) throw new Error('Cross-account handoff requires the managed Pi launcher.');
              writeFileSync(handoffTarget, JSON.stringify({ targetAccountId: id, sessionPath }), { flag: 'wx' });
              done();
              void instance.shutdown();
            } catch (error) {
              errorText = error instanceof Error ? error.message : String(error);
            }
          }
          if (!cancelled) instance.ui.requestRender();
        };
        instance.ui.requestRender();
        void updateUsage();
      }).catch((error: unknown) => {
        statusLine = `Handoff failed: ${error instanceof Error ? error.message : String(error)}`;
        instance.ui.requestRender();
      });
      return { component: overlay, focus: overlay, dispose: () => { cancelled = true; abort.abort(); } };
    });
  }

  const submit = mode.setupEditorSubmitHandler;
  mode.setupEditorSubmitHandler = function (this: InteractiveInstance): void {
    submit.call(this);
    installCompactTranscript(this, this.chatContainer);
    installCompactTranscript(this, this.pendingMessagesContainer);
    this.settingsManager.getFullscreenCopyOnSelect = (): false => false;
    this.settingsManager.getShowHardwareCursor = (): true => true;
    this.ui.setShowHardwareCursor(true);
    this.onRightClickPaste = undefined;
    this.renderer.setCopyOnSelect?.(false);
    this.renderer.onRightClickPaste = undefined;
    (globalThis as Record<symbol, unknown>)[Symbol.for('adt.pi.launcher.handoff')] =
      (args: string): void => showHandoffOverlay(this, args);
    enablePromptSelection(this.defaultEditor, {
      keys: this.keybindings,
      matchesKey: tui.matchesKey,
      decodePrintableKey: tui.decodePrintableKey,
      copy: copyToClipboard,
      copied: (): void => {
        if (this.ui.flash) this.ui.flash('Copied!');
        else this.showStatus?.('Copied prompt selection to clipboard');
      },
      error: (message: string): void => this.showError(message),
      render: (): void => this.ui.requestRender(),
    });
    const original = this.defaultEditor.onSubmit;
    const dispatch = async (text: string): Promise<void> => {
      const command = text.replace(/^(\/\S+)\s+/, '$1 ');
      if (/^\/accounts?(?: |$)/.test(command)) {
        this.editor.setText('');
        if (command === '/account') this.showStatus?.(`Active Pi account: ${activeAccountName()}`);
        else if (command === '/accounts' || command === '/account manage') showAccounts(this);
        else this.showError('Use /account to show the current account or /accounts to manage accounts.');
        return;
      }
      if (process.env.AGENT_LAUNCHER_ACCOUNT_ID && /^\/(?:login|logout)(?: |$)/.test(command)) {
        this.editor.setText('');
        this.showStatus?.('Manage linked credentials with /accounts.');
        return;
      }
      if (/^\/doctor(?: |$)/.test(command)) {
        this.editor.setText('');
        showDoctorOverlay(this);
        return;
      }
      const aliases = skillAliases.get(this);
      const prompt = aliases ? expandSkillAlias(command, aliases) : command;
      await original(prompt.replace(/^\/effort(?= |$)/, '/thinking'));
    };
    let chaining = false;
    this.defaultEditor.onSubmit = async (text: string): Promise<void> => {
      const trimmed = text.trim();
      if (chaining) {
        this.editor.setText(trimmed);
        this.showError('Wait for compaction to finish. The new draft was kept.');
        return;
      }
      const compact = parseCompact(trimmed);
      if (!compact) { await dispatch(trimmed); return; }
      if (!compact.followUp) {
        await original(compact.summary ? `/compact ${compact.summary}` : '/compact');
        return;
      }
      if (!this.session.isIdle) {
        this.editor.setText(trimmed);
        this.showError('Wait for the current turn before compacting. Your draft was kept.');
        return;
      }
      chaining = true;
      let compacted = false;
      this.editor.setText('');
      this.clearStatusIndicator();
      try {
        await runAfterCompaction(compact.followUp, async (): Promise<void> => {
          await this.session.compact();
          compacted = true;
        }, dispatch);
      } catch (error) {
        if (!this.editor.getText()) this.editor.setText(compacted ? compact.followUp : trimmed);
        this.showError(compacted ? `Could not run the follow-up: ${error instanceof Error ? error.message : String(error)}` : 'Follow-up was not sent because compaction did not finish.');
      } finally {
        chaining = false;
      }
    };
  };

  function scopeBar(scope: ResumeScope, width: number): string {
    const tabs = resumeScopes.map((value) => value === scope ? `[${value}]` : value).join('  ');
    const labels = width < 62 ? `[${scope}]  Tab to change source` : `${tabs}   Tab / Shift+Tab`;
    return truncateAnsi(theme.fg('accent', labels), width);
  }

  function showAccountSwitchOverlay(
    instance: InteractiveInstance,
    buildMenu: (
      accounts: import('./quota-client.ts').AccountProfile[],
      currentDriver: import('./resume-switch.ts').AgentDriver,
    ) => Promise<import('./resume-switch.ts').SwitchMenuModel | undefined> | import('./resume-switch.ts').SwitchMenuModel | undefined,
    prepareSessionPath: (signal: AbortSignal) => Promise<string>,
    continueOnCurrent: (sessionPath: string) => Promise<void>,
  ): void {
    instance.showSelector((done: () => void): Selector => {
      let renderPicker: ((width: number) => string[]) | undefined;
      let handlePicker: ((input: string) => void) | undefined;
      let statusLine = 'Checking matching accounts...';
      let errorText = '';
      let busy = false;
      let cancelled = false;
      const abort = new AbortController();
      const overlay = {
        focused: true,
        invalidate(): void {},
        render(width: number): string[] {
          const body = renderPicker ? renderPicker(width) : [truncateAnsi(theme.fg('muted', statusLine), width)];
          return errorText ? [truncateAnsi(theme.fg('error', errorText), width), ...body] : body;
        },
        handleInput(data: string): void {
          if (tui.matchesKey(data, 'escape')) done();
          else if (!busy) handlePicker?.(data);
        },
      };
      void Promise.all([import('./account-store.ts'), import('./account-menu.ts'), import('./resume-switch.ts')])
        .then(async ([storeMod, usageMod, switchMod]) => {
          if (cancelled) return;
          const handoffTarget = process.env.AGENT_LAUNCHER_SESSION_HANDOFF;
          const currentDriver = switchMod.driverForProvider(process.env.AGENT_LAUNCHER_PI_PROVIDER);
          if (!handoffTarget || !currentDriver) {
            done();
            return;
          }
          const accounts = storeMod.readStoredAccounts(home);
          const menu = await buildMenu(accounts, currentDriver);
          if (cancelled || !menu) {
            done();
            return;
          }
          let active = 0;
          let refreshing = false;
          async function updateUsage(): Promise<void> {
            if (refreshing) return;
            refreshing = true;
            try {
              for (const kind of (process.env.PI_OFFLINE ? ['cached'] : ['cached', 'live'])) {
                const { stdout } = await run(process.execPath, [join(import.meta.dirname, 'launcher.ts'), 'pi', '-b', '--usage-json', kind],
                  { signal: abort.signal, timeout: 20_000, windowsHide: true });
                const rows = JSON.parse(stdout) as (AccountUsage & { id: string })[];
                for (const option of menu.options) {
                  if (option.action) continue;
                  const row = rows.find(({ id }) => id === option.id);
                  if (!row) continue;
                  const displayName = option.isOrigin ? `${row.name} (started)` : row.name;
                  Object.assign(option, row, { name: displayName });
                }
                if (!cancelled) instance.ui.requestRender();
              }
            } catch {
              if (!cancelled) {
                for (const option of menu.options) if (!option.action && option.state === 'checking') option.state = 'unavailable';
                instance.ui.requestRender();
              }
            } finally {
              refreshing = false;
            }
          }
          renderPicker = (width: number): string[] => {
            const header = [
              theme.bold(theme.fg('accent', truncateAnsi(menu.title, width))),
              theme.fg('warning', truncateAnsi(menu.originSummary, width)),
              theme.fg('muted', truncateAnsi(menu.subtitle, width)),
              '',
            ];
            if (busy) return [...header, truncateAnsi(theme.fg('muted', statusLine), width)];
            const menuRows = usageMod.renderAccountMenu(
              menu.options,
              active,
              width,
              Math.max(5, (process.stdout.rows || 24) - header.length - 2),
              !process.env.NO_COLOR,
              Date.now(),
              'Choose an account to continue',
            );
            return [...header, ...menuRows];
          };
          handlePicker = (input: string): void => {
            if (tui.matchesKey(input, 'up')) active = (active + menu.options.length - 1) % menu.options.length;
            else if (tui.matchesKey(input, 'down')) active = (active + 1) % menu.options.length;
            else if (/^[1-9]$/.test(input) && Number(input) <= menu.options.length) active = Number(input) - 1;
            else if (/^r$/i.test(input)) void updateUsage();
            else if (tui.matchesKey(input, 'enter')) {
              const selected = menu.options[active];
              busy = true;
              errorText = '';
              statusLine = selected.id === ':stay'
                ? 'Loading conversation on current account...'
                : `Switching to ${selected.name} and loading conversation...`;
              instance.ui.requestRender();
              void prepareSessionPath(abort.signal).then(async (sessionPath) => {
                if (cancelled) return;
                if (selected.id === ':stay') {
                  done();
                  await continueOnCurrent(sessionPath);
                  return;
                }
                writeFileSync(handoffTarget, JSON.stringify({ targetAccountId: selected.id, sessionPath }), { flag: 'wx' });
                done();
                void instance.shutdown();
              }).catch((error: unknown) => {
                if (cancelled) return;
                busy = false;
                errorText = error instanceof Error ? error.message : String(error);
                instance.ui.requestRender();
              });
              return;
            }
            if (!cancelled) instance.ui.requestRender();
          };
          instance.ui.requestRender();
          void updateUsage();
        })
        .catch((error: unknown) => {
          statusLine = `Account switch failed: ${error instanceof Error ? error.message : String(error)}`;
          instance.ui.requestRender();
        });
      return { component: overlay, focus: overlay, dispose: () => { cancelled = true; abort.abort(); } };
    });
  }

  async function findResumeSwitchMenu(
    origin: import('./resume-switch.ts').SessionOrigin | undefined,
    sessionPath?: string,
    externalSessionId?: string,
  ): Promise<import('./resume-switch.ts').SwitchMenuModel | undefined> {
    if (!process.env.AGENT_LAUNCHER_SESSION_HANDOFF) return undefined;
    const sharedDir = process.env.AGENT_LAUNCHER_SHARED_DIR || directory;
    const [{ readStoredAccounts }, { readActiveSessionsByAccount }, { accountCacheKey }, switchMod] = await Promise.all([
      import('./account-store.ts'),
      import('./active-sessions.ts'),
      import('./quota-client.ts'),
      import('./resume-switch.ts'),
    ]);
    const currentDriver = switchMod.driverForProvider(process.env.AGENT_LAUNCHER_PI_PROVIDER);
    if (!currentDriver) return undefined;
    const accounts = readStoredAccounts(home);
    if (origin && switchMod.shouldSuggestAccountSwitch(origin, currentDriver, accounts)) {
      return switchMod.buildSwitchMenuModel(origin, activeAccountName(), currentDriver, accounts, (account) => ({
        name: account.name,
        group: account.driver === 'codex' ? 'Codex' : 'Gemini',
        state: 'checking',
      }));
    }
    const { readFileSync } = await import('node:fs');
    const cachedQuota = (account: import('./quota-client.ts').AccountProfile): import('./account-menu.ts').Quota | undefined => {
      try {
        const parsed = JSON.parse(readFileSync(join(sharedDir, 'launcher-usage', `${accountCacheKey(account)}.json`), 'utf8')) as {
          checkedAt?: number;
          quota?: import('./account-menu.ts').Quota;
        };
        const age = typeof parsed.checkedAt === 'number' ? Date.now() - parsed.checkedAt : Infinity;
        return age >= 0 && age < 7 * 24 * 60 * 60_000 ? parsed.quota : undefined;
      } catch {
        return undefined;
      }
    };
    return switchMod.buildSameDriverWarningMenu({
      origin,
      currentAccountId: process.env.AGENT_LAUNCHER_ACCOUNT_ID,
      currentAccountName: activeAccountName(),
      currentDriver,
      sessionPath,
      externalSessionId,
      accounts,
      activeSessionsByAccount: readActiveSessionsByAccount(sharedDir),
      cachedQuotaFor: cachedQuota,
      usageFor: (account) => ({
        name: account.name,
        group: account.driver === 'codex' ? 'Codex' : 'Gemini',
        state: 'checking',
      }),
    });
  }

  const nativeResume = mode.showSessionSelector;
  const nativeHandleResume = mode.handleResumeSession;
  const bypassResumeCheck = new Set<string>();
  const run = promisify(execFile);

  mode.handleResumeSession = async function (this: InteractiveInstance, sessionPath: string, ...rest: unknown[]): Promise<{ cancelled: boolean }> {
    const handoffTarget = process.env.AGENT_LAUNCHER_SESSION_HANDOFF;
    if (handoffTarget && !bypassResumeCheck.delete(sessionPath)) {
      const [{ readStoredAccounts }, switchMod] = await Promise.all([
        import('./account-store.ts'),
        import('./resume-switch.ts'),
      ]);
      const origin = switchMod.inspectPiSessionOrigin(sessionPath, readStoredAccounts(home));
      const menu = await findResumeSwitchMenu(origin, sessionPath);
      if (menu) {
        showAccountSwitchOverlay(
          this,
          (): import('./resume-switch.ts').SwitchMenuModel => menu,
          async (): Promise<string> => sessionPath,
          async (path: string): Promise<void> => {
            bypassResumeCheck.add(path);
            try { await nativeHandleResume.call(this, path, ...rest); }
            finally { bypassResumeCheck.delete(path); }
          },
        );
        return { cancelled: false };
      }
    }
    return nativeHandleResume.call(this, sessionPath, ...rest);
  };

  function resume(instance: InteractiveInstance, scope: ResumeScope): void {
    const sharedDir = process.env.AGENT_LAUNCHER_SHARED_DIR || directory;
    function cycle(data: string): boolean {
      const delta = data === '\x1b[Z' ? -1 : data === '\t' ? 1 : 0;
      if (!delta) return false;
      const next = resumeScopes[(resumeScopes.indexOf(scope) + delta + resumeScopes.length) % resumeScopes.length];
      try { updatePreferences(sharedDir, { resumeScope: next }); }
      catch (error) { instance.showError(error instanceof Error ? error.message : String(error)); }
      resume(instance, next);
      return true;
    }

    if (scope === 'Project' || scope === 'All Projects') {
      extendSelector(instance, () => nativeResume.call(instance), (selector) => {
        const component = selector.component as SessionPicker;
        const { focus } = selector;
        if (scope === 'All Projects') component.toggleScope();
        const input = focus.handleInput.bind(focus);
        const render = component.render.bind(component);
        focus.handleInput = (data: string): void => {
          if (component.mode === 'rename' || !cycle(data)) input(data);
        };
        component.render = (width: number): string[] => [scopeBar(scope, width), ...render(width)];
        return { ...selector, dispose: () => { component.cancelLoads(); selector.dispose?.(); } };
      });
      return;
    }

    instance.showSelector((done: () => void): Selector => {
      let text = `Loading ${scope} conversations...`;
      let errorText = '';
      let busy = false;
      let list: TuiTextLike | undefined;
      const abort = new AbortController();
      const cwd = instance.sessionManager.getCwd();
      const history = (args: string[], timeout: number, signal: AbortSignal = abort.signal): Promise<{ stdout: string; stderr: string }> =>
        run(process.execPath, [join(import.meta.dirname, 'launcher.ts'), 'pi', '-b', '--history', scope, ...args], {
          cwd, signal, timeout, maxBuffer: 16 * 1024 * 1024, windowsHide: true,
        });
      const external = {
        focused: true,
        invalidate(): void { list?.invalidate(); },
        render(width: number): string[] {
          const body = busy || !list ? [truncateAnsi(theme.fg('muted', text), width)] : list.render(width);
          const error = errorText ? [truncateAnsi(theme.fg('error', errorText), width)] : [];
          return [scopeBar(scope, width), '', ...error, ...body];
        },
        handleInput(data: string): void {
          if (cycle(data)) return;
          if (!busy && list) list.handleInput?.(data);
          else if (data === '\x1b') done();
        },
      };
      async function resolveExternalSessionPath(row: ExternalSession, signal: AbortSignal): Promise<string> {
        if (!instance.sessionManager.isPersisted()) throw new Error('External history requires a saved Pi session.');
        const { externalSessionPath } = await import('./external-history.ts');
        const project = row.cwd && isAbsolute(row.cwd) ? row.cwd : cwd;
        const directory = Sessions.create(project, instance.sessionManager.getCustomSessionDir()).getSessionDir();
        const existingPath = externalSessionPath(directory, row);
        if (existsSync(existingPath)) return existingPath;
        const args = ['--conversation', row.id, '--history-save-dir', directory, ...(row.profile ? ['--history-profile', row.profile] : [])];
        const { stdout } = await history(args, 45_000, signal);
        return JSON.parse(stdout) as string;
      }
      async function openConversation(row: ExternalSession): Promise<void> {
        busy = true;
        errorText = '';
        text = `Checking ${scope} conversation... Esc cancels.`;
        instance.ui.requestRender();
        try {
          if (process.env.AGENT_LAUNCHER_SESSION_HANDOFF) {
            const [{ readStoredAccounts }, switchMod] = await Promise.all([
              import('./account-store.ts'),
              import('./resume-switch.ts'),
            ]);
            if (abort.signal.aborted) return;
            const accounts = readStoredAccounts(home);
            const origin = switchMod.inspectExternalOrigin(row, accounts);
            const menu = await findResumeSwitchMenu(origin, undefined, row.id);
            if (menu) {
              done();
              showAccountSwitchOverlay(
                instance,
                (): import('./resume-switch.ts').SwitchMenuModel => menu,
                (signal: AbortSignal): Promise<string> => resolveExternalSessionPath(row, signal),
                async (path: string): Promise<void> => {
                  bypassResumeCheck.add(path);
                  try {
                    const result = await nativeHandleResume.call(instance, path);
                    if (!result.cancelled) instance.showStatus?.('Compact handoff loaded. Full text stays local in /history.');
                  } finally {
                    bypassResumeCheck.delete(path);
                  }
                },
              );
              return;
            }
          }
          text = `Resuming ${scope} conversation... Esc cancels.`;
          instance.ui.requestRender();
          const path = await resolveExternalSessionPath(row, abort.signal);
          if (abort.signal.aborted) return;
          done();
          bypassResumeCheck.add(path);
          try {
            const result = await nativeHandleResume.call(instance, path);
            if (!result.cancelled) instance.showStatus?.('Compact handoff loaded. Full text stays local in /history.');
          } finally {
            bypassResumeCheck.delete(path);
          }
        } catch (error) {
          if (abort.signal.aborted) return;
          const failure = error as { stderr?: string; message?: string };
          const detail = summarizeHistory(failure.stderr?.trim() || failure.message || String(error));
          errorText = `Could not resume ${scope}: ${detail}`;
        } finally {
          busy = false;
          if (!abort.signal.aborted) instance.ui.requestRender();
        }
      }
      void Promise.all([history([], 24_000), loadUi(), import('./external-resume-ui.ts'), import('./account-store.ts')])
        .then(([{ stdout }, { kit }, resumeUiMod, storeMod]) => {
          if (abort.signal.aborted) return;
          const sessions: ExternalSession[] = JSON.parse(stdout);
          if (!sessions.length) {
            text = `No saved ${scope} conversations found.`;
          } else {
            const accountNames = new Map(storeMod.readStoredAccounts(home).map((account) => [account.id, account.name]));
            list = resumeUiMod.createExternalResumeList(kit, {
              scope,
              sessions,
              accountNames,
              onSelect: (row: ExternalSession): void => { void openConversation(row); },
              onCancel: done,
            });
          }
          instance.ui.requestRender();
        }).catch(() => {
          if (!abort.signal.aborted) {
            text = `Could not load ${scope} conversations. Esc closes this picker.`;
            instance.ui.requestRender();
          }
        });
      return { component: external, focus: external, dispose: () => abort.abort() };
    });
  }
  mode.showSessionSelector = function (this: InteractiveInstance): void {
    resume(this, readResumeScope(process.env.AGENT_LAUNCHER_SHARED_DIR || directory));
  };

  const projectedContainers = new WeakSet<Container>();
  function installCompactTranscript(instance: InteractiveInstance, container: Container): void {
    if (projectedContainers.has(container)) return;
    projectedContainers.add(container);
    const nativeRender = container.render.bind(container);
    const nativeMouse = container.handleMouse.bind(container);
    const nativeInvalidate = container.invalidate.bind(container);
    const projected = new tui.Container();
    let rows = new WeakMap<Component, TranscriptRow>();
    const hiddenThinking = new WeakSet<Component>();
    container.invalidate = (): void => {
      rows = new WeakMap();
      nativeInvalidate();
    };

    function activityFor(row: Component): Activity | 'detail' | 'reply' | undefined {
      if (detailRows.has(row) || row instanceof SkillInvocationMessageComponent) return 'detail';
      if (row instanceof ToolExecutionComponent) {
        if (row.hideComponent) return 'detail';
        return { phase: toolPhase(row.toolName), outcome: row.isPartial || !row.result
          ? (instance.session.isStreaming ? 'running' : 'cancelled') : row.result.isError ? 'failed' : 'done' };
      }
      if (row instanceof BashExecutionComponent) {
        return { phase: 'local', outcome: row.status === 'error' ? 'failed' : row.status === 'complete' ? 'done' : row.status, exitCode: row.exitCode };
      }
      if (!(row instanceof AssistantMessageComponent)) return undefined;
      if (row.isStreaming) return { phase: 'respond', outcome: 'running' };
      const reason = row.lastMessage?.stopReason;
      if (reason === 'aborted' || reason === 'error' || reason === 'length') {
        return { phase: 'respond', outcome: reason === 'aborted' ? 'cancelled' : reason === 'error' ? 'failed' : 'truncated' };
      }
      if (row.hasToolCalls) return 'detail';
      if (!row.hideThinkingBlock) row.setHideThinkingBlock(true);
      if (row.hiddenThinkingLabel) row.setHiddenThinkingLabel('');
      hiddenThinking.add(row);
      return 'reply';
    }

    container.render = (width: number): string[] => {
      if (instance.toolOutputExpanded) {
        for (const row of container.children) {
          if (!(row instanceof AssistantMessageComponent) || !hiddenThinking.delete(row)) continue;
          row.setHiddenThinkingLabel(instance.hiddenThinkingLabel);
          row.setHideThinkingBlock(instance.hideThinkingBlock);
        }
        return nativeRender(width);
      }
      projected.children = compactTranscript(container.children, activityFor, (anchor, text): Component => {
        let row = rows.get(anchor);
        if (!row) {
          const cached: TranscriptRow = { text, component: {
              invalidate(): void { cached.lines = undefined; },
              render(columns: number): string[] {
                if (cached.text === 'Working...' && instance.activeStatusIndicator?.kind === 'working') return [];
                if (!cached.lines || cached.width !== columns) {
                  cached.width = columns;
                  cached.lines = [tui.truncateToWidth(cached.text, columns)];
                }
                return cached.lines;
              },
            } };
          row = cached;
          rows.set(anchor, row);
        } else if (row.text !== text) {
          row.text = text;
          row.lines = undefined;
        }
        return row.component;
      });
      return projected.render(width);
    };
    container.handleMouse = (event): ReturnType<Container['handleMouse']> => instance.toolOutputExpanded ? nativeMouse(event) : projected.handleMouse(event);
  }

  return main;
}

function ensurePiPatched(): Promise<(args: string[]) => Promise<void>> {
  patchPromise ??= patchPiRuntime().catch((error) => {
    patchPromise = undefined;
    throw error;
  });
  return patchPromise;
}

/** Launch Pi with the configured account environment. */
export async function startInteractivePi(piArgs: string[]): Promise<void> {
  process.title = 'pi';
  process.env.PI_CODING_AGENT = 'true';
  process.env.AI_AGENT = 'pi';
  const runMain = await ensurePiPatched();
  await runMain(piArgs);
}

const isEntrypoint = Boolean(process.argv[1]) && import.meta.url === pathToFileURL(process.argv[1]).href;
if (isEntrypoint) {
  await startInteractivePi(process.argv.slice(2));
}
