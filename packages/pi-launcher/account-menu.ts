import stringWidth from 'string-width';
import { formatInUseLabel } from './active-sessions.ts';
import { formatResetCountdown } from './format-duration.ts';
import type { Windows } from './quota-recovery.ts';
import { cell } from './usage-menu.ts';

export type Quota = { primary: Windows; label?: string; extra?: { label: string; windows: Windows }[] };
export type AccountUsage = {
  name: string;
  group: string;
  signIn?: boolean;
  duplicateOf?: string;
  quota?: Quota;
  action?: boolean;
  activeSessions?: string[];
  state: 'checking' | 'live' | 'unavailable';
};
type RefreshAccount = (index: number, signal: AbortSignal) => Promise<Quota | undefined>;
type PickerOptions = { onFirstPaint?: () => void; keepRawOnSelect?: boolean };

const bold = (value: string): string => `\x1b[1m${value}\x1b[22m`;

function formatMeterBar(used: number | undefined, color: boolean): string {
  if (used === undefined) return '      ' + ' n/a';
  const count = used === 0 || used === 100 ? Math.round(used / 20) : Math.max(1, Math.min(4, Math.round(used / 20)));
  const fill = '━'.repeat(count);
  const coloredFill = color && count > 0 ? `\x1b[${used >= 90 ? 31 : used >= 75 ? 33 : 36}m${fill}\x1b[39m` : fill;
  const percent = used === 100 ? 100 : Math.min(99, Math.round(used));
  return `${coloredFill}${'─'.repeat(5 - count)} ${`${percent}%`.padStart(4)}`;
}

function meter(used: number | undefined, resetAt: number | undefined, color: boolean, showReset: boolean, now: number): string {
  const gauge = formatMeterBar(used, color);
  if (!showReset) return gauge;
  const countdown = formatResetCountdown(resetAt, now);
  return `${gauge} ${countdown.padEnd(6)}`;
}

export function renderAccountMenu(
  accounts: AccountUsage[],
  active: number,
  columns: number,
  rows: number,
  color: boolean,
  now: number = Date.now(),
  title: string = 'Pi  Choose an account',
): string[] {
  const width = Math.max(1, columns - 1);
  if (width < 23 || rows < 7) {
    return [accounts[active].name, 'Enter / Esc'].slice(0, Math.max(1, rows)).map((title) => cell(title, width).trimEnd());
  }
  const hasReset = accounts.some(({ quota }) => [quota?.primary, ...(quota?.extra?.map((item) => item.windows) ?? [])]
    .some((win) => win?.fiveHourResetAt !== undefined || win?.weeklyResetAt !== undefined));
  const wide = width >= 68;
  const showReset = wide && hasReset;
  const metricWidth = showReset ? 17 : 10;
  const nameWidth = wide ? Math.min(25, Math.max(12, Math.floor(width * (showReset && width < 84 ? 0.21 : 0.28)))) : width - 4;
  const groupWidth = wide ? Math.max(8, width - nameWidth - 4 - 2 * metricWidth - 6) : width - 4;
  const short = (used: number | undefined): string => used === undefined ? 'n/a' : `${Math.min(used === 100 ? 100 : 99, Math.round(used))}%`;
  const heading = cell(title, width).trimEnd();
  const header = wide ? `    ${cell('Account', nameWidth)}  ${cell('5h used', metricWidth)}  ${cell('Week used', metricWidth)}  Model group` : '';
  const cards = accounts.map(({ name, group, signIn, duplicateOf, quota, activeSessions, state, action }, index) => {
    const marker = index === active ? '>' : ' ';
    if (action) return [`${marker}${String(index + 1).padStart(2)} ${cell(name, width - 4).trimEnd()}`];
    const prefix = `${marker}${String(index + 1).padStart(2)} `;
    const label = cell(name, nameWidth);
    const title = prefix + (color && index === active ? bold(label) : label);
    const baseStatus = duplicateOf ? 'Duplicate sign-in' : state === 'live' ? '' : quota ? 'cached' : state;
    const inUseFlag = activeSessions?.length ? (activeSessions.length > 1 ? `in use (${activeSessions.length})` : 'in use') : '';
    const status = [baseStatus, inUseFlag].filter(Boolean).join(', ');
    const highlightInUse = (text: string): string =>
      color && inUseFlag ? text.replace(inUseFlag, `\x1b[33m${inUseFlag}\x1b[39m`) : text;
    const labelFor = (name: string, status: string): string => {
      if (!status) return cell(name, groupWidth).trimEnd();
      const gap = ' / ';
      const available = groupWidth - status.length - gap.length;
      return highlightInUse(available >= 5 ? cell(name, available).trimEnd() + gap + status : cell(status, groupWidth).trimEnd());
    };
    const metric = (prefix: string, name: string, windows: Windows, status: string = ''): string => {
      const groupName = labelFor(name, status);
      if (wide) {
        return `${prefix}  ${meter(windows.fiveHour, windows.fiveHourResetAt, color, showReset, now)}  ${meter(windows.weekly, windows.weeklyResetAt, color, showReset, now)}  ${groupName}`;
      }
      const tag = (ts: number | undefined): string => {
        const s = formatResetCountdown(ts, now);
        return s ? `(${s})` : '';
      };
      const numbers = hasReset
        ? `5h ${short(windows.fiveHour)}${tag(windows.fiveHourResetAt)}  Week ${short(windows.weekly)}${tag(windows.weeklyResetAt)}`
        : `5h ${short(windows.fiveHour)}   Week ${short(windows.weekly)}`;
      if (stringWidth(groupName) + numbers.length + 3 <= groupWidth) return `    ${groupName}   ${numbers}`;
      return `    ${cell(numbers, groupWidth).trimEnd()}\n    ${groupName}`;
    };
    const primaryGroup = (quota?.label ?? group) + (signIn ? ' (sign in)' : '');
    const primary = metric(wide ? title : '', primaryGroup, quota?.primary ?? {}, status);
    const extra = quota?.extra?.flatMap(({ label, windows }) => metric(' '.repeat(nameWidth + 4), label, windows).split('\n')) ?? [];
    const inUseText = activeSessions?.length ? cell(formatInUseLabel(activeSessions), Math.max(1, width - 4)).trimEnd() : '';
    const inUseLine = inUseText
      ? [`    ${color ? inUseText.replace(/^(in use(?:\s*\(\d+\))?:)/i, '\x1b[33m$1\x1b[39m') : inUseText}`]
      : [];
    return [...(wide ? [] : [title.trimEnd()]), ...primary.split('\n'), ...extra, ...inUseLine];
  });
  const top = [color ? bold(heading) : heading, '', ...(wide ? [header] : [])];
  const controls = ['Arrows or number  Select   Enter  Open   R  Refresh   Esc  Exit', 'Arrows  Enter  R  Esc'];
  const footer = controls.find((line) => line.length <= width) ?? controls[1];
  const available = Math.max(1, rows - top.length - 2);
  let first = active;
  let used = cards[active].length;
  while (first > 0 && used + cards[first - 1].length <= available) used += cards[--first].length;
  const visible = cards.slice(first).flat().slice(0, available);
  const hint = accounts[active].duplicateOf || accounts[active].signIn ? 'Manage sign-in via /accounts in plain Pi' : '';
  return [...top, ...visible, cell(hint, width).trimEnd(), cell(footer, width).trimEnd()];
}

export async function choosePiAccount(accounts: AccountUsage[], refresh: RefreshAccount, options?: PickerOptions | (() => void)): Promise<string> {
  const { onFirstPaint, keepRawOnSelect = false } = typeof options === 'function' ? { onFirstPaint: options } : (options ?? {});
  const input = process.stdin;
  const output = process.stdout;
  const color = !process.env.NO_COLOR;
  const request = new AbortController();
  let inFlight = false;
  let painted = false;
  let active = 0;
  let digits = '';
  const paint = (): void => {
    const lines = renderAccountMenu(accounts, active, output.columns, output.rows, color);
    output.write('\x1b[H' + lines.map((line) => `${line}\x1b[K`).join('\r\n') + '\x1b[J');
    if (!painted) {
      painted = true;
      onFirstPaint?.();
    }
  };
  const update = async (): Promise<void> => {
    if (inFlight) return;
    inFlight = true;
    for (const account of accounts) account.state = 'checking';
    paint();
    await Promise.all(accounts.map(async (account, index) => {
      const quota = await refresh(index, request.signal).catch(() => undefined);
      if (request.signal.aborted) return;
      account.state = quota ? 'live' : 'unavailable';
      account.quota = quota ?? account.quota;
      paint();
    }));
    inFlight = false;
  };
  const wasRaw = input.isRaw;
  const screen = '\x1b[?1049h\x1b[?25l';
  const tick = setInterval(() => {
    if (!request.signal.aborted) paint();
  }, 30_000);
  tick.unref();
  let selected = '';
  try {
    input.setRawMode(true);
    output.write(screen);
    selected = await new Promise<string>((resolve) => {
      function end(answer: string): void {
        input.removeListener('data', onData);
        input.removeListener('end', ended);
        resolve(answer);
      }
      const ended = (): void => end('');
      function onData(chunk: Buffer | string): void {
        const text = typeof chunk === 'string' ? chunk : chunk.toString('utf8');
        let changed = false;
        for (let i = 0; i < text.length; i += 1) {
          const ch = text[i];
          if (ch === '\x03' || ch === '\x04') return end('');
          if (ch === '\r' || ch === '\n') return end(String(active + 1));
          if (ch === '\x1b') {
            if (text[i + 1] === '[' || text[i + 1] === 'O') {
              const code = text[i + 2];
              if (code === 'A' || code === 'B') {
                digits = '';
                active = (active + (code === 'A' ? -1 : 1) + accounts.length) % accounts.length;
                changed = true;
              }
              i += 2;
              continue;
            }
            return end('');
          }
          if (ch === 'r' || ch === 'R') {
            digits = '';
            void update();
            return;
          }
          if (/^\d$/.test(ch)) {
            const candidate = String(Number(digits + ch));
            digits = Number(candidate) <= accounts.length ? candidate : ch;
            if (+digits > 0 && +digits <= accounts.length) {
              active = Number(digits) - 1;
              changed = true;
            }
          }
        }
        if (changed) paint();
      }
      input.on('data', onData);
      input.once('end', ended);
      output.on('resize', paint);
      input.resume();
      void update();
    });
    return selected;
  } finally {
    clearInterval(tick);
    request.abort();
    output.removeListener('resize', paint);
    if (!selected || !keepRawOnSelect) {
      input.setRawMode(Boolean(wasRaw));
      input.pause();
    }
    output.write('\x1b[?1049l\x1b[?25h');
  }
}
