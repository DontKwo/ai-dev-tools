import { basename } from 'node:path';
import type { SelectItem } from '@earendil-works/pi-tui';
import type { AccountUiKit, SelectListLike, TuiTextLike } from './account-settings.ts';
import type { ExternalSession } from './external-history.ts';

type InteractiveSelectList = SelectListLike & {
  onSelectionChange?: (item: SelectItem) => void;
  getSelectedItem?: () => SelectItem | null;
};

/** Format a relative timestamp age concisely (e.g. `just now`, `15m ago`, `3h ago`, `2d ago`). */
export function formatRelativeAge(timestamp: number, now: number = Date.now()): string {
  if (!Number.isFinite(timestamp) || timestamp <= 0) return 'unknown date';
  const diffMs = Math.max(0, now - timestamp);
  const mins = Math.floor(diffMs / 60_000);
  if (mins < 1) return 'just now';
  if (mins < 60) return `${mins}m ago`;
  const hours = Math.floor(mins / 60);
  if (hours < 24) return `${hours}h ago`;
  const days = Math.floor(hours / 24);
  if (days < 14) return `${days}d ago`;
  return new Date(timestamp).toLocaleDateString();
}

/** Filter external conversations by whitespace-separated tokens across title, cwd, account name, and source. */
export function filterExternalSessions(
  sessions: readonly ExternalSession[],
  query: string,
  accountNames: ReadonlyMap<string, string> = new Map(),
): ExternalSession[] {
  const tokens = query.trim().toLowerCase().split(/\s+/).filter(Boolean);
  if (!tokens.length) return [...sessions];
  return sessions.filter((row) => {
    const accountName = row.profile ? accountNames.get(row.profile) ?? row.profile : '';
    const haystack = `${row.title} ${row.cwd ?? ''} ${accountName} ${row.source}`.toLowerCase();
    return tokens.every((token) => haystack.includes(token));
  });
}

/** Format a compact single-line preview for the highlighted external conversation. */
export function formatExternalPreviewLine(
  row: ExternalSession,
  accountNames: ReadonlyMap<string, string> = new Map(),
  now: number = Date.now(),
): string {
  const parts: string[] = [];
  if (row.cwd) parts.push(row.cwd);
  parts.push(formatRelativeAge(row.updated, now));
  const account = row.profile ? accountNames.get(row.profile) ?? row.profile : undefined;
  if (account) parts.push(account);
  return parts.join('  |  ');
}

function printableChar(data: string): string | undefined {
  if (!data || data.startsWith('\x1b')) return undefined;
  if (data.length === 1) {
    const code = data.charCodeAt(0);
    return code >= 32 && code !== 127 ? data : undefined;
  }
  return [...data].every((ch) => {
    const code = ch.charCodeAt(0);
    return code >= 32 && code !== 127;
  }) ? data : undefined;
}

/** Build an uncluttered searchable external conversation picker with a single-line preview. */
export function createExternalResumeList(
  kit: AccountUiKit,
  options: {
    scope: string;
    sessions: readonly ExternalSession[];
    accountNames: ReadonlyMap<string, string>;
    onSelect: (row: ExternalSession) => void;
    onCancel: () => void;
  },
): TuiTextLike {
  let query = '';
  let filtered = [...options.sessions];
  let selectedSession: ExternalSession | undefined = filtered[0];
  let list: InteractiveSelectList | undefined;

  const rebuildList = (): void => {
    filtered = filterExternalSessions(options.sessions, query, options.accountNames);
    selectedSession = filtered[0];
    if (!filtered.length) {
      list = undefined;
      return;
    }
    const items: SelectItem[] = filtered.map((row, index) => ({
      value: String(index),
      label: row.title,
      description: row.cwd ? basename(row.cwd) : formatRelativeAge(row.updated),
    }));
    const nextList = new kit.SelectList(items, 10, kit.getSelectListTheme(), {
      minPrimaryColumnWidth: 18,
      maxPrimaryColumnWidth: 65,
    }) as InteractiveSelectList;
    nextList.onSelect = (item): void => {
      const row = filtered[Number(item.value)];
      if (row) options.onSelect(row);
    };
    nextList.onCancel = (): void => {
      if (query) {
        query = '';
        rebuildList();
      } else {
        options.onCancel();
      }
    };
    nextList.onSelectionChange = (item): void => {
      selectedSession = filtered[Number(item.value)];
    };
    list = nextList;
  };

  rebuildList();

  return {
    invalidate(): void {
      list?.invalidate();
    },
    render(width: number): string[] {
      const count = query ? ` (${filtered.length}/${options.sessions.length})` : ` (${options.sessions.length})`;
      const titleLine = kit.truncateToWidth(kit.theme.fg('accent', `${options.scope} conversations${count}`), width);
      const filterLine = query
        ? kit.truncateToWidth(`${kit.theme.fg('muted', 'Filter: ')}${query}_`, width)
        : kit.truncateToWidth(kit.theme.fg('muted', 'Filter: type to search...'), width);
      const body = list
        ? list.render(width)
        : [kit.truncateToWidth(kit.theme.fg('muted', `No conversations match "${query}".`), width)];
      const activeRow = list?.getSelectedItem?.()
        ? filtered[Number(list.getSelectedItem()!.value)] ?? selectedSession
        : selectedSession;
      const preview = activeRow
        ? kit.truncateToWidth(kit.theme.fg('muted', formatExternalPreviewLine(activeRow, options.accountNames)), width)
        : '';
      const hint = kit.truncateToWidth(
        kit.theme.fg('muted', query ? 'Enter open  |  Backspace edit  |  Esc clear' : 'Enter open  |  Type to filter  |  Esc close'),
        width,
      );
      return [titleLine, filterLine, '', ...body, ...(preview ? ['', preview] : ['']), hint];
    },
    handleInput(data: string): void {
      if (data === '\x7f' || data === '\b') {
        if (!query) return;
        query = query.slice(0, -1);
        rebuildList();
        return;
      }
      if (data === '\x1b') {
        if (query) {
          query = '';
          rebuildList();
        } else {
          options.onCancel();
        }
        return;
      }
      const typed = printableChar(data);
      if (typed) {
        query += typed;
        rebuildList();
        return;
      }
      list?.handleInput?.(data);
    },
  };
}
