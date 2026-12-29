export type Windows = {
  fiveHour?: number; weekly?: number; fiveHourResetAt?: number; weeklyResetAt?: number;
  fiveHourDisabled?: true; weeklyDisabled?: true;
};
type Limit = { kind: 'quota' | 'check'; resetAt?: number };
export type Recovery = Limit & { sessionFile: string; task: string; provider: string; model: string };
export type RecoveryMode = 'auto' | 'ask' | 'switch' | 'wait' | 'wait-weekly' | 'off';
type Choice<T> = { action: 'switch'; account: T } | { action: 'wait' };
type Outcome = { code: number; recovery?: Recovery };

type RecoveryIO<T> = {
  launch: (account: T, recovery?: Recovery) => Promise<Outcome>;
  available: (account: T, recovery: Recovery, exhausted: T) => Promise<boolean>;
  choose: (account: T, candidates: T[], recovery: Recovery, canWait: boolean) => Promise<Choice<T> | undefined>;
  windows: (account: T, recovery: Recovery) => Promise<Windows | undefined>;
  wait: (delay: number) => Promise<void>;
  now: () => number;
  status: (account: T, action: 'switch' | 'wait' | 'resume', resetAt?: number) => void;
};

const pollMs = 60_000;

export function classifyQuotaError(error: string, now: number = Date.now()): Limit | undefined {
  const text = error.trim();
  if (/input token count|context (?:window|length|overflow)|maximum context length/i.test(text)) return undefined;
  const stamp = /\bresets? at (\d{4}-\d{2}-\d{2}T[\d:.+-]+Z?)/i.exec(text)?.[1];
  const relative = /\btry again in\s*~?(\d+)\s*min\b/i.exec(text)?.[1];
  const resetAt = stamp ? Date.parse(stamp) : relative ? now + Number(relative) * 60_000 : undefined;
  if (/\busage.limit.reached\b|\b(?:hit|reached|exceeded)\b[^\n]{0,65}\busage limit\b|\bdaily quota exceeded\b|\bAntigravity quota exceeded for\b|\breached your current quota\b/i.test(text)) {
    return Number.isFinite(resetAt) ? { kind: 'quota', resetAt } : { kind: 'quota' };
  }
  if (/\b429\b|resource_exhausted|rate.limit.exceeded|quota exceeded|insufficient_quota|usage_not_included/i.test(text)) return { kind: 'check' };
  return undefined;
}

export function exhausted(windows?: Windows): boolean {
  return windows?.fiveHour === 100 || windows?.weekly === 100;
}

export function hasQuota(windows?: Windows): boolean {
  return Boolean(windows && (windows.fiveHour !== undefined || windows.weekly !== undefined) && !exhausted(windows));
}

async function waitForQuota<T>(io: RecoveryIO<T>, account: T, recovery: Recovery, initial?: Windows): Promise<void> {
  let windows = initial;
  let notBefore = recovery.resetAt ?? 0;
  // Query the free usage endpoint. When both windows are exhausted, honor both reset times.
  let firstCheck = true;
  for (;;) {
    const now = io.now();
    notBefore = Math.max(notBefore, windows?.fiveHour === 100 ? windows.fiveHourResetAt ?? 0 : 0,
      windows?.weekly === 100 ? windows.weeklyResetAt ?? 0 : 0);
    if (!firstCheck && now >= notBefore && hasQuota(windows)) return;
    if (firstCheck) io.status(account, 'wait', notBefore > now ? notBefore : undefined);
    const delay = notBefore > now ? notBefore - now + 2000 : pollMs;
    await io.wait(delay);
    windows = await io.windows(account, recovery);
    firstCheck = false;
  }
}

export async function recoverPi<T>(policy: RecoveryMode | (() => RecoveryMode), accounts: T[], first: T, io: RecoveryIO<T>): Promise<number> {
  let account = first;
  let resume: Recovery | undefined;
  const attempted = new Set<T>();
  for (;;) {
    const { code, recovery } = await io.launch(account, resume);
    if (!recovery || code === 130) return code;
    const mode = typeof policy === 'function' ? policy() : policy;
    if (mode === 'off') return code || 1;
    if (resume?.task !== recovery.task || resume.sessionFile !== recovery.sessionFile) attempted.clear();
    attempted.add(account);
    resume = recovery;
    const windows = await io.windows(account, recovery);
    const confirmed = recovery.kind === 'quota' || exhausted(windows);
    if (!confirmed && mode !== 'ask') return code || 1;
    const other = accounts.filter((candidate) => !attempted.has(candidate));
    const shouldSwitch = mode !== 'wait' && (mode !== 'wait-weekly' || windows?.weekly === 100);
    const candidates = !shouldSwitch ? [] : (await Promise.all(other.map(async (candidate) =>
      await io.available(candidate, recovery, account) ? [candidate] : []))).flat();
    const prompt = mode === 'ask' || ((mode === 'switch' || mode === 'wait-weekly') && candidates.length > 0);
    const choice = prompt ? await io.choose(account, candidates, recovery, confirmed)
      : candidates.length ? { action: 'switch' as const, account: candidates[0] } : { action: 'wait' as const };
    if (!choice) return code || 1;
    if (choice.action === 'switch') {
      account = choice.account;
      io.status(account, 'switch');
      continue;
    }
    await waitForQuota(io, account, recovery, windows);
    attempted.clear();
    io.status(account, 'resume');
  }
}
