import { isAbsolute, relative, resolve, sep } from 'node:path';
import { stripVTControlCharacters } from 'node:util';
import stringWidth from 'string-width';
import { formatResetCountdown } from './format-duration.ts';
import type { Quota } from './account-menu.ts';
import type { Windows } from './quota-recovery.ts';

const graphemes = new Intl.Segmenter(undefined, { granularity: 'grapheme' });

function visibleWidth(text: string): number {
  return stringWidth(stripVTControlCharacters(text));
}

function truncateToWidth(text: string, width: number, ellipsis: string = '...'): string {
  if (width <= 0) return '';
  if (visibleWidth(text) <= width) return text;
  const suffixWidth = visibleWidth(ellipsis);
  const target = Math.max(0, width - suffixWidth);
  let out = '';
  let used = 0;
  let i = 0;
  while (i < text.length) {
    if (text[i] === '\x1b') {
      const match = /^\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07\x1b]*(?:\x07|\x1b\\)|[@-Z\\-_])/.exec(text.slice(i));
      if (match) {
        out += match[0];
        i += match[0].length;
        continue;
      }
    }
    const nextEsc = text.indexOf('\x1b', i);
    const plain = nextEsc === -1 ? text.slice(i) : text.slice(i, nextEsc);
    for (const { segment } of graphemes.segment(plain)) {
      const segWidth = stringWidth(segment);
      if (used + segWidth > target) {
        return `${out}${ellipsis}${out.includes('\x1b') ? '\x1b[0m' : ''}`;
      }
      out += segment;
      used += segWidth;
    }
    i = nextEsc === -1 ? text.length : nextEsc;
  }
  return out;
}

export type FooterThemeColor = 'muted' | 'dim' | 'text' | 'accent' | 'warning' | 'error' | 'success';

export type FooterTheme = {
  fg: (color: FooterThemeColor, text: string) => string;
  bold: (text: string) => string;
};

export type FooterUsageTotals = {
  input: number;
  output: number;
  cacheRead: number;
  cacheWrite: number;
  cost: number;
};

export type LastTurnStats = {
  durationMs: number;
  inputDelta: number;
  outputDelta: number;
};

export type FooterBarData = {
  cwd: string;
  home?: string;
  gitBranch?: string | null;
  sessionName?: string;
  modelId?: string;
  provider?: string;
  thinkingLevel?: string;
  supportsReasoning?: boolean;
  usage: FooterUsageTotals;
  latestCacheHitRate?: number;
  contextTokens: number | null;
  contextWindow: number;
  contextPercent: number | null;
  autoCompactEnabled: boolean;
  reserveTokens: number;
  accountName?: string;
  accountDriver?: 'codex' | 'antigravity';
  quota?: Quota;
  quotaState: 'cached' | 'live' | 'checking' | 'unavailable';
  quotaCheckedAt?: number;
  activeTurnStartedAt?: number;
  lastTurn?: LastTurnStats;
  extraStatuses?: ReadonlyMap<string, string>;
  now?: number;
};

const DEFAULT_RESERVE_TOKENS = 16_384;

/** Format token counts compactly while preserving readability. */
export function formatFooterTokens(count: number): string {
  if (!Number.isFinite(count) || count < 0) return '0';
  if (count < 1000) return `${Math.round(count)}`;
  if (count < 10_000) return `${(count / 1000).toFixed(1)}k`;
  if (count < 1_000_000) return `${Math.round(count / 1000)}k`;
  if (count < 10_000_000) return `${(count / 1_000_000).toFixed(1)}M`;
  return `${Math.round(count / 1_000_000)}M`;
}

/** Format an elapsed turn duration in seconds or minutes+seconds. */
export function formatTurnDuration(ms: number): string {
  if (!Number.isFinite(ms) || ms < 1000) return '<1s';
  const totalSeconds = Math.round(ms / 1000);
  if (totalSeconds < 60) return `${totalSeconds}s`;
  const minutes = Math.floor(totalSeconds / 60);
  const seconds = totalSeconds % 60;
  return seconds > 0 ? `${minutes}m${seconds}s` : `${minutes}m`;
}

/** Format a workspace path relative to home with `~` when inside the home directory. */
export function formatFooterCwd(cwd: string, home?: string): string {
  if (!home) return cwd;
  const resolvedCwd = resolve(cwd);
  const resolvedHome = resolve(home);
  const rel = relative(resolvedHome, resolvedCwd);
  const inside = rel === '' || (rel !== '..' && !rel.startsWith(`..${sep}`) && !isAbsolute(rel));
  if (!inside) return cwd;
  return rel === '' ? '~' : `~${sep}${rel}`;
}

/** Build a plain or ANSI-colored theme adapter for standalone footer rendering and tests. */
export function createAnsiFooterTheme(color: boolean = true): FooterTheme {
  if (!color) {
    return { fg: (_color, text): string => text, bold: (text): string => text };
  }
  const codes: Record<FooterThemeColor, string> = {
    muted: '90',
    dim: '2',
    text: '37',
    accent: '36',
    warning: '33',
    error: '31',
    success: '32',
  };
  return {
    fg: (token, text): string => `\x1b[${codes[token]}m${text}\x1b[39m`,
    bold: (text): string => `\x1b[1m${text}\x1b[22m`,
  };
}

/** Select the quota windows matching the currently active model and account driver. */
export function selectActiveQuotaWindows(
  quota: Quota | undefined,
  driver: 'codex' | 'antigravity' | undefined,
  modelId: string | undefined,
): { label?: string; windows?: Windows } {
  if (!quota) return {};
  if (driver === 'antigravity' && modelId && /^(claude|gpt)[-_.]/i.test(modelId)) {
    const match = quota.extra?.find(({ label }) => /claude|gpt/i.test(label));
    if (match) return { label: match.label, windows: match.windows };
  }
  return { label: quota.label, windows: quota.primary };
}

function joinColumns(left: string, right: string, width: number): string {
  if (width <= 0) return '';
  if (!right) return truncateToWidth(left, width, '...');
  const leftWidth = visibleWidth(left);
  const rightWidth = visibleWidth(right);
  const minGap = 2;
  if (leftWidth + minGap + rightWidth <= width) {
    return left + ' '.repeat(width - leftWidth - rightWidth) + right;
  }
  const maxRight = Math.max(0, width - leftWidth - minGap);
  if (maxRight >= 10) {
    const trimmedRight = truncateToWidth(right, maxRight, '...');
    const gap = Math.max(minGap, width - leftWidth - visibleWidth(trimmedRight));
    return truncateToWidth(left + ' '.repeat(gap) + trimmedRight, width, '...');
  }
  return truncateToWidth(left, width, '...');
}

function quotaColor(used: number): FooterThemeColor {
  if (used >= 90) return 'error';
  if (used >= 75) return 'warning';
  return 'text';
}

function contextColor(percent: number): FooterThemeColor {
  if (percent > 90) return 'error';
  if (percent > 70) return 'warning';
  return 'text';
}

function formatWindowSummary(
  label: string,
  used: number | undefined,
  resetAt: number | undefined,
  disabled: true | undefined,
  state: FooterBarData['quotaState'],
  now: number,
  compact: boolean,
  theme: FooterTheme,
): string {
  const key = theme.fg('muted', `${label}: `);
  if (disabled) return key + theme.fg('muted', 'off');
  if (used === undefined || !Number.isFinite(used)) {
    return key + theme.fg('muted', state === 'checking' ? '...' : 'n/a');
  }
  const pct = used === 100 ? 100 : Math.min(99, Math.round(used));
  const countdown = formatResetCountdown(resetAt, now);
  const pctText = theme.fg(quotaColor(pct), compact ? `${pct}%` : `${pct}% used`);
  if (!countdown) return key + pctText;
  const resetText = compact ? `(${countdown})` : `(resets ${countdown})`;
  return `${key}${pctText} ${theme.fg('muted', resetText)}`;
}

function buildContextSegment(data: FooterBarData, compact: boolean, narrow: boolean, theme: FooterTheme): string {
  const reserve = data.reserveTokens > 0 ? data.reserveTokens : DEFAULT_RESERVE_TOKENS;
  const windowTokens = data.contextWindow;
  const usedTokens = data.contextTokens;
  const prefix = theme.fg('muted', narrow ? 'Ctx ' : compact ? 'Ctx: ' : 'Context: ');
  if (usedTokens === null || !Number.isFinite(usedTokens)) {
    const winStr = windowTokens > 0 ? formatFooterTokens(windowTokens) : '?';
    const suffix = data.autoCompactEnabled ? ' (auto-compact)' : '';
    return `${prefix}${theme.fg('text', `?/${winStr}`)}${theme.fg('muted', suffix)}`;
  }
  const rawPct = data.contextPercent ?? (windowTokens > 0 ? (usedTokens / windowTokens) * 100 : 0);
  const pctStr = `${rawPct.toFixed(1)}%`;
  const coloredPct = theme.fg(contextColor(rawPct), pctStr);
  if (windowTokens <= 0) return `${prefix}${coloredPct}`;
  const fraction = `${formatFooterTokens(usedTokens)}/${formatFooterTokens(windowTokens)}`;
  if (!data.autoCompactEnabled) {
    return narrow ? `${prefix}${coloredPct}` : `${prefix}${coloredPct} ${theme.fg('muted', `(${fraction}, auto off)`)}`;
  }
  const compactAt = Math.max(0, windowTokens - reserve);
  const untilCompact = Math.max(0, compactAt - usedTokens);
  const compactLabel = untilCompact === 0
    ? theme.fg('warning', 'auto-compact due')
    : compact
      ? theme.fg('muted', `${formatFooterTokens(untilCompact)} to compact`)
      : theme.fg('muted', `${formatFooterTokens(untilCompact)} to auto-compact`);
  if (narrow) {
    return `${prefix}${coloredPct} ${theme.fg('muted', `(${formatFooterTokens(untilCompact)} left)`)}`;
  }
  return `${prefix}${coloredPct} ${theme.fg('muted', `(${fraction}, `)}${compactLabel}${theme.fg('muted', ')')}`;
}

function buildModelSummary(data: FooterBarData, compact: boolean, theme: FooterTheme): string {
  const modelId = data.modelId || 'no-model';
  const prefix = compact ? '' : theme.fg('muted', 'Model: ');
  if (!data.supportsReasoning && !data.thinkingLevel) {
    return `${prefix}${theme.fg('text', modelId)}`;
  }
  const level = data.thinkingLevel || 'off';
  const effort = level === 'off' ? 'thinking off' : compact ? level : `${level} effort`;
  return `${prefix}${theme.fg('text', modelId)}${theme.fg('muted', ` \u2022 ${effort}`)}`;
}

/** Render the 3-line labeled Pi bottom bar with session stats, auto-compact headroom, and account limits. */
export function renderFooterBar(data: FooterBarData, width: number, theme: FooterTheme): string[] {
  if (width <= 0) return [];
  const now = data.now ?? Date.now();
  const wide = width >= 104;
  const narrow = width < 68;

  // Line 1: workspace path, git branch, session name, extra statuses, and model + effort.
  const cwdText = formatFooterCwd(data.cwd, data.home);
  const branchText = data.gitBranch ? ` (${data.gitBranch})` : '';
  const nameText = data.sessionName ? ` \u2022 ${data.sessionName}` : '';
  const statusBadges: string[] = [];
  if (data.extraStatuses) {
    for (const [key, value] of [...data.extraStatuses.entries()].sort(([a], [b]) => a.localeCompare(b))) {
      if (key === 'launcher-account' || !value.trim()) continue;
      statusBadges.push(value.replace(/[\r\n\t]/g, ' ').replace(/ +/g, ' ').trim());
    }
  }
  const badgeStr = statusBadges.length ? `  [${statusBadges.join(' \u00b7 ')}]` : '';
  const line1Left = theme.fg('muted', `${cwdText}${branchText}${nameText}`) + (badgeStr ? theme.fg('warning', badgeStr) : '');
  const line1Right = buildModelSummary(data, narrow, theme);
  const line1 = joinColumns(line1Left, line1Right, width);

  // Line 2: labeled token counts, cache hit rate, dollar cost, and context / auto-compact headroom.
  const sepToken = theme.fg('dim', narrow ? ' ' : '  |  ');
  const inStr = `${theme.fg('muted', 'In ')}${theme.fg('text', formatFooterTokens(data.usage.input))}`;
  const outStr = `${theme.fg('muted', 'Out ')}${theme.fg('text', formatFooterTokens(data.usage.output))}`;
  const tokensPrefix = wide ? theme.fg('muted', 'Tokens: ') : '';
  const cacheStr = !narrow && data.usage.cacheRead > 0
    ? `  ${theme.fg('muted', wide ? 'Cached ' : 'Cache ')}${theme.fg('text', formatFooterTokens(data.usage.cacheRead))}`
      + (wide && data.latestCacheHitRate !== undefined ? theme.fg('muted', ` (${data.latestCacheHitRate.toFixed(0)}% hit)`) : '')
    : '';
  const tokensPart = `${tokensPrefix}${inStr}  ${outStr}${cacheStr}`;
  const costDecimals = narrow && data.usage.cost >= 1 ? 2 : 3;
  const costLabel = narrow ? '' : theme.fg('muted', wide ? 'Cost: ' : 'Cost ');
  const costPart = `${costLabel}${theme.fg('text', `$${data.usage.cost.toFixed(costDecimals)}`)}`;
  const contextPart = buildContextSegment(data, !wide, narrow, theme);
  const line2 = truncateToWidth(`${tokensPart}${sepToken}${costPart}${sepToken}${contextPart}`, width, '...');

  // Line 3: active account name, 5-hour and weekly usage %, and reset countdowns.
  const accountLabel = data.accountName || 'Default profile';
  const { label: quotaGroup, windows } = selectActiveQuotaWindows(data.quota, data.accountDriver, data.modelId);
  const groupTag = wide && quotaGroup && data.accountDriver === 'antigravity' && /claude|gpt/i.test(quotaGroup)
    ? theme.fg('muted', ` (${quotaGroup})`)
    : '';
  const accountPart = `${wide ? theme.fg('muted', 'Account: ') : ''}${theme.bold(theme.fg('accent', accountLabel))}${groupTag}`;
  const fiveHourPart = formatWindowSummary('5h', windows?.fiveHour, windows?.fiveHourResetAt, windows?.fiveHourDisabled, data.quotaState, now, !wide, theme);
  const weekPart = formatWindowSummary(narrow ? 'Wk' : 'Week', windows?.weekly, windows?.weeklyResetAt, windows?.weeklyDisabled, data.quotaState, now, !wide, theme);
  const line3Left = `${accountPart}${theme.fg('dim', narrow ? ' | ' : '  |  ')}${fiveHourPart}${theme.fg('dim', narrow ? ' | ' : '  |  ')}${weekPart}`;
  let stateHint = '';
  if (data.activeTurnStartedAt !== undefined) {
    const elapsed = formatTurnDuration(Math.max(0, now - data.activeTurnStartedAt));
    stateHint = theme.fg('warning', `Working ${elapsed}`);
  } else if (data.lastTurn && width >= 82) {
    const duration = formatTurnDuration(data.lastTurn.durationMs);
    const inDelta = formatFooterTokens(data.lastTurn.inputDelta);
    const outDelta = formatFooterTokens(data.lastTurn.outputDelta);
    const delta = wide ? `+${inDelta} in / ${outDelta} out` : `+${inDelta}/${outDelta}`;
    stateHint = theme.fg('muted', `Last: ${duration} (${delta})`);
  } else if (data.quotaState === 'checking') {
    stateHint = theme.fg('muted', 'updating limits...');
  } else if (data.quotaState === 'cached' && wide) {
    stateHint = theme.fg('muted', 'cached');
  }
  const line3 = joinColumns(line3Left, stateHint, width);

  return [line1, line2, line3];
}
