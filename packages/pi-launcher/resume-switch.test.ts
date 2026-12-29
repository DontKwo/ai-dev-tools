import assert from 'node:assert/strict';
import { mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import test from 'node:test';
import {
  buildSameDriverWarningMenu,
  buildSwitchMenuModel,
  driverForProvider,
  inspectExternalOrigin,
  inspectPiSessionOrigin,
  shouldSuggestAccountSwitch,
} from './resume-switch.ts';
import type { ActiveSessionRecord } from './active-sessions.ts';
import type { AccountProfile } from './quota-client.ts';

const accounts: AccountProfile[] = [
  { id: 'codex-1', driver: 'codex', name: 'Codex Main', home: '/tmp/c1', binary: 'codex', args: [] },
  { id: 'agy-1', driver: 'antigravity', name: 'Agy One', home: '/tmp/a1', binary: 'agy', args: [] },
  { id: 'agy-2', driver: 'antigravity', name: '12 Agy', home: '/tmp/a2', binary: 'agy', args: [] },
];

test('driverForProvider and shouldSuggestAccountSwitch detect cross-agent mismatches only', () => {
  assert.equal(driverForProvider('openai-codex'), 'codex');
  assert.equal(driverForProvider('antigravity-acp-cli'), 'antigravity');
  assert.equal(driverForProvider('other'), undefined);

  const agyOrigin = inspectExternalOrigin({
    source: 'Antigravity',
    id: '00000000-0000-4000-8000-000000000001',
    title: 'Fix UI',
    profile: 'agy-2',
    updated: 1000,
  }, accounts);
  assert.equal(agyOrigin.accountName, '12 Agy');
  assert.equal(shouldSuggestAccountSwitch(agyOrigin, 'codex', accounts), true);
  assert.equal(shouldSuggestAccountSwitch(agyOrigin, 'antigravity', accounts), false);

  const claudeOrigin = inspectExternalOrigin({
    source: 'Claude',
    id: '00000000-0000-4000-8000-000000000002',
    title: 'Claude note',
    updated: 1000,
  }, accounts);
  assert.equal(shouldSuggestAccountSwitch(claudeOrigin, 'codex', accounts), false);
});

test('inspectPiSessionOrigin reads launcher-origin, import prefix, and model_change fallback', () => {
  const dir = mkdtempSync(join(tmpdir(), 'pi-origin-test-'));
  try {
    const withOrigin = join(dir, 'session-a.jsonl');
    writeFileSync(withOrigin, [
      JSON.stringify({ type: 'session', version: 3, id: 'a' }),
      JSON.stringify({
        type: 'custom',
        customType: 'launcher-origin',
        data: { accountId: 'agy-2', accountName: '12 Agy', driver: 'antigravity', source: 'Antigravity' },
      }),
      JSON.stringify({ type: 'model_change', provider: 'openai-codex', modelId: 'gpt-6.2-sol' }),
    ].join('\n'));
    const parsedA = inspectPiSessionOrigin(withOrigin, accounts);
    assert.equal(parsedA?.driver, 'antigravity');
    assert.equal(parsedA?.accountId, 'agy-2');
    assert.equal(parsedA?.accountName, '12 Agy');

    const modelOnly = join(dir, 'session-b.jsonl');
    writeFileSync(modelOnly, [
      JSON.stringify({ type: 'session', version: 3, id: 'b' }),
      JSON.stringify({ type: 'model_change', provider: 'openai-codex', modelId: 'gpt-6.2-sol' }),
    ].join('\n'));
    const parsedB = inspectPiSessionOrigin(modelOnly, accounts);
    assert.equal(parsedB?.driver, 'codex');
    assert.equal(parsedB?.sourceLabel, 'Codex');

    const imported = join(dir, 'import-antigravity-1234.jsonl');
    writeFileSync(imported, [
      JSON.stringify({ type: 'session', version: 3, id: 'c' }),
      JSON.stringify({
        type: 'custom_message',
        customType: 'launcher-external-summary',
        content: 'summary',
        details: { source: 'Antigravity', driver: 'antigravity', accountId: 'agy-1', accountName: 'Agy One' },
      }),
    ].join('\n'));
    const parsedC = inspectPiSessionOrigin(imported, accounts);
    assert.equal(parsedC?.driver, 'antigravity');
    assert.equal(parsedC?.sourceLabel, 'Antigravity');
    assert.equal(parsedC?.accountId, 'agy-1');
    assert.equal(parsedC?.accountName, 'Agy One');
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});

test('buildSwitchMenuModel places originating account first, tags it, and appends stay option', () => {
  const origin = inspectExternalOrigin({
    source: 'Antigravity',
    id: '00000000-0000-4000-8000-000000000003',
    title: 'Port widget',
    profile: 'agy-2',
    updated: 1000,
  }, accounts);
  const menu = buildSwitchMenuModel(origin, 'Codex Main', 'codex', accounts, (account) => ({
    name: account.name,
    group: 'Gemini',
    state: 'cached',
    activeSessions: account.id === 'agy-1' ? ['Other task'] : undefined,
    quota: { primary: { fiveHour: account.id === 'agy-2' ? 12 : 65, weekly: 30 } },
  }));
  assert.equal(menu.originSummary, 'Started by: 12 Agy');
  assert.equal(menu.options.length, 3);
  assert.equal(menu.options[0].id, 'agy-2');
  assert.equal(menu.options[0].name, '12 Agy (started)');
  assert.equal(menu.options[0].isOrigin, true);
  assert.equal(menu.options[1].id, 'agy-1');
  assert.deepEqual(menu.options[1].activeSessions, ['Other task']);
  assert.equal(menu.options[2].id, ':stay');
  assert.equal(menu.options[2].action, true);
});

test('buildSameDriverWarningMenu warns on concurrent open session or >=90% quota with healthier sibling', () => {
  const sessionPath = '/sessions/demo.jsonl';
  const activeMap = new Map<string, ActiveSessionRecord[]>([
    ['agy-1', [{
      pid: 99999,
      accountId: 'agy-1',
      accountName: 'Agy One',
      sessionFile: sessionPath,
      title: 'Demo task',
      cwd: '/repo',
      updatedAt: 1000,
    }]],
  ]);

  // Concurrent open session triggers warning even with low quota
  const concurrent = buildSameDriverWarningMenu({
    currentAccountId: 'agy-1',
    currentAccountName: 'Agy One',
    currentDriver: 'antigravity',
    sessionPath,
    accounts,
    activeSessionsByAccount: activeMap,
    cachedQuotaFor: () => ({ primary: { fiveHour: 10, weekly: 20 } }),
    usageFor: (a) => ({ name: a.name, group: 'Gemini', state: 'cached' }),
    currentPid: 12345,
  });
  assert.ok(concurrent);
  assert.match(concurrent.title, /already open/);
  assert.equal(concurrent.options[0].id, 'agy-2');
  assert.equal(concurrent.options[1].id, ':stay');

  // High quota (>=90%) triggers warning when sibling has headroom
  const lowQuota = buildSameDriverWarningMenu({
    currentAccountId: 'agy-1',
    currentAccountName: 'Agy One',
    currentDriver: 'antigravity',
    sessionPath: '/sessions/other.jsonl',
    accounts,
    activeSessionsByAccount: new Map(),
    cachedQuotaFor: (a) => ({ primary: { fiveHour: a.id === 'agy-1' ? 95 : 20, weekly: 30 } }),
    usageFor: (a) => ({ name: a.name, group: 'Gemini', state: 'cached' }),
    currentPid: 12345,
  });
  assert.ok(lowQuota);
  assert.match(lowQuota.title, /95% quota/);
  assert.equal(lowQuota.options[0].id, 'agy-2');

  // Healthy account with no concurrent session returns undefined
  const clean = buildSameDriverWarningMenu({
    currentAccountId: 'agy-1',
    currentAccountName: 'Agy One',
    currentDriver: 'antigravity',
    sessionPath: '/sessions/other.jsonl',
    accounts,
    activeSessionsByAccount: new Map(),
    cachedQuotaFor: () => ({ primary: { fiveHour: 20, weekly: 30 } }),
    usageFor: (a) => ({ name: a.name, group: 'Gemini', state: 'cached' }),
    currentPid: 12345,
  });
  assert.equal(clean, undefined);
});
