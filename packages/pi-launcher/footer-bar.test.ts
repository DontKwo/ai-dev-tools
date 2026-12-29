import assert from 'node:assert/strict';
import { join, sep } from 'node:path';
import test from 'node:test';
import { stripVTControlCharacters } from 'node:util';
import {
  createAnsiFooterTheme,
  formatFooterCwd,
  formatFooterTokens,
  formatTurnDuration,
  renderFooterBar,
  selectActiveQuotaWindows,
  type FooterBarData,
} from './footer-bar.ts';

function baseData(overrides: Partial<FooterBarData> = {}): FooterBarData {
  return {
    cwd: join(`${sep}workspace`, 'projects'),
    home: `${sep}workspace`,
    gitBranch: 'main',
    sessionName: undefined,
    modelId: 'gemini-4-hydrogen-high',
    provider: 'antigravity-acp-cli',
    thinkingLevel: 'high',
    supportsReasoning: true,
    usage: { input: 292_000, output: 88_000, cacheRead: 42_000, cacheWrite: 0, cost: 2.461 },
    latestCacheHitRate: 78.4,
    contextTokens: 291_600,
    contextWindow: 450_000,
    contextPercent: 64.8,
    autoCompactEnabled: true,
    reserveTokens: 16_384,
    accountName: '12 Agy',
    accountDriver: 'antigravity',
    quota: {
      label: 'Gemini',
      primary: {
        fiveHour: 18,
        weekly: 34,
        fiveHourResetAt: 1_000_000 + 135 * 60_000,
        weeklyResetAt: 1_000_000 + (3 * 24 + 4) * 3_600_000,
      },
      extra: [{
        label: 'Claude / GPT',
        windows: {
          fiveHour: 82,
          weekly: 94,
          fiveHourResetAt: 1_000_000 + 45 * 60_000,
          weeklyResetAt: 1_000_000 + 2 * 86_400_000,
        },
      }],
    },
    quotaState: 'live',
    now: 1_000_000,
    ...overrides,
  };
}

test('renderFooterBar shows explicit human-readable labels, auto-compact headroom, and 5h/weekly quotas', () => {
  const lines = renderFooterBar(baseData(), 132, createAnsiFooterTheme(false));
  assert.equal(lines.length, 3);
  assert.match(lines[0], /projects \(main\)/);
  assert.match(lines[0], /Model: gemini-4-hydrogen-high \u2022 high effort/);
  assert.match(lines[1], /Tokens: In 292k  Out 88k  Cached 42k \(78% hit\)/);
  assert.match(lines[1], /Cost: \$2\.461/);
  assert.match(lines[1], /Context: 64\.8% \(292k\/450k, 142k to auto-compact\)/);
  assert.match(lines[2], /Account: 12 Agy/);
  assert.match(lines[2], /5h: 18% used \(resets 2h15m\)/);
  assert.match(lines[2], /Week: 34% used \(resets 3d4h\)/);
});

test('selectActiveQuotaWindows picks third-party bucket when Antigravity runs Claude or GPT models', () => {
  const data = baseData({ modelId: 'claude-4-sonnet' });
  const selected = selectActiveQuotaWindows(data.quota, data.accountDriver, data.modelId);
  assert.equal(selected.label, 'Claude / GPT');
  assert.equal(selected.windows?.fiveHour, 82);
  const lines = renderFooterBar(data, 132, createAnsiFooterTheme(true));
  const plain2 = stripVTControlCharacters(lines[2]);
  assert.match(plain2, /12 Agy \(Claude \/ GPT\)/);
  assert.match(plain2, /5h: 82% used \(resets 45m\)/);
  assert.match(plain2, /Week: 94% used \(resets 2d\)/);
  assert.ok(lines[2].includes('\x1b[33m82% used\x1b[39m'));
  assert.ok(lines[2].includes('\x1b[31m94% used\x1b[39m'));
});

test('renderFooterBar adapts cleanly to narrow terminals and preserves extension statuses', () => {
  const extraStatuses = new Map<string, string>([
    ['launcher-account', '12 Agy'],
    ['launcher-plan', 'Plan: inspect only'],
  ]);
  const lines = renderFooterBar(baseData({ extraStatuses, contextPercent: 95.0, contextTokens: 427_500 }), 60, createAnsiFooterTheme(false));
  assert.equal(lines.length, 3);
  for (const line of lines) assert.ok(line.length <= 60, `line exceeded width 60: ${line}`);
  assert.match(lines[0], /Plan: inspect only/);
  assert.doesNotMatch(lines[0], /launcher-account/);
  assert.match(lines[1], /In 292k\s+Out 88k \$2\.46 Ctx 95\.0% \(6\.1k left\)/);
  assert.match(lines[2], /12 Agy \| 5h: 18% \(2h15m\) \| Wk: 34% \(3d4h\)/);
});

test('formatFooterTokens and formatFooterCwd handle edge cases', () => {
  assert.equal(formatFooterTokens(0), '0');
  assert.equal(formatFooterTokens(950), '950');
  assert.equal(formatFooterTokens(16_384), '16k');
  assert.equal(formatFooterTokens(1_500_000), '1.5M');
  assert.equal(formatFooterCwd(`${sep}workspace`, `${sep}workspace`), '~');
  assert.equal(formatTurnDuration(400), '<1s');
  assert.equal(formatTurnDuration(14_200), '14s');
  assert.equal(formatTurnDuration(75_000), '1m15s');
});

test('renderFooterBar displays live working timer and last-turn duration with token deltas', () => {
  const working = renderFooterBar(baseData({ activeTurnStartedAt: 988_000 }), 132, createAnsiFooterTheme(false));
  assert.match(working[2], /Working 12s$/);

  const completed = renderFooterBar(baseData({
    lastTurn: { durationMs: 14_000, inputDelta: 3_100, outputDelta: 900 },
  }), 132, createAnsiFooterTheme(false));
  assert.match(completed[2], /Last: 14s \(\+3\.1k in \/ 900 out\)$/);
});
