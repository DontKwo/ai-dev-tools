import assert from 'node:assert/strict';
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { stripVTControlCharacters } from 'node:util';
import stringWidth from 'string-width';
import { renderAccountMenu, type AccountUsage } from './account-menu.ts';
import { AccountsSubmenu, type AccountUiKit } from './account-settings.ts';
import { addStoredAccount } from './account-store.ts';
import {
  activeSessionsDir,
  cleanSessionTitle,
  deriveSessionTitle,
  formatInUseLabel,
  readActiveSessionsByAccount,
  registerActiveSession,
  unregisterActiveSession,
} from './active-sessions.ts';
import { renderRemainingUsage, renderUsageTable, type AccountUsageSnapshot } from './usage-menu.ts';

test('derives clean conversation titles from session name, branch prompts, or cwd fallback', (): void => {
  assert.equal(cleanSessionTitle('<USER_REQUEST>Fix auth retry</USER_REQUEST>', 'fallback'), 'Fix auth retry');
  assert.equal(cleanSessionTitle('/skill:deep-dive   Audit launcher', 'fallback'), 'Audit launcher');
  assert.equal(deriveSessionTitle({ sessionName: 'Named Thread', cwd: '/repo/app' }), 'Named Thread');
  assert.equal(deriveSessionTitle({
    branch: [
      { type: 'session', cwd: '/repo/app' },
      { type: 'message', message: { role: 'user', content: [{ type: 'text', text: '<environment_context>skip</environment_context>Build MovePlanner' }] } },
    ],
    cwd: '/repo/app',
  }), 'Build MovePlanner');
  assert.equal(deriveSessionTitle({ cwd: '/repo/VibeGuard' }), 'New session (VibeGuard)');
});

test('tracks active sessions per account, prunes dead PIDs, and formats singular/plural labels', (): void => {
  const shared = mkdtempSync(join(tmpdir(), 'pi-active-sessions-'));
  try {
    registerActiveSession(shared, {
      pid: 101, accountId: 'agy-1', accountName: 'Agy 1', sessionId: 's1',
      title: 'MovePlanner refactor', cwd: '/work/MovePlanner', updatedAt: 100,
    });
    registerActiveSession(shared, {
      pid: 102, accountId: 'agy-1', accountName: 'Agy 1', sessionId: 's2',
      title: 'VibeGuard audit', cwd: '/work/VibeGuard', updatedAt: 200,
    });
    registerActiveSession(shared, {
      pid: 999, accountId: 'codex', accountName: 'Codex 1', sessionId: 'dead',
      title: 'Crashed session', cwd: '/work/old', updatedAt: 50,
    });
    writeFileSync(join(activeSessionsDir(shared), 'corrupt.json'), '{bad');

    const alive = new Set([101, 102]);
    const map = readActiveSessionsByAccount(shared, (pid) => alive.has(pid));
    assert.deepEqual(map.get('agy-1')?.map((s) => s.title), ['VibeGuard audit', 'MovePlanner refactor']);
    assert.equal(map.has('codex'), false);
    assert.equal(formatInUseLabel(['Only one']), 'in use: Only one');
    assert.equal(formatInUseLabel(['VibeGuard audit', 'MovePlanner refactor']), 'in use (2): VibeGuard audit, MovePlanner refactor');

    unregisterActiveSession(shared, 101);
    const afterUnregister = readActiveSessionsByAccount(shared, (pid) => alive.has(pid));
    assert.deepEqual(afterUnregister.get('agy-1')?.map((s) => s.title), ['VibeGuard audit']);
  } finally {
    rmSync(shared, { recursive: true, force: true });
  }
});

test('displays in-use flag and conversation names across picker, usage table, /usage, and /accounts', (): void => {
  const activeSessions = ['MovePlanner', 'CarFinder'];
  const accounts: AccountUsage[] = [
    {
      name: 'Agy 1',
      group: 'Gemini Models',
      state: 'live',
      activeSessions,
      quota: { primary: { fiveHour: 25, weekly: 50 } },
    },
    {
      name: 'Codex 1',
      group: 'Codex',
      state: 'live',
      quota: { primary: { fiveHour: 10, weekly: 20 } },
    },
  ];
  for (const width of [28, 50, 90, 120]) {
    const lines = renderAccountMenu(accounts, 0, width, 16, true);
    assert.ok(lines.every((line) => stringWidth(line) < width), `overflow at width ${width}`);
    const plain = stripVTControlCharacters(lines.join('\n'));
    assert.match(plain, /in use \(2\)/i);
    if (width >= 50) assert.match(plain, /MovePlanner, CarFinder/);
  }

  const tableWide = renderUsageTable([
    { number: 1, name: 'Agy 1', group: 'Gemini', inUse: activeSessions, fiveHour: 25, weekly: 50 },
  ], 100, true);
  assert.match(tableWide, /\[in use\]/);
  assert.match(tableWide, /in use \(2\): MovePlanner, CarFinder/);

  const tableNarrow = renderUsageTable([
    { number: 1, name: 'Agy 1', group: 'Gemini', inUse: ['Solo task'], fiveHour: 25, weekly: 50 },
  ], 32, true);
  assert.match(tableNarrow, /\[in use\]/);
  assert.match(tableNarrow, /in use: Solo task/);

  const snapshots: AccountUsageSnapshot[] = [
    { id: 'agy-1', name: 'Agy 1', group: 'Gemini', state: 'live', activeSessions, quota: { primary: { fiveHour: 25, weekly: 50 } } },
  ];
  const remaining = renderRemainingUsage(snapshots, 80).join('\n');
  assert.match(remaining, /Agy 1 \(live, in use\)/);
  assert.match(remaining, /in use \(2\): MovePlanner, CarFinder/);

  // Verify /accounts submenu shows [in use] and conversation names
  const root = mkdtempSync(join(tmpdir(), 'pi-accounts-inuse-'));
  const shared = join(root, '.pi', 'agent');
  const env = { ...process.env, T3CODE_HOME: root };
  const originalT3 = process.env.T3CODE_HOME;
  process.env.T3CODE_HOME = root;
  try {
    mkdirSync(join(root, 'userdata'), { recursive: true });
    writeFileSync(join(root, 'userdata', 'settings.json'), JSON.stringify({ providerInstances: {} }));
    const agy = addStoredAccount(root, 'antigravity', 'Main Agy', env);
    registerActiveSession(shared, {
      pid: process.pid, accountId: agy.id, accountName: agy.name, sessionId: 's-1',
      title: 'MovePlanner work', cwd: '/work/MovePlanner', updatedAt: Date.now(),
    });
    let capturedItems: { label: string; description?: string }[] = [];
    const FakeSelect = class {
      constructor(items: { label: string; description?: string }[]) { capturedItems = items; }
      setSelectedIndex(): void {}
      invalidate(): void {}
      render(): string[] { return []; }
    };
    const kit: AccountUiKit = {
      SelectList: FakeSelect as unknown as AccountUiKit['SelectList'],
      Input: class { focused = false; getValue() { return ''; } setValue() {} invalidate() {} render() { return []; } } as unknown as AccountUiKit['Input'],
      Text: class { render() { return []; } invalidate() {} } as unknown as AccountUiKit['Text'],
      Spacer: class { render() { return []; } invalidate() {} } as unknown as AccountUiKit['Spacer'],
      matchesKey: (): boolean => false,
      truncateToWidth: (t): string => t,
      getSelectListTheme: () => ({ selectedPrefix: (s) => s, selectedText: (s) => s, description: (s) => s, scrollInfo: (s) => s, noMatch: (s) => s }),
      theme: { fg: (_r, t) => t },
    };
    new AccountsSubmenu(kit, {
      home: root,
      sharedDir: shared,
      onDone: () => {},
      onActiveRenamed: () => {},
      onSuspendTui: () => {},
      onResumeTui: () => {},
      onRequestRender: () => {},
    });
    const entry = capturedItems.find((item) => item.label.includes('Main Agy'));
    assert.ok(entry);
    assert.match(entry.label, /\[in use\]/);
    assert.match(entry.description ?? '', /in use: MovePlanner work/);
  } finally {
    if (originalT3 === undefined) delete process.env.T3CODE_HOME;
    else process.env.T3CODE_HOME = originalT3;
    rmSync(root, { recursive: true, force: true });
  }
});
