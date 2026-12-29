import { readFileSync } from 'node:fs';
import { basename, normalize } from 'node:path';
import type { AccountUsage, Quota } from './account-menu.ts';
import type { ActiveSessionRecord } from './active-sessions.ts';
import type { ExternalSession } from './external-history.ts';
import type { AccountProfile } from './quota-client.ts';

export type AgentDriver = 'codex' | 'antigravity';

export type SessionOrigin = {
  driver?: AgentDriver;
  sourceLabel: string;
  accountId?: string;
  accountName?: string;
};

export type SwitchOption = AccountUsage & {
  id: string;
  isOrigin?: boolean;
};

export type SwitchMenuModel = {
  title: string;
  subtitle: string;
  originSummary: string;
  options: SwitchOption[];
};

const ORIGIN_ENTRY = 'launcher-origin';

/** Map a Pi model provider ID to its launcher account driver. */
export function driverForProvider(provider?: string): AgentDriver | undefined {
  if (provider === 'openai-codex') return 'codex';
  if (provider === 'antigravity-acp-cli') return 'antigravity';
  return undefined;
}

/** Return the human-readable coding agent name for a driver. */
export function driverLabel(driver: AgentDriver): string {
  return driver === 'codex' ? 'Codex' : 'Antigravity';
}

/** Determine the originating coding agent and account for an external `/resume` conversation. */
export function inspectExternalOrigin(row: ExternalSession, accounts: readonly AccountProfile[]): SessionOrigin {
  const driver: AgentDriver | undefined = row.source === 'Codex'
    ? 'codex'
    : row.source === 'Antigravity'
      ? 'antigravity'
      : undefined;
  const matched = row.profile ? accounts.find((account) => account.id === row.profile) : undefined;
  return {
    driver,
    sourceLabel: row.source,
    accountId: row.profile,
    accountName: matched?.name,
  };
}

/** Inspect a Pi `.jsonl` session file to determine which coding agent and account started it. */
export function inspectPiSessionOrigin(sessionPath: string, accounts: readonly AccountProfile[]): SessionOrigin | undefined {
  let content = '';
  try {
    content = readFileSync(sessionPath, 'utf8');
  } catch {
    return undefined;
  }
  let importedSource: 'Codex' | 'Antigravity' | undefined;
  const fileName = basename(sessionPath).toLowerCase();
  if (fileName.startsWith('import-codex-')) importedSource = 'Codex';
  else if (fileName.startsWith('import-antigravity-')) importedSource = 'Antigravity';

  let firstProviderDriver: AgentDriver | undefined;
  for (const rawLine of content.split(/\r?\n/)) {
    if (!rawLine.trim()) continue;
    let entry: {
      type?: unknown;
      customType?: unknown;
      provider?: unknown;
      name?: unknown;
      data?: { driver?: unknown; source?: unknown; accountId?: unknown; accountName?: unknown };
      details?: { driver?: unknown; source?: unknown; accountId?: unknown; accountName?: unknown };
    };
    try {
      entry = JSON.parse(rawLine) as typeof entry;
    } catch {
      continue;
    }
    const originRecord = entry.type === 'custom' && entry.customType === ORIGIN_ENTRY
      ? entry.data
      : entry.type === 'custom_message' && entry.customType === 'launcher-external-summary'
        ? entry.details
        : undefined;
    if (originRecord) {
      const driver = originRecord.driver === 'codex' || originRecord.driver === 'antigravity'
        ? originRecord.driver
        : undefined;
      const accountId = typeof originRecord.accountId === 'string' ? originRecord.accountId : undefined;
      const matched = accountId ? accounts.find((account) => account.id === accountId) : undefined;
      const accountName = matched?.name ?? (typeof originRecord.accountName === 'string' ? originRecord.accountName : undefined);
      const sourceLabel = typeof originRecord.source === 'string'
        ? originRecord.source
        : driver
          ? driverLabel(driver)
          : importedSource ?? 'Pi';
      if (driver) return { driver, sourceLabel, accountId, accountName };
    }
    if (!importedSource && entry.type === 'session_info' && typeof entry.name === 'string') {
      if (entry.name.startsWith('[Codex] ')) importedSource = 'Codex';
      else if (entry.name.startsWith('[Antigravity] ')) importedSource = 'Antigravity';
    }
    if (!firstProviderDriver && entry.type === 'model_change' && typeof entry.provider === 'string') {
      firstProviderDriver = driverForProvider(entry.provider);
    }
  }
  const driver = importedSource
    ? (importedSource === 'Codex' ? 'codex' : 'antigravity')
    : firstProviderDriver;
  if (!driver) return undefined;
  return { driver, sourceLabel: importedSource ?? driverLabel(driver) };
}

/** Return true when resuming a conversation crosses between Codex and Antigravity and a matching account exists. */
export function shouldSuggestAccountSwitch(
  origin: SessionOrigin | undefined,
  currentDriver: AgentDriver | undefined,
  accounts: readonly AccountProfile[],
): boolean {
  if (!origin?.driver || !currentDriver || origin.driver === currentDriver) return false;
  return accounts.some((account) => account.driver === origin.driver);
}

/** Build the cross-agent switch picker model with originator first, live/cached usage slots, and a stay option. */
export function buildSwitchMenuModel(
  origin: SessionOrigin,
  currentAccountName: string,
  currentDriver: AgentDriver,
  accounts: readonly AccountProfile[],
  usageFor: (account: AccountProfile) => AccountUsage,
): SwitchMenuModel {
  const targetDriver = origin.driver!;
  const matching = accounts.filter((account) => account.driver === targetDriver);
  const ordered = [
    ...matching.filter((account) => origin.accountId && account.id === origin.accountId),
    ...matching.filter((account) => !origin.accountId || account.id !== origin.accountId),
  ];
  const originLabel = origin.accountName
    ? origin.accountName
    : origin.accountId
      ? `${origin.sourceLabel} (${origin.accountId})`
      : `${origin.sourceLabel} (account unknown)`;
  const options: SwitchOption[] = ordered.map((account) => {
    const isOrigin = Boolean(origin.accountId && account.id === origin.accountId);
    const usage = usageFor(account);
    const displayName = isOrigin ? `${usage.name} (started)` : usage.name;
    return { ...usage, id: account.id, name: displayName, isOrigin };
  });
  options.push({
    id: ':stay',
    name: `Stay on ${currentAccountName} (${driverLabel(currentDriver)})`,
    group: '',
    action: true,
    state: 'unavailable',
  });
  return {
    title: `Switch to a ${driverLabel(targetDriver)} account for this ${origin.sourceLabel} conversation?`,
    subtitle: `Current: ${currentAccountName} (${driverLabel(currentDriver)}). Switching keeps ${driverLabel(currentDriver)} quota untouched.`,
    originSummary: `Started by: ${originLabel}`,
    options,
  };
}

function sameFilePath(a?: string, b?: string): boolean {
  if (!a || !b) return false;
  const normA = normalize(a);
  const normB = normalize(b);
  return process.platform === 'win32' ? normA.toLowerCase() === normB.toLowerCase() : normA === normB;
}

function quotaPeakPercent(quota?: Quota): number | undefined {
  if (!quota?.primary) return undefined;
  const values = [quota.primary.fiveHour, quota.primary.weekly].filter((v): v is number => typeof v === 'number' && Number.isFinite(v));
  return values.length ? Math.max(...values) : undefined;
}

/** Detect same-driver resume risks (session open in another PID or current account >=90% quota with healthier sibling). */
export function buildSameDriverWarningMenu(options: {
  origin?: SessionOrigin;
  currentAccountId?: string;
  currentAccountName: string;
  currentDriver?: AgentDriver;
  sessionPath?: string;
  externalSessionId?: string;
  accounts: readonly AccountProfile[];
  activeSessionsByAccount: ReadonlyMap<string, readonly ActiveSessionRecord[]>;
  cachedQuotaFor: (account: AccountProfile) => Quota | undefined;
  usageFor: (account: AccountProfile) => AccountUsage;
  currentPid?: number;
}): SwitchMenuModel | undefined {
  const { currentDriver, currentAccountId, currentAccountName, accounts, activeSessionsByAccount } = options;
  if (!currentDriver) return undefined;
  const pid = options.currentPid ?? process.pid;

  let concurrentRecord: ActiveSessionRecord | undefined;
  for (const records of activeSessionsByAccount.values()) {
    for (const record of records) {
      if (record.pid === pid) continue;
      if ((options.sessionPath && sameFilePath(record.sessionFile, options.sessionPath))
        || (options.externalSessionId && record.sessionId === options.externalSessionId)) {
        concurrentRecord = record;
        break;
      }
    }
    if (concurrentRecord) break;
  }

  const currentAccount = currentAccountId ? accounts.find((account) => account.id === currentAccountId) : undefined;
  const currentPeak = currentAccount ? quotaPeakPercent(options.cachedQuotaFor(currentAccount)) : undefined;
  const isLowQuota = currentPeak !== undefined && currentPeak >= 90;

  const siblings = accounts.filter((account) => account.driver === currentDriver && account.id !== currentAccountId);
  const hasHealthierSibling = siblings.some((account) => {
    const peak = quotaPeakPercent(options.cachedQuotaFor(account));
    return peak === undefined || peak < 90;
  });

  if (!concurrentRecord && !(isLowQuota && hasHealthierSibling)) return undefined;

  const ordered = [...siblings].sort((a, b) => {
    const aBusy = (activeSessionsByAccount.get(a.id)?.length ?? 0) > 0 ? 1 : 0;
    const bBusy = (activeSessionsByAccount.get(b.id)?.length ?? 0) > 0 ? 1 : 0;
    if (aBusy !== bBusy) return aBusy - bBusy;
    const aOrigin = options.origin?.accountId === a.id ? 0 : 1;
    const bOrigin = options.origin?.accountId === b.id ? 0 : 1;
    if (aOrigin !== bOrigin) return aOrigin - bOrigin;
    return (quotaPeakPercent(options.cachedQuotaFor(a)) ?? 0) - (quotaPeakPercent(options.cachedQuotaFor(b)) ?? 0);
  });

  const switchOptions: SwitchOption[] = ordered.map((account) => {
    const isOrigin = Boolean(options.origin?.accountId && account.id === options.origin.accountId);
    const usage = options.usageFor(account);
    const displayName = isOrigin ? `${usage.name} (started)` : usage.name;
    return { ...usage, id: account.id, name: displayName, isOrigin };
  });
  switchOptions.push({
    id: ':stay',
    name: `Stay on ${currentAccountName} (${driverLabel(currentDriver)})`,
    group: '',
    action: true,
    state: 'unavailable',
  });

  const label = driverLabel(currentDriver);
  if (concurrentRecord) {
    return {
      title: `This conversation is already open on ${concurrentRecord.accountName}`,
      originSummary: `Active in PID ${concurrentRecord.pid}: ${concurrentRecord.title}. Resuming here risks concurrent writes.`,
      subtitle: siblings.length
        ? `Pick an idle ${label} account below or stay on ${currentAccountName}.`
        : `Another terminal has this session open. Confirm below to continue anyway.`,
      options: switchOptions,
    };
  }
  return {
    title: `${currentAccountName} is at ${Math.round(currentPeak!)}% quota`,
    originSummary: options.origin?.accountName
      ? `Started by: ${options.origin.accountName}. A healthier ${label} account is available.`
      : `A ${label} account with more quota headroom is available.`,
    subtitle: `Switch accounts below to avoid hitting a limit, or stay on ${currentAccountName}.`,
    options: switchOptions,
  };
}
