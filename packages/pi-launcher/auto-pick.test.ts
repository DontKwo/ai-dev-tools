import assert from 'node:assert/strict';
import test from 'node:test';
import { formatAutoPickSummary, selectAutoAccount, type AutoPickCandidate } from './auto-pick.ts';

function candidate(
  id: string,
  driver: 'codex' | 'antigravity',
  opts: {
    name?: string;
    fiveHour?: number;
    weekly?: number;
    active?: string[];
    signIn?: boolean;
    duplicateOf?: string;
  } = {},
): AutoPickCandidate {
  return {
    account: { id, driver, name: opts.name ?? id, home: `/tmp/${id}`, binary: driver, args: [] },
    usage: {
      name: opts.name ?? id,
      group: driver === 'codex' ? 'Codex' : 'Gemini',
      state: 'live',
      signIn: opts.signIn,
      duplicateOf: opts.duplicateOf,
      activeSessions: opts.active,
      quota: opts.fiveHour !== undefined || opts.weekly !== undefined
        ? { primary: { fiveHour: opts.fiveHour, weekly: opts.weekly } }
        : undefined,
    },
  };
}

test('selectAutoAccount prefers idle non-exhausted accounts with lowest peak quota', () => {
  const list = [
    candidate('a1', 'antigravity', { name: 'Busy Low', fiveHour: 5, weekly: 10, active: ['task 1'] }),
    candidate('a2', 'antigravity', { name: 'Exhausted', fiveHour: 100, weekly: 40 }),
    candidate('a3', 'antigravity', { name: 'Idle High', fiveHour: 60, weekly: 75 }),
    candidate('a4', 'antigravity', { name: 'Idle Fresh', fiveHour: 15, weekly: 20 }),
    candidate('c1', 'codex', { name: 'Codex Fresh', fiveHour: 2, weekly: 5 }),
  ];

  const anyBest = selectAutoAccount(list);
  assert.equal(anyBest.account.id, 'c1');
  assert.equal(formatAutoPickSummary(anyBest), 'Auto-selected Codex Fresh (5h: 2%, Week: 5%, idle)');

  const agyBest = selectAutoAccount(list, 'antigravity');
  assert.equal(agyBest.account.id, 'a4');

  const codexBest = selectAutoAccount(list, 'codex');
  assert.equal(codexBest.account.id, 'c1');
});

test('selectAutoAccount skips duplicates and sign-in-required, falls back to busy if needed', () => {
  const list = [
    candidate('a1', 'antigravity', { signIn: true, fiveHour: 0, weekly: 0 }),
    candidate('a2', 'antigravity', { duplicateOf: 'a1', fiveHour: 0, weekly: 0 }),
    candidate('a3', 'antigravity', { name: 'Busy Only', fiveHour: 30, weekly: 50, active: ['work'] }),
  ];
  const picked = selectAutoAccount(list);
  assert.equal(picked.account.id, 'a3');
  assert.match(formatAutoPickSummary(picked), /1 active/);
});

test('selectAutoAccount throws clear errors when no usable or non-exhausted accounts exist', () => {
  assert.throws(() => selectAutoAccount([
    candidate('a1', 'codex', { fiveHour: 100, weekly: 50 }),
  ], 'codex'), /100% quota/);
  assert.throws(() => selectAutoAccount([
    candidate('a1', 'codex', { fiveHour: 10, weekly: 10 }),
  ], 'antigravity'), /No enabled antigravity accounts/);
});
