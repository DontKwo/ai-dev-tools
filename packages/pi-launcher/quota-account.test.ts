import assert from 'node:assert/strict';
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import stringWidth from 'string-width';
import { renderAccountMenu, type AccountUsage } from './account-menu.ts';
import { AccountsSubmenu, type AccountUiKit, type SelectListLike } from './account-settings.ts';
import { addStoredAccount, completeAccountSignIn, googleProfileDirectory, installPiCodexSignIn, prepareAccountDraft, readStoredAccounts, removeStoredAccount, renameStoredAccount } from './account-store.ts';
import { formatResetCountdown } from './format-duration.ts';
import {
  accountCacheKey,
  fetchCodexQuotaDirect,
  fetchGoogleQuotaDirect,
  readCodexIdentity,
  sharedSignIns,
  parseCodexUsageResponse,
  parseGoogleGroupWindows,
  synthesizeGeminiWindows,
  type AccountProfile,
} from './quota-client.ts';
import { renderRemainingUsage, renderUsageTable, type AccountUsageSnapshot } from './usage-menu.ts';

function fakeJwt(payload: Record<string, unknown>): string {
  const header = Buffer.from(JSON.stringify({ alg: 'RS256', typ: 'JWT' })).toString('base64url');
  const body = Buffer.from(JSON.stringify(payload)).toString('base64url');
  return `${header}.${body}.sig`;
}

test('Codex identity follows the user and workspace across token refreshes and reconnects', (): void => {
  const root = mkdtempSync(join(tmpdir(), 'pi-codex-identity-'));
  try {
    const account = (id: string): AccountProfile => ({ id, name: id, driver: 'codex', home: join(root, id), args: [], binary: 'codex' });
    const env = { T3CODE_HOME: join(root, 'settings') };
    const first = addStoredAccount(root, 'codex', 'First', env);
    const second = addStoredAccount(root, 'codex', 'Second', env);
    const [staged, pi] = ['Staged', 'Pi'].map(account);
    function login(profile: AccountProfile, user: string, workspace: string, nonce: number, native: boolean = true): void {
      mkdirSync(profile.home, { recursive: true });
      const token = fakeJwt({ nonce, 'https://api.openai.com/auth': { chatgpt_user_id: user, chatgpt_account_id: workspace } });
      writeFileSync(join(profile.home, 'auth.json'), JSON.stringify(native
        ? { tokens: { account_id: workspace, access_token: token } }
        : { 'openai-codex': { access: token } }));
    }
    login(first, 'person', 'personal', 1);
    login(second, 'person', 'personal', 2);
    login(pi, 'person', 'work', 3, false);
    assert.equal(readCodexIdentity(first.home), readCodexIdentity(second.home));
    assert.notEqual(readCodexIdentity(first.home), readCodexIdentity(pi.home, 'pi'));
    assert.deepEqual([...sharedSignIns([first, second])], [[first.id, 'Second'], [second.id, 'First']]);
    const key = accountCacheKey(second);
    login(second, 'person', 'personal', 6);
    assert.equal(accountCacheKey(second), key);
    login(staged, 'person', 'personal', 4);
    assert.throws(() => completeAccountSignIn(root, second, staged.home, undefined, env), /already used by First/);
    login(staged, 'person', 'work', 9);
    assert.throws(() => completeAccountSignIn(root, second, staged.home, undefined, env), /already used by First/);
    assert.equal(accountCacheKey(second), key);
    login(staged, 'another person', 'personal', 5);
    completeAccountSignIn(root, second, staged.home, undefined, env);
    assert.notEqual(accountCacheKey(second), key);
    assert.deepEqual([...sharedSignIns([first, second])], []);
    const original = readFileSync(join(pi.home, 'auth.json'), 'utf8');
    const expected = readCodexIdentity(second.home)!;
    login(staged, 'person', 'personal', 7, false);
    assert.equal(installPiCodexSignIn(pi.home, staged.home, expected), false);
    assert.equal(readFileSync(join(pi.home, 'auth.json'), 'utf8'), original);
    login(staged, 'another person', 'personal', 8, false);
    assert.equal(installPiCodexSignIn(pi.home, staged.home, expected), true);
    assert.equal(readCodexIdentity(pi.home, 'pi'), expected);
  } finally {
    rmSync(root, { recursive: true, force: true });
  }
});

test('adding a linked account rejects duplicate and unidentified credentials before saving', (): void => {
  const home = mkdtempSync(join(tmpdir(), 'pi-account-add-'));
  try {
    const env = { T3CODE_HOME: join(home, 'settings') };
    for (const driver of ['codex', 'antigravity'] as const) {
      const stages = ['first', 'duplicate', 'unidentified', 'independent'].map((name) => join(home, driver, name));
      for (const [i, stage] of stages.entries()) {
        mkdirSync(stage, { recursive: true });
        const email = ['first@example.test', 'FIRST@EXAMPLE.TEST', '', 'second@example.test'][i];
        const claims = email ? { chatgpt_user_id: email.toLowerCase(), chatgpt_account_id: 'workspace' } : {};
        writeFileSync(join(stage, driver === 'codex' ? 'auth.json' : 'antigravity-oauth-token'), JSON.stringify(driver === 'codex'
          ? { tokens: { access_token: fakeJwt({ 'https://api.openai.com/auth': claims }) } }
          : { id_token_email: email, token: { access_token: 'fixture-token' } }));
      }
      const draft = prepareAccountDraft(home, driver, 'First', env);
      const stale = prepareAccountDraft(home, driver, 'Stale draft', env);
      completeAccountSignIn(home, draft.profile, stages[0], draft.instance, env);
      assert.throws(() => completeAccountSignIn(home, stale.profile, stages[3], stale.instance, env), /already exists/);
      for (const [i, error] of [/already used by First/, /sign-in could not be verified/].entries()) {
        const candidate = prepareAccountDraft(home, driver, 'Rejected alias', env);
        assert.throws(() => completeAccountSignIn(home, candidate.profile, stages[i + 1], candidate.instance, env), error);
      }
      const second = prepareAccountDraft(home, driver, 'Second', env);
      completeAccountSignIn(home, second.profile, stages[3], second.instance, env);
      assert.deepEqual(readStoredAccounts(home, env).filter((account) => account.driver === driver).map(({ name }) => name), ['First', 'Second']);
      const firstCredential = driver === 'codex' ? join(draft.profile.home, 'auth.json') : join(draft.profile.home, 'antigravity-acp', 'antigravity-oauth-token');
      assert.throws(() => completeAccountSignIn(home, draft.profile, stages[3], undefined, env), /already used by Second/);
      assert.deepEqual(readFileSync(firstCredential), readFileSync(join(stages[0], driver === 'codex' ? 'auth.json' : 'antigravity-oauth-token')));
    }
  } finally {
    rmSync(home, { recursive: true, force: true });
  }
});

test('formatResetCountdown renders compact 5h and weekly remaining durations', () => {
  const now = Date.parse('2026-12-26T00:00:00Z');
  assert.equal(formatResetCountdown(undefined, now), '');
  assert.equal(formatResetCountdown(now - 5_000, now), 'now');
  assert.equal(formatResetCountdown(now + 20_000, now), '<1m');
  assert.equal(formatResetCountdown(now + 42 * 60_000, now), '42m');
  assert.equal(formatResetCountdown(now + 2 * 3600_000, now), '2h');
  assert.equal(formatResetCountdown(now + (2 * 3600 + 33 * 60) * 1000, now), '2h33m');
  assert.equal(formatResetCountdown(now + 2 * 86400_000, now), '2d');
  assert.equal(formatResetCountdown(now + (2 * 86400 + 13 * 3600) * 1000, now), '2d13h');
});

test('usage table and account menu display 5h and weekly reset countdowns within terminal width', () => {
  const now = Date.parse('2026-12-26T00:00:00Z');
  const fiveHourResetAt = now + (2 * 3600 + 14 * 60) * 1000;
  const weeklyResetAt = now + (3 * 86400 + 5 * 3600) * 1000;

  const table = renderUsageTable([
    { number: 1, name: 'Work Codex', group: 'Codex (ready)', fiveHour: 40, weekly: 15, fiveHourResetAt, weeklyResetAt },
  ], 90, true, now);
  assert.match(table, /40%\s+2h14m.*15%\s+3d5h/);
  for (const line of table.split('\n')) assert.ok(stringWidth(line) <= 90);

  const narrowTable = renderUsageTable([
    { number: 1, name: 'Work Codex', group: 'Codex (ready)', fiveHour: 40, weekly: 15, fiveHourResetAt, weeklyResetAt },
  ], 34, true, now);
  assert.match(narrowTable, /40%\(2h14m\).*15%\(3d5h\)/);
  for (const line of narrowTable.split('\n')) assert.ok(stringWidth(line) <= 34);

  const accounts: AccountUsage[] = [
    {
      name: 'Work Codex',
      group: 'Codex (ready)',
      state: 'live',
      quota: { primary: { fiveHour: 40, weekly: 15, fiveHourResetAt, weeklyResetAt }, label: 'Codex (ready)' },
    },
  ];
  for (const width of [36, 68, 80, 120]) {
    const lines = renderAccountMenu(accounts, 0, width, 12, false, now);
    const joined = lines.join('\n');
    assert.match(joined, /2h14m/);
    assert.match(joined, /3d5h/);
    assert.ok(lines.every((line) => stringWidth(line) < width));
  }
});

test('interactive usage distinguishes disabled, unavailable, exhausted, and remaining limits', (): void => {
  const now = Date.parse('2026-12-26T00:00:00Z');
  const rows: AccountUsageSnapshot[] = [
    { id: 'agy', name: 'Antigravity', group: 'Gemini', state: 'live', quota: {
      primary: { weekly: 100, weeklyResetAt: now + 3_600_000, fiveHourDisabled: true, fiveHourResetAt: now + 99_000 }, label: 'Gemini Models',
      extra: [{ label: 'Claude and GPT models', windows: { weekly: 99.9, weeklyResetAt: now - 10_000, fiveHour: 38, fiveHourResetAt: NaN } }],
    } },
    { id: 'codex', name: 'Codex', group: 'Codex', state: 'unavailable', signIn: true },
  ];
  for (const width of [24, 40, 72, 110]) {
    const lines = renderRemainingUsage(rows, width, now);
    const text = lines.join('\n');
    assert.ok(lines.every((line) => stringWidth(line) <= width));
    assert.match(text, /Antigravity \(live\)/);
    assert.match(text, /Week\s+0% left/);
    assert.match(text, /5 hours\s+disabled/);
    assert.match(text, /<1% left/);
    assert.match(text, /62% left/);
    if (width >= 40) assert.match(text, /sign-in required/);
    assert.match(text, /Week\s+0% left\s+Reset in 1h/);
    assert.match(text, /<1% left\s+Reset due/);
    assert.doesNotMatch(text, /UTC|2026-12-26|disabled.*Reset|62% left.*Reset/);
  }
});

test('quota parsers avoid bogus n/a when buckets hit 0 remaining or weekly caps 5h', () => {
  const codex = parseCodexUsageResponse({
    rate_limit: {
      allowed: false,
      limit_reached: true,
      primary_window: null,
      secondary_window: { used_percent: 61, reset_at: 1_800_000_000 },
    },
  });
  assert.deepEqual(codex, {
    primary: { fiveHour: 100, weekly: 61, fiveHourResetAt: undefined, weeklyResetAt: 1_800_000_000_000 },
    label: 'Codex (limit)',
  });

  const zeroOmitted = parseGoogleGroupWindows({
    buckets: [
      { window: '5h', resetTime: '2026-12-26T08:00:00Z', description: 'You have hit your 5-hour limit.' },
      { window: 'weekly', remainingFraction: 0.39, resetTime: '2027-01-01T00:00:00Z' },
    ],
  });
  assert.equal(zeroOmitted.fiveHour, 100);
  assert.equal(zeroOmitted.weekly, 61);
  const disabled = parseGoogleGroupWindows({ buckets: [{ window: '5h', disabled: true, remainingFraction: 0 }] });
  assert.equal(disabled.fiveHour, undefined);
  assert.equal(disabled.fiveHourDisabled, true);

  const now = Date.parse('2026-12-26T00:00:00Z');
  const synthesized = synthesizeGeminiWindows([
    { modelId: 'gemini-3-flash', resetTime: '2026-12-28T19:00:00Z' },
  ], now);
  assert.deepEqual(synthesized, {
    fiveHour: 100,
    fiveHourDisabled: true,
    weekly: 100,
    weeklyResetAt: Date.parse('2026-12-28T19:00:00Z'),
  });
});

test('fetchCodexQuotaDirect refreshes expiring tokens and persists auth.json', async () => {
  const root = mkdtempSync(join(tmpdir(), 'pi-codex-direct-'));
  const origFetch = globalThis.fetch;
  try {
    const expiredJwt = fakeJwt({ exp: Math.floor(Date.now() / 1000) - 300, client_id: 'app_test_client' });
    const freshJwt = fakeJwt({ exp: Math.floor(Date.now() / 1000) + 3600, client_id: 'app_test_client' });
    writeFileSync(join(root, 'auth.json'), JSON.stringify({
      auth_mode: 'chatgpt',
      tokens: { access_token: expiredJwt, refresh_token: 'rt_old', account_id: 'acct_123' },
    }));

    const calls: string[] = [];
    globalThis.fetch = (async (url: string | URL, init?: RequestInit) => {
      const target = String(url);
      calls.push(target);
      if (target.includes('/oauth/token')) {
        return new Response(JSON.stringify({ access_token: freshJwt, refresh_token: 'rt_new' }), { status: 200 });
      }
      assert.equal((init?.headers as Record<string, string>)['chatgpt-account-id'], 'acct_123');
      assert.equal((init?.headers as Record<string, string>).authorization, `Bearer ${freshJwt}`);
      return new Response(JSON.stringify({
        rate_limit: {
          allowed: true,
          primary_window: { used_percent: 12, reset_at: 1_800_003_600 },
          secondary_window: { used_percent: 44, reset_at: 1_800_500_000 },
        },
      }), { status: 200 });
    }) as typeof fetch;

    const profile: AccountProfile = { id: 'codex', driver: 'codex', name: 'Test', home: root, binary: 'codex', args: [] };
    const quota = await fetchCodexQuotaDirect(profile);
    assert.deepEqual(calls, ['https://auth.openai.com/oauth/token', 'https://chatgpt.com/backend-api/wham/usage']);
    assert.deepEqual(quota?.primary, {
      fiveHour: 12,
      weekly: 44,
      fiveHourResetAt: 1_800_003_600_000,
      weeklyResetAt: 1_800_500_000_000,
    });
    const persisted = JSON.parse(readFileSync(join(root, 'auth.json'), 'utf8'));
    assert.equal(persisted.tokens.access_token, freshJwt);
    assert.equal(persisted.tokens.refresh_token, 'rt_new');
  } finally {
    globalThis.fetch = origFetch;
    rmSync(root, { recursive: true, force: true });
  }
});

test('fetchGoogleQuotaDirect refreshes expired tokens and reconstructs missing Gemini summary', async () => {
  const root = mkdtempSync(join(tmpdir(), 'pi-agy-direct-'));
  const agentHome = join(root, 'agent');
  const acpDir = join(root, 'profile', 'antigravity-acp');
  mkdirSync(agentHome, { recursive: true });
  mkdirSync(acpDir, { recursive: true });
  const origFetch = globalThis.fetch;
  try {
    const fakeBin = join(root, 'agy.exe');
    writeFileSync(fakeBin, 'stub');
    writeFileSync(join(agentHome, 'launcher-oauth-client.json'), JSON.stringify({
      binaryPath: fakeBin,
      mtimeMs: (await import('node:fs')).statSync(fakeBin).mtimeMs,
      size: 4,
      clientId: 'cid-123',
      clientSecret: 'csec-456',
    }));
    writeFileSync(join(acpDir, 'antigravity-oauth-token'), JSON.stringify({
      token: {
        access_token: 'old_tok',
        refresh_token: 'google_rt',
        expiry: new Date(Date.now() - 60_000).toISOString(),
      },
      id_token_email: 'user@example.com',
    }));

    globalThis.fetch = (async (url: string | URL) => {
      const target = String(url);
      if (target.includes('oauth2.googleapis.com/token')) {
        return new Response(JSON.stringify({ access_token: 'new_google_tok', expires_in: 3600 }), { status: 200 });
      }
      if (target.endsWith(':retrieveUserQuotaSummary')) {
        return new Response(JSON.stringify({
          groups: [{
            displayName: 'Claude and GPT models',
            buckets: [
              { window: '5h', resetTime: '2026-12-26T08:00:00Z' },
              { window: 'weekly', remainingFraction: 0.4, resetTime: '2027-01-01T00:00:00Z' },
            ],
          }],
        }), { status: 200 });
      }
      return new Response(JSON.stringify({
        buckets: [{ modelId: 'gemini-3-flash', resetTime: '2099-01-02T00:00:00Z' }],
      }), { status: 200 });
    }) as typeof fetch;

    const profile: AccountProfile = { id: 'antigravity', driver: 'antigravity', name: '12 Agy', home: join(root, 'profile'), binary: fakeBin, args: [] };
    const quota = await fetchGoogleQuotaDirect(profile, agentHome);
    assert.equal(quota?.label, 'Gemini Models');
    assert.equal(quota?.primary.weekly, 100);
    assert.equal(quota?.primary.fiveHour, 100);
    assert.equal(quota?.extra?.[0].label, 'Claude and GPT models');
    assert.equal(quota?.extra?.[0].windows.fiveHour, 100);
    assert.equal(quota?.extra?.[0].windows.weekly, 60);
    const saved = JSON.parse(readFileSync(join(acpDir, 'antigravity-oauth-token'), 'utf8'));
    assert.equal(saved.token.access_token, 'new_google_tok');
  } finally {
    globalThis.fetch = origFetch;
    rmSync(root, { recursive: true, force: true });
  }
});

test('account store and AccountsSubmenu support add, rename, and remove in settings', () => {
  const root = mkdtempSync(join(tmpdir(), 'pi-account-store-'));
  const env = { ...process.env, T3CODE_HOME: root };
  try {
    mkdirSync(join(root, 'userdata'), { recursive: true });
    writeFileSync(join(root, 'userdata', 'settings.json'), JSON.stringify({
      providerInstances: {
        pi: { driver: 'pi', enabled: true, displayName: 'Pi \u2022 Old', config: { binaryPath: 'pi.cmd' } },
      },
    }));

    const codex = addStoredAccount(root, 'codex', 'First Codex', env);
    const agy = addStoredAccount(root, 'antigravity', 'Main Agy', env);
    assert.equal(codex.id, 'codex');
    assert.equal(agy.home, googleProfileDirectory(root, 'antigravity', env));
    assert.deepEqual(readStoredAccounts(root, env).map((a) => [a.id, a.name]), [
      ['codex', 'First Codex'],
      ['antigravity', 'Main Agy'],
    ]);

    const renamed = renameStoredAccount(root, 'codex', 'Renamed Codex', env);
    assert.equal(renamed.name, 'Renamed Codex');
    const settingsAfterRename = JSON.parse(readFileSync(join(root, 'userdata', 'settings.json'), 'utf8'));
    assert.equal(settingsAfterRename.providerInstances.pi.displayName, 'Pi \u2022 Renamed Codex');
    assert.throws(() => renameStoredAccount(root, 'codex', '   ', env));

    // Drive AccountsSubmenu UI flow cleanly with a minimal kit stub
    const originalT3 = process.env.T3CODE_HOME;
    process.env.T3CODE_HOME = root;
    try {
      let currentSelect: SelectListLike | undefined;
      let currentInput: { value: string; focused: boolean; onSubmit?: (v: string) => void; setValue(v: string): void; getValue(): string; render(): string[]; invalidate(): void } | undefined;
      const FakeSelect = class {
        items: { value: string; label: string }[];
        onSelect?: (item: { value: string; label: string }) => void;
        onCancel?: () => void;
        constructor(items: { value: string; label: string }[]) { this.items = items; currentSelect = this as unknown as SelectListLike; }
        setSelectedIndex(): void {}
        invalidate(): void {}
        render(): string[] { return this.items.map((i) => i.label); }
      };
      const FakeInput = class {
        value = '';
        focused = false;
        onSubmit?: (v: string) => void;
        onEscape?: () => void;
        constructor() { currentInput = this; }
        setValue(v: string): void { this.value = v; }
        getValue(): string { return this.value; }
        invalidate(): void {}
        render(): string[] { return [this.value]; }
      };
      const kit: AccountUiKit = {
        SelectList: FakeSelect as unknown as AccountUiKit['SelectList'],
        Input: FakeInput as unknown as AccountUiKit['Input'],
        Text: class { t: string; constructor(t: string) { this.t = t; } render() { return [this.t]; } invalidate() {} } as unknown as AccountUiKit['Text'],
        Spacer: class { render() { return ['']; } invalidate() {} } as unknown as AccountUiKit['Spacer'],
        matchesKey: (d, k) => d === k,
        truncateToWidth: (t, w) => t.slice(0, w),
        getSelectListTheme: () => ({ selectedPrefix: (s) => s, selectedText: (s) => s, description: (s) => s, scrollInfo: (s) => s, noMatch: (s) => s }),
        theme: { fg: (_r, t) => t },
      };

      let activeRenamedTo = '';
      let doneSummary: string | undefined;
      const submenu = new AccountsSubmenu(kit, {
        home: root,
        activeAccountId: 'codex',
        onDone: (summary) => { doneSummary = summary; },
        onActiveRenamed: (name) => { activeRenamedTo = name; },
        onSuspendTui: () => {},
        onResumeTui: () => {},
        onRequestRender: () => {},
      });

      assert.ok(submenu.render(80).join('\n').includes('Renamed Codex'));
      currentSelect?.onSelect?.({ value: 'acct:codex', label: 'Renamed Codex' });
      currentSelect?.onSelect?.({ value: 'rename', label: 'Rename account' });
      currentInput?.onSubmit?.('Work Pro');
      assert.equal(activeRenamedTo, 'Work Pro');

      currentSelect?.onSelect?.({ value: 'acct:antigravity', label: 'Main Agy' });
      currentSelect?.onSelect?.({ value: 'remove', label: 'Remove account' });
      currentSelect?.onSelect?.({ value: 'confirm', label: 'Remove "Main Agy"' });
      assert.deepEqual(readStoredAccounts(root, env).map((a) => a.id), ['codex']);

      currentSelect?.onCancel?.();
      assert.equal(doneSummary, 'Work Pro');
    } finally {
      if (originalT3 === undefined) delete process.env.T3CODE_HOME;
      else process.env.T3CODE_HOME = originalT3;
    }

    assert.equal(removeStoredAccount(root, 'codex', env), true);
    assert.equal(existsSync(join(root, 'userdata', 'settings.json')), true);
    assert.deepEqual(readStoredAccounts(root, env), []);
  } finally {
    rmSync(root, { recursive: true, force: true });
  }
});
