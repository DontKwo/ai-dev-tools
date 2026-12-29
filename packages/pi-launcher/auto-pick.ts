import type { AccountUsage, Quota } from './account-menu.ts';
import type { AccountProfile } from './quota-client.ts';
import { exhausted } from './quota-recovery.ts';

export type AutoPickCandidate = {
  account: AccountProfile;
  usage: AccountUsage;
};

export type AutoPickResult = {
  account: AccountProfile;
  usage: AccountUsage;
  fiveHour?: number;
  weekly?: number;
  inUseCount: number;
};

function quotaPeak(quota?: Quota): number {
  const primary = quota?.primary;
  if (!primary) return 101;
  const five = primary.fiveHour ?? 0;
  const week = primary.weekly ?? 0;
  return Math.max(five, week);
}

function isQuotaExhausted(quota?: Quota): boolean {
  return exhausted(quota?.primary);
}

/** Pick the best non-exhausted, non-duplicate, signed-in account, preferring idle ones with maximum quota headroom. */
export function selectAutoAccount(
  candidates: readonly AutoPickCandidate[],
  driverFilter?: 'codex' | 'antigravity',
): AutoPickResult {
  const scoped = driverFilter ? candidates.filter(({ account }) => account.driver === driverFilter) : candidates;
  if (!scoped.length) {
    throw new Error(driverFilter ? `No enabled ${driverFilter} accounts found.` : 'No enabled accounts found.');
  }
  const usable = scoped.filter(({ usage }) => !usage.duplicateOf && !usage.signIn);
  if (!usable.length) {
    throw new Error('All matching accounts require sign-in or use duplicate credentials.');
  }
  const available = usable.filter(({ usage }) => !isQuotaExhausted(usage.quota));
  if (!available.length) {
    throw new Error('All matching accounts are at 100% quota.');
  }
  const ranked = available
    .map((candidate, index) => ({
      candidate,
      index,
      inUseCount: candidate.usage.activeSessions?.length ?? 0,
      hasQuota: candidate.usage.quota?.primary !== undefined,
      peak: quotaPeak(candidate.usage.quota),
      fiveHour: candidate.usage.quota?.primary?.fiveHour ?? 0,
    }))
    .sort((a, b) => {
      const aIdle = a.inUseCount === 0 ? 0 : 1;
      const bIdle = b.inUseCount === 0 ? 0 : 1;
      if (aIdle !== bIdle) return aIdle - bIdle;
      if (a.hasQuota !== b.hasQuota) return a.hasQuota ? -1 : 1;
      if (a.peak !== b.peak) return a.peak - b.peak;
      if (a.fiveHour !== b.fiveHour) return a.fiveHour - b.fiveHour;
      if (a.inUseCount !== b.inUseCount) return a.inUseCount - b.inUseCount;
      return a.index - b.index;
    });

  const best = ranked[0].candidate;
  return {
    account: best.account,
    usage: best.usage,
    fiveHour: best.usage.quota?.primary?.fiveHour,
    weekly: best.usage.quota?.primary?.weekly,
    inUseCount: best.usage.activeSessions?.length ?? 0,
  };
}

/** Format a concise summary of the auto-picked account for startup output. */
export function formatAutoPickSummary(result: AutoPickResult): string {
  const five = result.fiveHour === undefined ? 'n/a' : `${Math.round(result.fiveHour)}%`;
  const week = result.weekly === undefined ? 'n/a' : `${Math.round(result.weekly)}%`;
  const state = result.inUseCount === 0 ? 'idle' : `${result.inUseCount} active`;
  return `Auto-selected ${result.account.name} (5h: ${five}, Week: ${week}, ${state})`;
}
