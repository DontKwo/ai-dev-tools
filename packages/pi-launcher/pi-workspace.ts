import { existsSync, readFileSync } from 'node:fs';
import { homedir } from 'node:os';
import { basename, join } from 'node:path';
import { stripVTControlCharacters } from 'node:util';
import type { ExtensionAPI, ExtensionCommandContext, ExtensionContext } from '@earendil-works/pi-coding-agent';
import { matchesKey, truncateToWidth, visibleWidth } from '@earendil-works/pi-tui';
import type { Quota } from './account-menu.ts';
import { deriveSessionTitle, registerActiveSession, unregisterActiveSession } from './active-sessions.ts';
import { renderFooterBar, type FooterUsageTotals, type LastTurnStats } from './footer-bar.ts';
import { checkStaleLauncherWarning } from './launcher-sync.ts';
import { registerStepChecklist } from './step-checklist.ts';
import type { AccountUsageSnapshot } from './usage-menu.ts';

const REFRESH_HOOK = Symbol.for('adt.pi.launcher.refreshAccount');
const REFRESH_FOOTER_HOOK = Symbol.for('adt.pi.launcher.refreshFooter');
const ORIGIN_ENTRY = 'launcher-origin';
const planEntry = 'adt-inspection-plan';
const CACHE_TTL_MS = 7 * 24 * 60 * 60_000;
const FOOTER_REFRESH_COOLDOWN_MS = 45_000;
const FOOTER_POLL_MS = 120_000;
const FOOTER_TICK_MS = 30_000;

async function openExternalHistory(args: string, ctx: ExtensionCommandContext): Promise<void> {
  if (!ctx.hasUI) return;
  const { archivedExternalTurns, historyExcerpt, historyTitle } = await import('./external-history.ts');
  const turns = archivedExternalTurns(ctx.sessionManager.getEntries());
  if (!turns.length) {
    ctx.ui.notify('No archived conversation text in this session.', 'info');
    return;
  }
  const request = args.trim();
  if (request === 'use' || request.startsWith('use ')) {
    try {
      ctx.ui.setEditorText(historyExcerpt(turns, request.slice(3).trim()));
      ctx.ui.notify('Excerpt added to your draft. Nothing sent.', 'info');
    } catch (error) {
      ctx.ui.notify(error instanceof Error ? error.message : String(error), 'error');
    }
    return;
  }
  let selected = request;
  if (!selected) {
    const choices = turns.map((turn, index) => `${index + 1}. ${turn.role}: ${historyTitle(turn.text)}`);
    const choice = await ctx.ui.select('Local transcript. Enter views a message. /history use N-M drafts an excerpt.', choices);
    if (choice === undefined) return;
    selected = choice.split('.', 1)[0];
  }
  const index = /^[1-9]\d*$/.test(selected) ? Number(selected) - 1 : -1;
  const turn = turns[index];
  if (!turn) {
    ctx.ui.notify(`Use /history, /history N, or /history use N-M. Messages: 1 to ${turns.length}.`, 'warning');
    return;
  }
  await ctx.ui.editor(`Local preview: message ${index + 1} of ${turns.length} (${turn.role}). Nothing is sent.`, turn.text);
}

function scrollOffset(data: string, before: number, page: number): number {
  if (matchesKey(data, 'up')) return Math.max(0, before - 1);
  if (matchesKey(data, 'down')) return before + 1;
  if (matchesKey(data, 'pageUp')) return Math.max(0, before - page);
  if (matchesKey(data, 'pageDown')) return before + page;
  return before;
}

async function openUsage(args: string, ctx: ExtensionCommandContext): Promise<void> {
  if (!ctx.hasUI) return;
  if (args.trim() && args.trim() !== 'all') { ctx.ui.notify('Use /usage or /usage all.', 'info'); return; }
  const { loadAccountUsage, renderRemainingUsage } = await import('./usage-menu.ts');
  await ctx.ui.custom<void>((tui, theme, _keys, done) => {
    let accounts: AccountUsageSnapshot[] = [];
    let selected = args.trim() === 'all' ? '' : process.env.AGENT_LAUNCHER_ACCOUNT_ID ?? '';
    let offset = 0;
    let pending = false;
    let feedback = '';
    const request = new AbortController();
    const page = (): number => Math.max(2, Math.min(24, tui.terminal.rows - 5));
    async function refresh(): Promise<void> {
      if (pending) return;
      pending = true;
      feedback = process.env.PI_OFFLINE ? 'Offline: reading saved limits' : 'Refreshing limits...';
      tui.requestRender();
      try {
        const scope = selected;
        if (!accounts.length || process.env.PI_OFFLINE) accounts = await loadAccountUsage(false, request.signal);
        if (!request.signal.aborted) tui.requestRender();
        if (!process.env.PI_OFFLINE && accounts.length && !request.signal.aborted) {
          const live = await loadAccountUsage(true, request.signal, accounts.some(({ id }) => id === scope) ? scope : undefined);
          const updates = new Map(live.map((row) => [row.id, row]));
          accounts = accounts.map((row) => updates.get(row.id) ?? row);
          const refreshFooter = (globalThis as Record<symbol, unknown>)[REFRESH_FOOTER_HOOK];
          if (typeof refreshFooter === 'function') {
            const active = live.find(({ id }) => id === process.env.AGENT_LAUNCHER_ACCOUNT_ID);
            (refreshFooter as (quota?: Quota) => void)(active?.quota);
          }
        }
        feedback = accounts.length ? '' : 'No linked accounts. Add one with /accounts.';
      } catch {
        feedback = accounts.length ? 'Live refresh failed. Showing saved limits.' : 'Could not load account limits. Press R to retry.';
      } finally {
        pending = false;
        if (!request.signal.aborted) tui.requestRender();
      }
    }
    const tick = setInterval((): void => { if (accounts.length) tui.requestRender(); }, 15_000).unref();
    const dispose = (): void => { clearInterval(tick); request.abort(); };
    void refresh();
    return {
      render(width: number): string[] {
        const current = accounts.find(({ id }) => id === selected);
        const rows = renderRemainingUsage(current ? [current] : accounts, width);
        offset = Math.min(offset, Math.max(0, rows.length - page()));
        const title = current ? `Account usage: ${stripVTControlCharacters(current.name).replace(/\p{Cc}/gu, ' ')}` : 'Account usage: All linked accounts';
        return [theme.bold(truncateToWidth(title, width)),
          ...(feedback ? [theme.fg('muted', truncateToWidth(feedback, width))] : []),
          ...rows.slice(offset, offset + page()),
          theme.fg('muted', truncateToWidth('Tab account  R refresh  Up/Down scroll  Esc close', width))];
      },
      invalidate(): void {},
      handleInput(data: string): void {
        if (matchesKey(data, 'escape') || matchesKey(data, 'enter')) { dispose(); done(); return; }
        if (/^r$/i.test(data)) void refresh();
        else if (matchesKey(data, 'tab') || matchesKey(data, 'shift+tab')) {
          const scopes = ['', ...accounts.map(({ id }) => id)];
          const step = matchesKey(data, 'tab') ? 1 : -1;
          const current = Math.max(0, scopes.indexOf(selected));
          selected = scopes[(current + step + scopes.length) % scopes.length];
          offset = 0;
        } else offset = scrollOffset(data, offset, page());
        tui.requestRender();
      },
      dispose,
    };
  });
}

function openContext(ctx: ExtensionCommandContext): void {
  const usage = ctx.getContextUsage();
  if (typeof usage?.tokens !== 'number' || !usage.contextWindow) { ctx.ui.notify('Context usage is unavailable for this turn.', 'info'); return; }
  const used = usage.tokens;
  const free = Math.max(0, usage.contextWindow - used);
  ctx.ui.notify(`Context: ${used.toLocaleString()} / ${usage.contextWindow.toLocaleString()} tokens. ${free.toLocaleString()} left. /compact to summarize, /session for cost.`, 'info');
}

async function openStatus(pi: ExtensionAPI, ctx: ExtensionCommandContext): Promise<void> {
  if (!ctx.hasUI) return;
  const branch = ctx.sessionManager.getBranch();
  const plan = branch.findLast((entry) => entry.type === 'custom' && entry.customType === planEntry);
  const planning = plan?.type === 'custom' && Array.isArray(plan.data);
  const usage = ctx.getContextUsage();
  const tokens = { input: 0, output: 0, cached: 0 };
  for (const entry of branch) {
    if (entry.type !== 'message' || entry.message.role !== 'assistant' || !entry.message.usage) continue;
    tokens.input += entry.message.usage.input;
    tokens.output += entry.message.usage.output;
    tokens.cached += entry.message.usage.cacheRead;
  }
  const count = (number: number): string => number.toLocaleString();
  const lines = [
    `Account: ${process.env.AGENT_LAUNCHER_ACCOUNT || 'Default profile'}`,
    `Model: ${ctx.model?.id ?? 'Not selected'}`,
    `Effort: ${pi.getThinkingLevel()}`,
    `Mode: ${planning ? 'Plan (inspection only)' : 'Normal'}  |  ${pi.getActiveTools().length} active tools`,
    `Context left: ${usage && typeof usage.tokens === 'number' && usage.contextWindow
      ? `${count(Math.max(0, usage.contextWindow - usage.tokens))} / ${count(usage.contextWindow)}` : 'Unavailable'}`,
    `Branch tokens: ${count(tokens.input)} input, ${count(tokens.output)} output`,
    `Cache reads: ${count(tokens.cached)} tokens`,
    `Workspace: ${basename(ctx.cwd)}`,
  ];
  const action = await ctx.ui.custom<'usage' | 'diff' | undefined>((tui, theme, _keys, done) => {
    let offset = 0;
    const page = (): number => Math.max(2, tui.terminal.rows - 6);
    return {
      render(width: number): string[] {
        offset = Math.min(offset, Math.max(0, lines.length - page()));
        const fit = (line: string): string => truncateToWidth(stripVTControlCharacters(line).replace(/\p{Cc}/gu, ' '), width);
        return [theme.bold(fit('Pi workspace status')), ...lines.slice(offset, offset + page()).map(fit),
          ...['U usage  D changes', 'Up/Down scroll  Esc close'].map((hint) => theme.fg('muted', fit(hint)))];
      },
      invalidate(): void {},
      handleInput(data: string): void {
        if (matchesKey(data, 'escape') || matchesKey(data, 'enter')) done(undefined);
        else if (/^u$/i.test(data)) done('usage');
        else if (/^d$/i.test(data)) done('diff');
        else { offset = scrollOffset(data, offset, page()); tui.requestRender(); }
      },
    };
  });
  if (action === 'usage') await openUsage('', ctx);
  else if (action === 'diff') await openDiff(pi, '', ctx);
}

async function openDiff(pi: ExtensionAPI, args: string, ctx: ExtensionCommandContext): Promise<void> {
  if (!ctx.hasUI) return;
  const mode = args.trim();
  if (mode && mode !== 'patch') { ctx.ui.notify('Use /diff for a summary or /diff patch to read changes.', 'info'); return; }
  const local = { cwd: ctx.cwd, timeout: 5000 };
  const git = ['--no-pager', '--no-optional-locks', '-c', 'core.quotepath=false', '-c', 'color.ui=never'];
  const results = await Promise.all([
    pi.exec('git', [...git, 'status', '--short', '--untracked-files=normal'], local),
    pi.exec('git', [...git, 'diff', '--no-ext-diff', '--no-textconv', '--cached', ...(mode ? [] : ['--stat']), '--'], local),
    pi.exec('git', [...git, 'diff', '--no-ext-diff', '--no-textconv', ...(mode ? [] : ['--stat']), '--'], local),
  ]).catch(() => undefined);
  if (!results || results.some((result) => result.code !== 0)) {
    ctx.ui.notify('Could not read Git changes. Check that Git is installed and this is a working tree.', 'error'); return;
  }
  const [status, staged, worktree] = results;
  const text = stripVTControlCharacters(`${status.stdout.trim() || 'No local changes.'}\n\nStaged\n${staged.stdout.trimEnd() || 'None'}\n\nUnstaged\n${worktree.stdout.trimEnd() || 'None'}`)
    .replace(/[^\P{Cc}\n\t]/gu, ' ');
  const lines = text.slice(0, 24_000).split('\n');
  if (text.length > 24_000) lines.push('[Preview capped at 24,000 characters]');
  await ctx.ui.custom<void>((tui, theme, _keys, done) => {
    let offset = 0;
    const page = (): number => Math.max(2, Math.min(24, tui.terminal.rows - 4));
    return {
      render(width: number): string[] {
        offset = Math.min(offset, Math.max(0, lines.length - page()));
        const rows = lines.slice(offset, offset + page()).map((line) => truncateToWidth(line.replace(/\t/g, '  '), width));
        return [theme.bold('Working tree changes'), ...rows, theme.fg('muted', truncateToWidth('Up/Down scroll  Esc close', width))];
      },
      invalidate(): void {},
      handleInput(data: string): void {
        if (matchesKey(data, 'escape') || matchesKey(data, 'enter')) { done(); return; }
        offset = scrollOffset(data, offset, page());
        tui.requestRender();
      },
    };
  });
}

function registerPlanMode(pi: ExtensionAPI): void {
  const inspection = new Set(['read', 'grep', 'find', 'ls']);
  let normalTools: string[] | undefined;
  function apply(next: string[] | undefined, ctx: ExtensionContext): void {
    if (next !== undefined) pi.setActiveTools(next.filter((tool) => inspection.has(tool)));
    else if (normalTools !== undefined) pi.setActiveTools(normalTools);
    normalTools = next;
    ctx.ui.setStatus('launcher-plan', next ? 'Plan: inspect only' : undefined);
  }
  function restore(ctx: ExtensionContext): void {
    const last = ctx.sessionManager.getBranch().findLast((entry) => entry.type === 'custom' && entry.customType === planEntry);
    const value: unknown = last?.type === 'custom' ? last.data : undefined;
    apply(Array.isArray(value) && value.every((tool) => typeof tool === 'string') ? value : undefined, ctx);
  }
  pi.on('session_start', (_event, ctx) => { restore(ctx); });
  pi.on('session_tree', (_event, ctx) => { restore(ctx); });
  pi.registerCommand('plan', {
    description: 'Toggle planning with inspection tools only',
    handler: async (args: string, ctx: ExtensionCommandContext): Promise<void> => {
      const action = args.trim();
      if (action && action !== 'on' && action !== 'off') { ctx.ui.notify('Use /plan, /plan on, or /plan off.', 'info'); return; }
      if (!ctx.isIdle()) { ctx.ui.notify('Wait for the current turn to finish before changing plan mode.', 'warning'); return; }
      const enable = action ? action === 'on' : normalTools === undefined;
      if (enable !== (normalTools !== undefined)) {
        const next = enable ? pi.getActiveTools() : undefined;
        apply(next, ctx);
        pi.appendEntry(planEntry, next ?? null);
      }
      ctx.ui.notify(enable ? 'Plan mode: inspection tools only.' : 'Plan mode off. Your previous tools are restored.', 'info');
    },
  });
  pi.on('before_agent_start', (event) => {
    if (normalTools !== undefined) event.systemPromptOptions.promptGuidelines.push('Plan mode is on. Inspect only, propose a plan, and wait for the user before editing.');
  });
  pi.on('tool_call', (event) => {
    if (normalTools !== undefined && !inspection.has(event.toolName)) return { block: true, reason: 'Plan mode only allows inspection tools.' };
  });
}

function registerActiveSessionTracking(pi: ExtensionAPI, sharedDir: string): { refresh: () => void } {
  let latestCtx: ExtensionContext | undefined;
  let exitHookInstalled = false;

  function sync(ctx: ExtensionContext, prompt?: string): void {
    latestCtx = ctx;
    const accountId = process.env.AGENT_LAUNCHER_ACCOUNT_ID;
    if (!accountId) return;
    const accountName = process.env.AGENT_LAUNCHER_ACCOUNT || accountId;
    try {
      registerActiveSession(sharedDir, {
        pid: process.pid,
        accountId,
        accountName,
        sessionId: ctx.sessionManager.getSessionId(),
        sessionFile: ctx.sessionManager.getSessionFile(),
        title: deriveSessionTitle({
          sessionName: ctx.sessionManager.getSessionName(),
          branch: ctx.sessionManager.getBranch(),
          cwd: ctx.cwd,
          prompt,
        }),
        cwd: ctx.cwd,
        updatedAt: Date.now(),
      });
    } catch (error: unknown) {
      void error;
    }
  }

  if (!exitHookInstalled && process.env.AGENT_LAUNCHER_ACCOUNT_ID) {
    exitHookInstalled = true;
    process.once('exit', () => {
      try { unregisterActiveSession(sharedDir, process.pid); } catch (error: unknown) { void error; }
    });
  }

  pi.on('session_start', (_event, ctx) => { sync(ctx); });
  pi.on('session_info_changed', (_event, ctx) => { sync(ctx); });
  pi.on('session_tree', (_event, ctx) => { sync(ctx); });
  pi.on('agent_settled', (_event, ctx) => { sync(ctx); });
  pi.on('before_agent_start', (event, ctx) => {
    if (event.messageType === 'user') sync(ctx, event.prompt);
  });
  pi.on('session_shutdown', (event) => {
    if (event.reason === 'quit') {
      try { unregisterActiveSession(sharedDir, process.pid); } catch (error: unknown) { void error; }
    }
  });

  return {
    refresh: (): void => { if (latestCtx) sync(latestCtx); },
  };
}

type UsageSample = {
  input?: number;
  output?: number;
  cacheRead?: number;
  cacheWrite?: number;
  cost?: { total?: number };
};

function addUsageSample(totals: FooterUsageTotals, sample?: UsageSample): void {
  if (!sample) return;
  totals.input += sample.input ?? 0;
  totals.output += sample.output ?? 0;
  totals.cacheRead += sample.cacheRead ?? 0;
  totals.cacheWrite += sample.cacheWrite ?? 0;
  totals.cost += sample.cost?.total ?? 0;
}

function computeEntriesUsage(entries: readonly unknown[]): { usage: FooterUsageTotals; latestCacheHitRate?: number } {
  const usage: FooterUsageTotals = { input: 0, output: 0, cacheRead: 0, cacheWrite: 0, cost: 0 };
  let latestCacheHitRate: number | undefined;
  for (const raw of entries) {
    if (!raw || typeof raw !== 'object') continue;
    const entry = raw as { type?: string; usage?: UsageSample; message?: { role?: string; usage?: UsageSample } };
    if (entry.type === 'usage') {
      addUsageSample(usage, entry.usage);
    } else if (entry.type === 'message' && entry.message?.role === 'assistant') {
      const sample = entry.message.usage;
      addUsageSample(usage, sample);
      const promptTokens = (sample?.input ?? 0) + (sample?.cacheRead ?? 0) + (sample?.cacheWrite ?? 0);
      latestCacheHitRate = promptTokens > 0 ? ((sample?.cacheRead ?? 0) / promptTokens) * 100 : undefined;
    } else if (entry.type === 'message' && entry.message?.role === 'toolResult') {
      addUsageSample(usage, entry.message.usage);
    } else if (entry.type === 'branch_summary' || entry.type === 'compaction') {
      addUsageSample(usage, entry.usage);
    }
  }
  return { usage, latestCacheHitRate };
}

function readCompactionSettings(cwd: string): { enabled: boolean; reserveTokens: number } {
  const agentDir = process.env.PI_CODING_AGENT_DIR || join(homedir(), '.pi', 'agent');
  let enabled = true;
  let reserveTokens = 16_384;
  for (const file of [join(agentDir, 'settings.json'), join(cwd, '.pi', 'settings.json')]) {
    if (!existsSync(file)) continue;
    try {
      const parsed = JSON.parse(readFileSync(file, 'utf8').replace(/^\uFEFF/, '')) as {
        compaction?: { enabled?: boolean; reserveTokens?: number };
      };
      if (typeof parsed.compaction?.enabled === 'boolean') enabled = parsed.compaction.enabled;
      if (typeof parsed.compaction?.reserveTokens === 'number' && parsed.compaction.reserveTokens > 0) {
        reserveTokens = parsed.compaction.reserveTokens;
      }
    } catch {
      continue;
    }
  }
  return { enabled, reserveTokens };
}

function readCachedFooterQuota(sharedDir: string, cacheKey?: string): { quota?: Quota; checkedAt?: number } {
  if (!cacheKey) return {};
  const file = join(sharedDir, 'launcher-usage', `${cacheKey}.json`);
  try {
    const parsed = JSON.parse(readFileSync(file, 'utf8').replace(/^\uFEFF/, '')) as { checkedAt?: number; quota?: Quota };
    const age = typeof parsed.checkedAt === 'number' ? Date.now() - parsed.checkedAt : CACHE_TTL_MS;
    if (age >= 0 && age < CACHE_TTL_MS && parsed.quota) {
      return { quota: parsed.quota, checkedAt: parsed.checkedAt };
    }
  } catch {
    return {};
  }
  return {};
}

function deriveDriver(): 'codex' | 'antigravity' | undefined {
  const envDriver = process.env.AGENT_LAUNCHER_ACCOUNT_DRIVER;
  if (envDriver === 'codex' || envDriver === 'antigravity') return envDriver;
  const provider = process.env.AGENT_LAUNCHER_PI_PROVIDER;
  if (provider === 'openai-codex') return 'codex';
  if (provider === 'antigravity-acp-cli') return 'antigravity';
  return undefined;
}

export default function piWorkspace(pi: ExtensionAPI): void {
  registerStepChecklist(pi);
  const initialAccount = process.env.AGENT_LAUNCHER_ACCOUNT;
  if (!initialAccount) return;
  const sharedDir = process.env.AGENT_LAUNCHER_SHARED_DIR || join(homedir(), '.pi', 'agent');
  const sessionTracker = registerActiveSessionTracking(pi, sharedDir);
  pi.registerCommand('history', { description: 'View imported text locally or draft a numbered excerpt', handler: openExternalHistory });
  pi.registerCommand('usage', { description: 'Show remaining provider limits and time until reset', handler: openUsage });
  pi.registerCommand('status', { description: 'Show model, account, plan mode and session token use', handler: (_args: string, ctx: ExtensionCommandContext): Promise<void> => openStatus(pi, ctx) });
  pi.registerCommand('context', { description: 'Show tokens used and remaining in the current context', handler: async (_args: string, ctx: ExtensionCommandContext): Promise<void> => { openContext(ctx); } });
  pi.registerCommand('diff', { description: 'Review local Git changes without using a model', handler: (args: string, ctx: ExtensionCommandContext): Promise<void> => openDiff(pi, args, ctx) });
  registerPlanMode(pi);
  pi.registerCommand('handoff', {
    description: 'Continue with a compact handoff and compare account limits',
    handler: async (args: string, ctx: ExtensionCommandContext): Promise<void> => {
      if (!ctx.hasUI) return;
      const open = (globalThis as Record<symbol, unknown>)[Symbol.for('adt.pi.launcher.handoff')];
      if (typeof open !== 'function') {
        ctx.ui.notify('Open Pi with the ai-dev-tools launcher to use /handoff.', 'error');
        return;
      }
      (open as (args: string) => void)(args.trim());
    },
  });

  let scheduleQuotaRefresh = (_force?: boolean): void => {};
  let activeTurnStartedAt: number | undefined;
  let turnStartUsage: FooterUsageTotals | undefined;
  let lastTurn: LastTurnStats | undefined;
  let workingTick: NodeJS.Timeout | undefined;
  let renderTurnFooter = (): void => {};
  let checkedStaleLauncher = false;

  const stopWorkingTick = (): void => {
    if (!workingTick) return;
    clearInterval(workingTick);
    workingTick = undefined;
  };

  pi.on('agent_start', (_event, ctx) => {
    activeTurnStartedAt = Date.now();
    turnStartUsage = computeEntriesUsage(ctx.sessionManager.getEntries()).usage;
    stopWorkingTick();
    workingTick = setInterval((): void => { renderTurnFooter(); }, 1000);
    workingTick.unref();
    renderTurnFooter();
  });

  pi.on('agent_settled', (_event, ctx) => {
    stopWorkingTick();
    if (activeTurnStartedAt !== undefined) {
      const current = computeEntriesUsage(ctx.sessionManager.getEntries()).usage;
      lastTurn = {
        durationMs: Math.max(0, Date.now() - activeTurnStartedAt),
        inputDelta: Math.max(0, current.input - (turnStartUsage?.input ?? current.input)),
        outputDelta: Math.max(0, current.output - (turnStartUsage?.output ?? current.output)),
      };
      activeTurnStartedAt = undefined;
      turnStartUsage = undefined;
    }
    scheduleQuotaRefresh(false);
    renderTurnFooter();
  });

  pi.on('session_shutdown', () => {
    stopWorkingTick();
    activeTurnStartedAt = undefined;
    turnStartUsage = undefined;
  });

  pi.on('session_start', async (_event, ctx) => {
    stopWorkingTick();
    activeTurnStartedAt = undefined;
    turnStartUsage = undefined;
    lastTurn = undefined;
    const accountId = process.env.AGENT_LAUNCHER_ACCOUNT_ID;
    const driver = deriveDriver();
    if (accountId && driver) {
      const hasOrigin = ctx.sessionManager.getEntries().some(
        (entry) => entry.type === 'custom' && entry.customType === ORIGIN_ENTRY,
      );
      if (!hasOrigin) {
        pi.appendEntry(ORIGIN_ENTRY, {
          accountId,
          accountName: process.env.AGENT_LAUNCHER_ACCOUNT || initialAccount,
          driver,
          provider: process.env.AGENT_LAUNCHER_PI_PROVIDER,
          source: driver === 'codex' ? 'Codex' : 'Antigravity',
        });
      }
    }
    if (!ctx.hasUI) return;
    if (!checkedStaleLauncher) {
      checkedStaleLauncher = true;
      const staleWarning = checkStaleLauncherWarning(import.meta.dirname, ctx.cwd, homedir());
      if (staleWarning) ctx.ui.notify(staleWarning, 'warning');
    }
    ctx.ui.setToolsExpanded(false);
    let activeAccount = process.env.AGENT_LAUNCHER_ACCOUNT || initialAccount;
    let invalidateHeader = (): void => {};
    let requestFooterRender = (): void => {};
    const initialCached = readCachedFooterQuota(sharedDir, process.env.AGENT_LAUNCHER_ACCOUNT_CACHE_KEY);
    let footerQuota: Quota | undefined = initialCached.quota;
    let footerQuotaCheckedAt: number | undefined = initialCached.checkedAt;
    let footerQuotaState: 'cached' | 'live' | 'checking' | 'unavailable' = initialCached.quota
      ? 'cached'
      : process.env.PI_OFFLINE ? 'unavailable' : 'checking';
    let lastRefreshAt = 0;
    let refreshController: AbortController | undefined;
    let refreshInFlight = false;

    const refreshLiveQuota = async (force: boolean): Promise<void> => {
      if (process.env.PI_OFFLINE || !accountId || refreshInFlight) return;
      const now = Date.now();
      if (!force && now - lastRefreshAt < FOOTER_REFRESH_COOLDOWN_MS) return;
      refreshInFlight = true;
      lastRefreshAt = now;
      if (!footerQuota) footerQuotaState = 'checking';
      requestFooterRender();
      refreshController?.abort();
      const controller = new AbortController();
      refreshController = controller;
      try {
        const { loadAccountUsage } = await import('./usage-menu.ts');
        const rows = await loadAccountUsage(true, controller.signal, accountId);
        if (controller.signal.aborted) return;
        const match = rows.find((row) => row.id === accountId);
        if (match?.quota) {
          footerQuota = match.quota;
          footerQuotaCheckedAt = Date.now();
          footerQuotaState = match.state === 'live' ? 'live' : 'cached';
        } else if (!footerQuota) {
          footerQuotaState = 'unavailable';
        }
      } catch {
        if (!controller.signal.aborted && !footerQuota) footerQuotaState = 'unavailable';
      } finally {
        refreshInFlight = false;
        if (!controller.signal.aborted) requestFooterRender();
      }
    };
    scheduleQuotaRefresh = (force = false): void => {
      void refreshLiveQuota(force);
    };

    (globalThis as Record<symbol, unknown>)[REFRESH_FOOTER_HOOK] = (quota?: Quota): void => {
      if (quota) {
        footerQuota = quota;
        footerQuotaCheckedAt = Date.now();
        footerQuotaState = 'live';
        requestFooterRender();
      } else {
        void refreshLiveQuota(true);
      }
    };

    (globalThis as Record<symbol, unknown>)[REFRESH_HOOK] = (nextName: string): void => {
      activeAccount = nextName;
      process.env.AGENT_LAUNCHER_ACCOUNT = nextName;
      invalidateHeader();
      ctx.ui.setStatus('launcher-account', nextName);
      sessionTracker.refresh();
      requestFooterRender();
    };

    ctx.ui.setHeader((_tui, theme) => {
      let cached: { width: number; account: string; lines: string[] } | undefined;
      invalidateHeader = (): void => { cached = undefined; };
      return {
        invalidate(): void { cached = undefined; },
        render(width: number): string[] {
          const current = process.env.AGENT_LAUNCHER_ACCOUNT || activeAccount;
          if (cached?.width === width && cached.account === current) return cached.lines;
          const title = 'Pi  /  ' + current.replace(/\p{Cc}/gu, ' ');
          const project = basename(ctx.cwd).replace(/\p{Cc}/gu, ' ');
          const commands = '/resume  /status  /handoff';
          const details = 'Ctrl+O details';
          const hint = width >= 45 ? [commands + '  ' + details] : [commands, details];
          const heading = title + (visibleWidth(title) + visibleWidth(project) + 5 <= width ? '  /  ' + project : '');
          const lines = [
            theme.bold(theme.fg('accent', truncateToWidth(heading, width))),
            ...hint.map((line) => theme.fg('muted', truncateToWidth(line, width))),
            '',
          ];
          cached = { width, account: current, lines };
          return lines;
        },
      };
    });
    ctx.ui.setStatus('launcher-account', activeAccount);

    const compaction = readCompactionSettings(ctx.cwd);
    const homeDir = homedir();
    ctx.ui.setFooter((tui, theme, footerData) => {
      requestFooterRender = (): void => tui.requestRender();
      renderTurnFooter = (): void => tui.requestRender();
      const unsubBranch = footerData.onBranchChange(() => tui.requestRender());
      const pollTimer = setInterval((): void => { void refreshLiveQuota(true); }, FOOTER_POLL_MS);
      pollTimer.unref();
      const tickTimer = setInterval((): void => { tui.requestRender(); }, FOOTER_TICK_MS);
      tickTimer.unref();
      let statsCache: {
        sessionId: string;
        leafId: string | null;
        entryCount: number;
        usage: FooterUsageTotals;
        latestCacheHitRate?: number;
      } | undefined;

      const getStats = (): { usage: FooterUsageTotals; latestCacheHitRate?: number } => {
        const sessionId = ctx.sessionManager.getSessionId();
        const leafId = ctx.sessionManager.getLeafId();
        const entries = ctx.sessionManager.getEntries();
        const entryCount = entries.length;
        if (statsCache && statsCache.sessionId === sessionId && statsCache.leafId === leafId && statsCache.entryCount === entryCount) {
          return statsCache;
        }
        const computed = computeEntriesUsage(entries);
        statsCache = { sessionId, leafId, entryCount, ...computed };
        return statsCache;
      };

      void refreshLiveQuota(true);

      return {
        dispose(): void {
          unsubBranch();
          clearInterval(pollTimer);
          clearInterval(tickTimer);
          stopWorkingTick();
          refreshController?.abort();
          requestFooterRender = (): void => {};
          renderTurnFooter = (): void => {};
        },
        invalidate(): void {
          statsCache = undefined;
        },
        render(width: number): string[] {
          const { usage, latestCacheHitRate } = getStats();
          const contextUsage = ctx.getContextUsage();
          const contextWindow = contextUsage?.contextWindow ?? ctx.model?.contextWindow ?? 0;
          return renderFooterBar({
            cwd: ctx.cwd,
            home: homeDir,
            gitBranch: footerData.getGitBranch(),
            sessionName: ctx.sessionManager.getSessionName(),
            modelId: ctx.model?.id,
            provider: ctx.model?.provider,
            thinkingLevel: pi.getThinkingLevel(),
            supportsReasoning: ctx.model?.reasoning,
            usage,
            latestCacheHitRate,
            contextTokens: contextUsage?.tokens ?? null,
            contextWindow,
            contextPercent: contextUsage?.percent ?? null,
            autoCompactEnabled: compaction.enabled,
            reserveTokens: compaction.reserveTokens,
            accountName: process.env.AGENT_LAUNCHER_ACCOUNT || activeAccount,
            accountDriver: driver,
            quota: footerQuota,
            quotaState: footerQuotaState,
            quotaCheckedAt: footerQuotaCheckedAt,
            activeTurnStartedAt,
            lastTurn,
            extraStatuses: footerData.getExtensionStatuses(),
          }, width, theme);
        },
      };
    });
  });
}

