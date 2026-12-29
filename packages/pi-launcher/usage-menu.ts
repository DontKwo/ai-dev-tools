import { execFile } from 'node:child_process';
import { join } from 'node:path';
import { promisify, stripVTControlCharacters } from 'node:util';
import stringWidth from 'string-width';
import type { AccountUsage } from './account-menu.ts';
import { formatInUseLabel } from './active-sessions.ts';
import { formatResetCountdown } from './format-duration.ts';
import type { Windows } from './quota-recovery.ts';

export type AccountUsageSnapshot = AccountUsage & { id: string };
type UsageRow = Windows & { number?: number; name?: string; group: string; inUse?: string[] };
const run = promisify(execFile);

export async function loadAccountUsage(live: boolean, signal: AbortSignal, accountId?: string): Promise<AccountUsageSnapshot[]> {
  const { stdout } = await run(process.execPath,
    [join(import.meta.dirname, 'launcher.ts'), 'pi', '-b', '--usage-json', live ? 'live' : 'cached', ...(accountId ? ['--usage-account', accountId] : [])],
    { signal, timeout: 20_000, windowsHide: true });
  return JSON.parse(stdout) as AccountUsageSnapshot[];
}
const graphemes = new Intl.Segmenter(undefined, { granularity: 'grapheme' });
export function cell(label: string, width: number): string {
  const clean = stripVTControlCharacters(label).replace(/\p{Cc}/gu, ' ');
  const size = stringWidth(clean);
  if (size <= width) return clean + ' '.repeat(width - size);
  let result = '';
  let used = 0;
  for (const { segment } of graphemes.segment(clean)) {
    const size = stringWidth(segment);
    if (used + size >= width) break;
    result += segment;
    used += size;
  }
  return result + '\u2026' + ' '.repeat(width - used - 1);
}

export function renderRemainingUsage(accounts: readonly AccountUsageSnapshot[], width: number, now: number = Date.now()): string[] {
  const fitted = (line: string): string => cell(line, Math.max(1, width)).trimEnd();
  const window = (label: string, used: number | undefined, resetAt: number | undefined, disabled?: true): string[] => {
    const remaining = used === undefined || !Number.isFinite(used) ? undefined : Math.max(0, Math.min(100, 100 - used));
    const value = disabled ? 'disabled' : remaining === undefined ? 'unavailable'
      : remaining > 0 && remaining < 1 ? '<1% left' : `${Math.floor(remaining)}% left`;
    const countdown = disabled ? '' : formatResetCountdown(resetAt, now);
    const when = countdown === 'now' ? 'Reset due' : countdown ? `Reset in ${countdown}` : '';
    const compact = `${label} ${value}`;
    if (width >= 44) return [fitted(`  ${label.padEnd(9)} ${value.padEnd(12)}  ${when}`)];
    return !when || stringWidth(`${compact} ${when}`) <= width
      ? [fitted(`${compact} ${when}`)] : [fitted(compact), fitted(`  ${when}`)];
  };
  return accounts.flatMap((account) => {
    const source = account.duplicateOf ? 'duplicate sign-in' : account.state === 'live' ? 'live' : account.quota ? 'cached' : account.signIn ? 'sign-in required' : 'unavailable';
    const inUseTag = account.activeSessions?.length ? ', in use' : '';
    const lines = [fitted(`${account.name} (${source}${inUseTag})`)];
    if (account.activeSessions?.length) lines.push(fitted(`  ${formatInUseLabel(account.activeSessions)}`));
    if (account.duplicateOf) lines.push(fitted(`  Reconnect via /accounts`), fitted(`  Already used by ${account.duplicateOf}`));
    if (!account.quota) return [...lines, ''];
    const groups = [{ label: account.quota.label ?? account.group, windows: account.quota.primary }, ...(account.quota.extra ?? [])];
    for (const { label, windows } of groups) {
      lines.push(fitted(`  ${label}`), ...window('Week', windows.weekly, windows.weeklyResetAt, windows.weeklyDisabled),
        ...window('5 hours', windows.fiveHour, windows.fiveHourResetAt, windows.fiveHourDisabled));
    }
    return [...lines, ''];
  });
}

function usage(used: number | undefined, resetAt: number | undefined, barSize: number, ascii: boolean, showReset: boolean, now: number): string {
  const base = (() => {
    if (used === undefined) return `[${(ascii ? '-' : '·').repeat(barSize)}]  n/a`;
    const rounded = Math.round(used * barSize / 100);
    const filled = used === 0 || used === 100 ? rounded : Math.max(1, Math.min(barSize - 1, rounded));
    const percent = used === 100 ? 100 : Math.min(99, Math.round(used));
    return `[${(ascii ? '#' : '█').repeat(filled)}${(ascii ? '-' : '░').repeat(barSize - filled)}] ${`${percent}%`.padStart(4)}`;
  })();
  if (!showReset) return base;
  const countdown = formatResetCountdown(resetAt, now);
  return countdown ? `${base} ${countdown}` : base;
}

export function renderUsageTable(rows: UsageRow[], terminalWidth: number = 80, ascii: boolean = false, now: number = Date.now()): string {
  const hasReset = rows.some((row) => row.fiveHourResetAt !== undefined || row.weeklyResetAt !== undefined);
  if (terminalWidth < 36) {
    return rows.flatMap((row) => {
      const flag = row.inUse?.length ? ' [in use]' : '';
      const title = row.number === undefined ? '  ' + row.group : `${row.number}. ${row.name ?? row.group}${flag}`;
      const percent = (value: number | undefined): string => value === undefined ? 'n/a' : `${Math.trunc(value)}%`;
      const tag = (ts: number | undefined): string => {
        const s = formatResetCountdown(ts, now);
        return s ? `(${s})` : '';
      };
      const totals = hasReset
        ? `   5h ${percent(row.fiveHour)}${tag(row.fiveHourResetAt)}  Wk ${percent(row.weekly)}${tag(row.weeklyResetAt)}`
        : `   5h ${percent(row.fiveHour)}  Week ${percent(row.weekly)}`;
      const extraLine = row.inUse?.length ? [cell(`   ${formatInUseLabel(row.inUse)}`, Math.max(1, terminalWidth)).trimEnd()] : [];
      return [cell(title, Math.max(1, terminalWidth)).trimEnd(), cell(totals, Math.max(1, terminalWidth)).trimEnd(), ...extraLine];
    }).join('\n');
  }
  const width = Math.max(36, terminalWidth);
  const barSize = width < 48 ? 3 : 6;
  const showReset = hasReset && width >= 64;
  const usageWidth = barSize + 7 + (showReset ? 7 : 0);
  const gap = ' '.repeat(width >= 64 ? 2 : 1);
  const numberWidth = Math.max(2, ...rows.map(({ number }) => String(number ?? '').length));
  const labelBudget = width - numberWidth - 2 * usageWidth - 4 * gap.length;
  const groupWidth = Math.max(5, Math.min(22, Math.floor(labelBudget * 0.59)));
  const nameWidth = Math.min(labelBudget - groupWidth, Math.max(7, ...rows.map(({ name }) => stringWidth(name ?? ''))));
  const line = (number: string, name: string, short: string, long: string, group: string): string =>
    [number.padStart(numberWidth), cell(name, nameWidth), cell(short, usageWidth), cell(long, usageWidth), cell(group, groupWidth)].join(gap).trimEnd();
  const header = line('#', 'Account', barSize < 6 ? '5h used' : '5-hour used', barSize < 6 ? 'Weekly' : 'Weekly used', 'Model group');
  return [header, ...rows.flatMap((row) => {
    const groupText = row.inUse?.length ? `${row.group} [in use]` : row.group;
    const primary = line(
      String(row.number ?? ''),
      row.name ?? '',
      usage(row.fiveHour, row.fiveHourResetAt, barSize, ascii, showReset, now),
      usage(row.weekly, row.weeklyResetAt, barSize, ascii, showReset, now),
      groupText,
    );
    if (!row.inUse?.length) return [primary];
    const indent = ' '.repeat(numberWidth + gap.length);
    return [primary, cell(`${indent}${formatInUseLabel(row.inUse)}`, width).trimEnd()];
  })].join('\n');
}
