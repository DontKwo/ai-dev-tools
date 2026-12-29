import assert from 'node:assert/strict';
import test from 'node:test';
import {
  createExternalResumeList,
  filterExternalSessions,
  formatExternalPreviewLine,
  formatRelativeAge,
} from './external-resume-ui.ts';
import type { AccountUiKit, SelectListLike } from './account-settings.ts';
import type { ExternalSession } from './external-history.ts';

const NOW = 1_800_000_000_000;

const sessions: ExternalSession[] = [
  {
    source: 'Antigravity',
    id: '00000000-0000-4000-8000-000000000001',
    title: 'Fix footer alignment and quota bar',
    cwd: '/workspace/ai-dev-tools',
    profile: 'agy-1',
    updated: NOW - 3 * 3_600_000,
  },
  {
    source: 'Antigravity',
    id: '00000000-0000-4000-8000-000000000002',
    title: 'Refactor flashcard audio',
    cwd: '/workspace/math-flashcards',
    profile: 'agy-2',
    updated: NOW - 2 * 86_400_000,
  },
];

const accountNames = new Map<string, string>([
  ['agy-1', '12 Agy'],
  ['agy-2', 'Backup Agy'],
]);

test('filterExternalSessions matches across title, cwd, and linked account name', () => {
  assert.equal(filterExternalSessions(sessions, '', accountNames).length, 2);
  assert.deepEqual(
    filterExternalSessions(sessions, 'footer tools', accountNames).map((s) => s.id),
    ['00000000-0000-4000-8000-000000000001'],
  );
  assert.deepEqual(
    filterExternalSessions(sessions, 'backup', accountNames).map((s) => s.id),
    ['00000000-0000-4000-8000-000000000002'],
  );
  assert.equal(filterExternalSessions(sessions, 'nonexistent', accountNames).length, 0);
});

test('formatRelativeAge and formatExternalPreviewLine produce compact single-line summaries', () => {
  assert.equal(formatRelativeAge(NOW - 20_000, NOW), 'just now');
  assert.equal(formatRelativeAge(NOW - 15 * 60_000, NOW), '15m ago');
  const line = formatExternalPreviewLine(sessions[0], accountNames, NOW);
  assert.equal(line, '/workspace/ai-dev-tools  |  3h ago  |  12 Agy');
});

test('createExternalResumeList filters on typing, updates preview, and clears filter before closing', () => {
  let selected: ExternalSession | undefined;
  let cancelled = 0;
  class FakeSelectList implements SelectListLike {
    items: { value: string; label: string; description?: string }[];
    onSelect?: (item: { value: string; label: string }) => void;
    onCancel?: () => void;
    constructor(items: { value: string; label: string; description?: string }[]) {
      this.items = items;
    }
    invalidate(): void {}
    render(): string[] {
      return this.items.map((item) => `> ${item.label}`);
    }
    handleInput(data: string): void {
      if (data === '\r' && this.items[0]) this.onSelect?.(this.items[0]);
    }
  }
  const kit: AccountUiKit = {
    SelectList: FakeSelectList as unknown as AccountUiKit['SelectList'],
    Input: (() => { throw new Error('unused'); }) as unknown as AccountUiKit['Input'],
    Text: (() => { throw new Error('unused'); }) as unknown as AccountUiKit['Text'],
    Spacer: (() => { throw new Error('unused'); }) as unknown as AccountUiKit['Spacer'],
    matchesKey: (): boolean => false,
    truncateToWidth: (text: string, width: number): string => text.slice(0, width),
    getSelectListTheme: (): ReturnType<AccountUiKit['getSelectListTheme']> => ({}) as ReturnType<AccountUiKit['getSelectListTheme']>,
    theme: { fg: (_role: string, text: string): string => text },
  };

  const widget = createExternalResumeList(kit, {
    scope: 'Antigravity',
    sessions,
    accountNames,
    onSelect: (row) => { selected = row; },
    onCancel: () => { cancelled += 1; },
  });

  const initial = widget.render(100).join('\n');
  assert.match(initial, /Antigravity conversations \(2\)/);
  assert.match(initial, /Filter: type to search\.\.\./);
  assert.match(initial, /12 Agy/);

  widget.handleInput?.('flash');
  const filteredView = widget.render(100).join('\n');
  assert.match(filteredView, /\(1\/2\)/);
  assert.match(filteredView, /Filter: flash_/);
  assert.match(filteredView, /Refactor flashcard audio/);
  assert.match(filteredView, /Backup Agy/);

  // First Escape clears the active filter
  widget.handleInput?.('\x1b');
  assert.equal(cancelled, 0);
  assert.match(widget.render(100).join('\n'), /Antigravity conversations \(2\)/);

  // Enter selects top item; second Escape closes when filter is empty
  widget.handleInput?.('\r');
  assert.equal(selected?.id, '00000000-0000-4000-8000-000000000001');
  widget.handleInput?.('\x1b');
  assert.equal(cancelled, 1);
});
