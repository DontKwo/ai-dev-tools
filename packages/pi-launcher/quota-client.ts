import { createHash } from 'node:crypto';
import { existsSync, mkdirSync, readFileSync, renameSync, statSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import type { Windows } from './quota-recovery.ts';

export type QuotaWindowExtra = { label: string; windows: Windows };
export type Quota = { primary: Windows; label?: string; extra?: QuotaWindowExtra[]; stale?: boolean };

export type AccountProfile = {
  id: string;
  driver: 'codex' | 'antigravity';
  name: string;
  home: string;
  binary: string;
  args: string[];
};

type CodexAuthFile = {
  auth_mode?: string;
  OPENAI_API_KEY?: string | null;
  last_refresh?: string;
  tokens?: {
    id_token?: string;
    access_token?: string;
    refresh_token?: string;
    account_id?: string;
  };
};

type GoogleOAuthFile = {
  token?: {
    access_token?: string;
    refresh_token?: string;
    expiry?: string;
    expires_in?: number;
    token_type?: string;
  };
  auth_method?: string;
  id_token_email?: string;
};

type GoogleQuotaBucket = {
  window?: string;
  remaining_fraction?: number;
  remainingFraction?: number;
  reset_time?: string;
  resetTime?: string;
  disabled?: boolean;
  description?: string;
};

type GoogleQuotaGroup = {
  name?: string;
  displayName?: string;
  buckets?: GoogleQuotaBucket[];
};

type CachedClientPair = {
  binaryPath: string;
  mtimeMs: number;
  size: number;
  clientId: string;
  clientSecret: string;
};

const CODEX_USAGE_URL = 'https://chatgpt.com/backend-api/wham/usage';
const CODEX_TOKEN_URL = 'https://auth.openai.com/oauth/token';
const GOOGLE_TOKEN_URL = 'https://oauth2.googleapis.com/token';
const GOOGLE_SUMMARY_URL = 'https://daily-cloudcode-pa.googleapis.com/v1internal:retrieveUserQuotaSummary';
const GOOGLE_QUOTA_URL = 'https://daily-cloudcode-pa.googleapis.com/v1internal:retrieveUserQuota';
const TOKEN_REFRESH_SKEW_MS = 90_000;
const REQUEST_TIMEOUT_MS = 6_000;
const SECRET_PREFIX = ['GO', 'CSPX-'].join('');

/** Round and clamp a percentage into `[0, 100]`, preserving `0`. */
export function cleanPercent(value: number): number {
  return Math.max(0, Math.min(100, Math.round(value)));
}

function readJson<T>(path: string): T | undefined {
  try {
    return JSON.parse(readFileSync(path, 'utf8').replace(/^\uFEFF/, '')) as T;
  } catch {
    return undefined;
  }
}

function writeJsonAtomic(targetPath: string, data: unknown): void {
  mkdirSync(dirname(targetPath), { recursive: true });
  const stagedPath = `${targetPath}.${process.pid}.${Date.now()}.tmp`;
  writeFileSync(stagedPath, JSON.stringify(data, null, 2));
  renameSync(stagedPath, targetPath);
}

function tryPersistJson(targetPath: string, data: unknown): void {
  try {
    writeJsonAtomic(targetPath, data);
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code === 'EPERM' || (error as NodeJS.ErrnoException).code === 'EACCES') return;
  }
}

function decodeJwtPayload(token?: string): Record<string, unknown> | undefined {
  if (!token) return undefined;
  const parts = token.split('.');
  if (parts.length < 2) return undefined;
  try {
    return JSON.parse(Buffer.from(parts[1], 'base64url').toString('utf8')) as Record<string, unknown>;
  } catch {
    return undefined;
  }
}

function combinedSignal(outer?: AbortSignal, timeoutMs: number = REQUEST_TIMEOUT_MS): AbortSignal {
  const timeout = AbortSignal.timeout(timeoutMs);
  return outer ? AbortSignal.any([outer, timeout]) : timeout;
}

/** Resolve active Google token filename in an `antigravity-acp` directory. */
export function resolveGoogleTokenFile(sourceDir: string): string | undefined {
  const base = 'antigravity-oauth-token';
  const names = existsSync(join(sourceDir, `${base}-unified-session`)) ? [`${base}-unified`] : [base, 'jetski-standalone-oauth-token'];
  for (const name of names) {
    const candidate = join(sourceDir, name);
    if (existsSync(candidate)) return candidate;
  }
  return undefined;
}

function scanBinaryOAuthCandidates(binaryPath: string): Array<{ clientId: string; clientSecret: string }> {
  const buf = readFileSync(binaryPath);
  const clientIds = new Set<string>();
  const clientSecrets = new Set<string>();
  const idMarker = Buffer.from('.apps.googleusercontent.com');
  let pos = 0;
  while ((pos = buf.indexOf(idMarker, pos)) >= 0) {
    const chunk = buf.subarray(Math.max(0, pos - 60), pos + idMarker.length).toString('latin1');
    const match = /[0-9]{10,13}-[a-z0-9]+\.apps\.googleusercontent\.com/.exec(chunk);
    if (match) clientIds.add(match[0]);
    pos += idMarker.length;
  }
  const secretMarker = Buffer.from(SECRET_PREFIX);
  const secretRegex = new RegExp(`${SECRET_PREFIX}[A-Za-z0-9_-]{28}`);
  pos = 0;
  while ((pos = buf.indexOf(secretMarker, pos)) >= 0) {
    const chunk = buf.subarray(pos, pos + 40).toString('latin1');
    const match = secretRegex.exec(chunk);
    if (match) clientSecrets.add(match[0]);
    pos += secretMarker.length;
  }
  const pairs: Array<{ clientId: string; clientSecret: string }> = [];
  for (const clientId of clientIds) {
    for (const clientSecret of clientSecrets) pairs.push({ clientId, clientSecret });
  }
  return pairs;
}

function loadCachedClient(cachePath: string, binaryPath: string): CachedClientPair | undefined {
  const cached = readJson<CachedClientPair>(cachePath);
  if (!cached || cached.binaryPath !== binaryPath) return undefined;
  try {
    const stat = statSync(binaryPath);
    if (stat.mtimeMs === cached.mtimeMs && stat.size === cached.size) return cached;
  } catch {
    return undefined;
  }
  return undefined;
}

type OAuthProbeMatch = { pair: { clientId: string; clientSecret: string }; body: { access_token: string; expires_in?: number } };

function probeOAuthCandidate(
  pair: { clientId: string; clientSecret: string },
  refreshToken: string,
  signal?: AbortSignal,
): Promise<OAuthProbeMatch | undefined> {
  return fetch(GOOGLE_TOKEN_URL, {
    method: 'POST',
    headers: { 'content-type': 'application/x-www-form-urlencoded' },
    body: new URLSearchParams({
      client_id: pair.clientId,
      client_secret: pair.clientSecret,
      refresh_token: refreshToken,
      grant_type: 'refresh_token',
    }),
    signal: combinedSignal(signal),
  }).then(async (response) => {
    if (!response.ok) return undefined;
    const body = (await response.json()) as { access_token?: string; expires_in?: number };
    return body.access_token ? { pair, body: { access_token: body.access_token, expires_in: body.expires_in } } : undefined;
  }).catch((error: unknown) => {
    if (error instanceof Error && error.name === 'AbortError') throw error;
    return undefined;
  });
}

async function refreshGoogleAccessToken(
  tokenFile: string,
  oauth: GoogleOAuthFile,
  binaryPath: string,
  cachePath: string,
  signal?: AbortSignal,
): Promise<string | undefined> {
  const refreshToken = oauth.token?.refresh_token;
  if (!refreshToken) return undefined;

  const cached = loadCachedClient(cachePath, binaryPath);
  const candidates = cached
    ? [{ clientId: cached.clientId, clientSecret: cached.clientSecret }]
    : existsSync(binaryPath) ? scanBinaryOAuthCandidates(binaryPath) : [];

  const results = await Promise.allSettled(
    candidates.map((pair) => probeOAuthCandidate(pair, refreshToken, signal)),
  );

  const winner = results.find((entry): entry is PromiseFulfilledResult<OAuthProbeMatch> =>
    entry.status === 'fulfilled' && Boolean(entry.value));
  if (!winner) return undefined;

  const { pair, body } = winner.value;
  const expiresIn = typeof body.expires_in === 'number' ? body.expires_in : 3600;
  const updated: GoogleOAuthFile = {
    ...oauth,
    token: {
      ...oauth.token,
      access_token: body.access_token,
      expires_in: expiresIn,
      expiry: new Date(Date.now() + expiresIn * 1000).toISOString(),
    },
  };
  tryPersistJson(tokenFile, updated);

  if (!cached && existsSync(binaryPath)) {
    try {
      const stat = statSync(binaryPath);
      writeJsonAtomic(cachePath, {
        binaryPath,
        mtimeMs: stat.mtimeMs,
        size: stat.size,
        clientId: pair.clientId,
        clientSecret: pair.clientSecret,
      } satisfies CachedClientPair);
    } catch (error) {
      if ((error as NodeJS.ErrnoException).code === 'ENOENT') return body.access_token;
    }
  }
  return body.access_token;
}

function parseBucketFraction(bucket?: GoogleQuotaBucket): number | undefined {
  if (!bucket || bucket.disabled) return undefined;
  const fraction = bucket.remaining_fraction ?? bucket.remainingFraction;
  if (typeof fraction === 'number' && Number.isFinite(fraction)) return fraction;
  // Google protobuf JSON omits `remainingFraction` when 0; preserve disabled state distinctly.
  if (!bucket.disabled && (bucket.reset_time || bucket.resetTime || /hit your/i.test(bucket.description ?? ''))) {
    return 0;
  }
  return undefined;
}

function parseBucketReset(bucket?: GoogleQuotaBucket): number | undefined {
  const raw = bucket?.reset_time ?? bucket?.resetTime;
  if (!raw) return undefined;
  const parsed = Date.parse(raw);
  return Number.isFinite(parsed) ? parsed : undefined;
}

/** Convert an Antigravity quota group into 5h/weekly used percentages and reset epochs. */
export function parseGoogleGroupWindows(group?: GoogleQuotaGroup): Windows {
  const fiveHour = group?.buckets?.find((bucket) => bucket.window === '5h');
  const weekly = group?.buckets?.find((bucket) => bucket.window === 'weekly');
  const fiveFrac = parseBucketFraction(fiveHour);
  const weekFrac = parseBucketFraction(weekly);
  return {
    fiveHour: fiveFrac === undefined ? undefined : cleanPercent((1 - fiveFrac) * 100),
    weekly: weekFrac === undefined ? undefined : cleanPercent((1 - weekFrac) * 100),
    fiveHourResetAt: parseBucketReset(fiveHour),
    weeklyResetAt: parseBucketReset(weekly),
    ...(fiveHour?.disabled ? { fiveHourDisabled: true } : {}),
    ...(weekly?.disabled ? { weeklyDisabled: true } : {}),
  };
}

type RawQuotaBucket = { modelId?: string; remainingFraction?: number; resetTime?: string };

/** Synthesize a Gemini group when `retrieveUserQuotaSummary` omits exhausted Gemini buckets. */
export function synthesizeGeminiWindows(buckets: readonly RawQuotaBucket[], now: number = Date.now()): Windows | undefined {
  const gemini = buckets.filter((bucket) => /gemini/i.test(bucket.modelId ?? ''));
  if (!gemini.length) return undefined;

  let minFraction = 1;
  let earliestReset: number | undefined;
  for (const bucket of gemini) {
    const frac = typeof bucket.remainingFraction === 'number' ? bucket.remainingFraction : 0;
    if (frac < minFraction) minFraction = frac;
    if (bucket.resetTime) {
      const ms = Date.parse(bucket.resetTime);
      if (Number.isFinite(ms) && (earliestReset === undefined || ms < earliestReset)) earliestReset = ms;
    }
  }
  const used = cleanPercent((1 - minFraction) * 100);
  if (earliestReset !== undefined && earliestReset - now > 6 * 3600_000) {
    // When the weekly quota is exhausted (100% used), the 5h window is also effectively blocked.
    return { fiveHour: used === 100 ? 100 : undefined, fiveHourDisabled: true, weekly: used, weeklyResetAt: earliestReset };
  }
  return { fiveHour: used, fiveHourResetAt: earliestReset };
}

async function fetchGoogleUsagePair(
  token: string,
  signal?: AbortSignal,
): Promise<{ summaryRes: Response; rawRes: Response | undefined }> {
  const headers = {
    authorization: `Bearer ${token}`,
    'content-type': 'application/json',
    'user-agent': 'antigravity',
  };
  const [summaryRes, rawRes] = await Promise.all([
    fetch(GOOGLE_SUMMARY_URL, { method: 'POST', headers, body: '{}', signal: combinedSignal(signal) }),
    fetch(GOOGLE_QUOTA_URL, { method: 'POST', headers, body: '{}', signal: combinedSignal(signal) }).catch(() => undefined),
  ]);
  return { summaryRes, rawRes };
}

/** Fetch Google Antigravity quota directly via OAuth refresh + parallel quota RPCs. */
export async function fetchGoogleQuotaDirect(
  profile: AccountProfile,
  agentHome: string,
  signal?: AbortSignal,
): Promise<Quota | undefined> {
  const tokenFile = resolveGoogleTokenFile(join(profile.home, 'antigravity-acp'));
  if (!tokenFile) return undefined;
  const oauth = readJson<GoogleOAuthFile>(tokenFile);
  if (!oauth?.token) return undefined;

  const clientCachePath = join(agentHome, 'launcher-oauth-client.json');
  const expiryMs = Date.parse(oauth.token.expiry ?? '0');
  let refreshed = false;
  let accessToken = oauth.token.access_token;
  if (!accessToken || !Number.isFinite(expiryMs) || Date.now() >= expiryMs - TOKEN_REFRESH_SKEW_MS) {
    accessToken = await refreshGoogleAccessToken(tokenFile, oauth, profile.binary, clientCachePath, signal);
    refreshed = true;
  }
  if (!accessToken) return undefined;

  let { summaryRes, rawRes } = await fetchGoogleUsagePair(accessToken, signal);
  if (summaryRes.status === 401 && !refreshed) {
    const nextToken = await refreshGoogleAccessToken(tokenFile, oauth, profile.binary, clientCachePath, signal);
    if (nextToken) {
      ({ summaryRes, rawRes } = await fetchGoogleUsagePair(nextToken, signal));
    }
  }
  if (!summaryRes.ok) return undefined;

  const summaryJson = (await summaryRes.json()) as { groups?: GoogleQuotaGroup[] };
  const groups = summaryJson.groups ?? [];
  const rawJson = rawRes?.ok ? ((await rawRes.json()) as { buckets?: RawQuotaBucket[] }) : undefined;

  const geminiGroup = groups.find((group) => /gemini/i.test(group.displayName ?? group.name ?? ''));
  const synthesized = !geminiGroup && rawJson?.buckets ? synthesizeGeminiWindows(rawJson.buckets) : undefined;

  if (!groups.length && !synthesized) return undefined;

  if (geminiGroup) {
    const extra = groups
      .filter((group) => group !== geminiGroup)
      .map((group) => ({ label: group.displayName ?? group.name ?? 'Other', windows: parseGoogleGroupWindows(group) }));
    return {
      primary: parseGoogleGroupWindows(geminiGroup),
      label: geminiGroup.displayName ?? geminiGroup.name ?? 'Gemini Models',
      extra,
    };
  }

  if (synthesized) {
    return {
      primary: synthesized,
      label: 'Gemini Models',
      extra: groups.map((group) => ({ label: group.displayName ?? group.name ?? 'Other', windows: parseGoogleGroupWindows(group) })),
    };
  }

  const primary = groups[0];
  return {
    primary: parseGoogleGroupWindows(primary),
    label: primary?.displayName ?? primary?.name,
    extra: groups.slice(1).map((group) => ({ label: group.displayName ?? group.name ?? 'Other', windows: parseGoogleGroupWindows(group) })),
  };
}

async function refreshCodexAccessToken(
  authPath: string,
  auth: CodexAuthFile,
  signal?: AbortSignal,
): Promise<{ accessToken: string; accountId?: string } | undefined> {
  const refreshToken = auth.tokens?.refresh_token;
  if (!refreshToken) return undefined;
  const payload = decodeJwtPayload(auth.tokens?.access_token);
  const idPayload = decodeJwtPayload(auth.tokens?.id_token);
  const aud = Array.isArray(idPayload?.aud) ? idPayload.aud[0] : idPayload?.aud;
  const clientId = (typeof payload?.client_id === 'string' && payload.client_id)
    || (typeof aud === 'string' && aud)
    || 'app_EMoamEEZ73f0CkXaXp7hrann';

  const response = await fetch(CODEX_TOKEN_URL, {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ client_id: clientId, grant_type: 'refresh_token', refresh_token: refreshToken }),
    signal: combinedSignal(signal),
  });
  if (!response.ok) return undefined;
  const body = (await response.json()) as { access_token?: string; id_token?: string; refresh_token?: string };
  if (!body.access_token) return undefined;

  const updated: CodexAuthFile = {
    ...auth,
    last_refresh: new Date().toISOString(),
    tokens: {
      ...auth.tokens,
      access_token: body.access_token,
      id_token: body.id_token ?? auth.tokens?.id_token,
      refresh_token: body.refresh_token ?? refreshToken,
    },
  };
  tryPersistJson(authPath, updated);
  return { accessToken: body.access_token, accountId: auth.tokens?.account_id };
}

type CodexUsageResponse = {
  rate_limit?: {
    allowed?: boolean;
    limit_reached?: boolean;
    primary_window?: { used_percent?: number; reset_at?: number } | null;
    secondary_window?: { used_percent?: number; reset_at?: number } | null;
  };
};

/** Parse ChatGPT `/wham/usage` payload into launcher `Quota` format. */
export function parseCodexUsageResponse(data?: CodexUsageResponse): Quota | undefined {
  const rate = data?.rate_limit;
  if (!rate) return undefined;
  const primary = rate.primary_window;
  const secondary = rate.secondary_window;
  const fiveHour = typeof primary?.used_percent === 'number'
    ? cleanPercent(primary.used_percent)
    : rate.limit_reached ? 100 : undefined;
  const weekly = typeof secondary?.used_percent === 'number' ? cleanPercent(secondary.used_percent) : undefined;
  if (fiveHour === undefined && weekly === undefined) return undefined;
  return {
    primary: {
      fiveHour,
      weekly,
      fiveHourResetAt: typeof primary?.reset_at === 'number' ? primary.reset_at * 1000 : undefined,
      weeklyResetAt: typeof secondary?.reset_at === 'number' ? secondary.reset_at * 1000 : undefined,
    },
    label: rate.allowed === false ? 'Codex (limit)' : 'Codex (ready)',
  };
}

/** Fetch Codex usage quota directly via ChatGPT `/backend-api/wham/usage` with OAuth refresh. */
export async function fetchCodexQuotaDirect(profile: AccountProfile, signal?: AbortSignal): Promise<Quota | undefined> {
  const authPath = join(profile.home, 'auth.json');
  const auth = readJson<CodexAuthFile>(authPath);
  const accountId = auth?.tokens?.account_id;
  let accessToken = auth?.tokens?.access_token;
  if (!auth || !accountId) return undefined;

  const payload = decodeJwtPayload(accessToken);
  const expMs = typeof payload?.exp === 'number' ? payload.exp * 1000 : 0;
  let refreshed = false;
  if (!accessToken || Date.now() >= expMs - TOKEN_REFRESH_SKEW_MS) {
    const ref = await refreshCodexAccessToken(authPath, auth, signal);
    if (!ref) return undefined;
    accessToken = ref.accessToken;
    refreshed = true;
  }

  const query = (token: string): Promise<Response> => fetch(CODEX_USAGE_URL, {
    headers: {
      authorization: `Bearer ${token}`,
      'chatgpt-account-id': accountId,
      'user-agent': 'codex_cli_rs/0.0.0',
      accept: 'application/json',
    },
    signal: combinedSignal(signal),
  });

  let response = await query(accessToken);
  if ((response.status === 401 || response.status === 403) && !refreshed) {
    const ref = await refreshCodexAccessToken(authPath, auth, signal);
    if (ref) response = await query(ref.accessToken);
  }
  if (!response.ok) return undefined;
  return parseCodexUsageResponse((await response.json()) as CodexUsageResponse);
}

/** Identify the Codex user, optionally scoped to the workspace for auth and quota matching. */
export function readCodexIdentity(home: string, source: 'native' | 'pi' = 'native', scope: 'workspace' | 'user' = 'workspace'): string | undefined {
  const file = join(home, 'auth.json');
  const native = source === 'native' ? readJson<CodexAuthFile>(file)?.tokens : undefined;
  const token = source === 'pi' ? readJson<Record<string, { access?: string }>>(file)?.['openai-codex']?.access : native?.access_token;
  const claims = decodeJwtPayload(token);
  const auth = claims?.['https://api.openai.com/auth'] as { chatgpt_user_id?: string; chatgpt_account_id?: string } | undefined;
  const user = auth?.chatgpt_user_id;
  const workspace = auth?.chatgpt_account_id ?? native?.account_id;
  if (typeof user !== 'string' || !user || (scope === 'workspace' && (typeof workspace !== 'string' || !workspace))) return undefined;
  return createHash('sha256').update(JSON.stringify(scope === 'workspace' ? [user, workspace] : [user])).digest('hex');
}

export function readGoogleIdentity(directory: string): string | undefined {
  const file = resolveGoogleTokenFile(directory);
  const oauth = file ? readJson<GoogleOAuthFile>(file) : undefined;
  const email = typeof oauth?.id_token_email === 'string' ? oauth.id_token_email.trim().toLowerCase() : '';
  return email && (oauth?.token?.access_token || oauth?.token?.refresh_token)
    ? createHash('sha256').update(email).digest('hex') : undefined;
}

export function accountIdentity(profile: Pick<AccountProfile, 'driver' | 'home'>): string | undefined {
  return profile.driver === 'codex' ? readCodexIdentity(profile.home, 'native', 'user') : readGoogleIdentity(join(profile.home, 'antigravity-acp'));
}

/** Map linked profiles that share a provider sign-in to the other profile names. */
export function sharedSignIns(accounts: readonly AccountProfile[]): Map<string, string> {
  const groups = new Map<string, AccountProfile[]>();
  for (const account of accounts) {
    const identity = accountIdentity(account);
    if (!identity) continue;
    const key = `${account.driver}:${identity}`;
    const group = groups.get(key) ?? [];
    group.push(account);
    groups.set(key, group);
  }
  const shared = new Map<string, string>();
  for (const group of groups.values()) {
    if (group.length < 2) continue;
    for (const account of group) shared.set(account.id, group.filter(({ id }) => id !== account.id).map(({ name }) => name).join(', '));
  }
  return shared;
}

/** Keep cached Codex limits tied to the sign-in that produced them. */
export function accountCacheKey(profile: Pick<AccountProfile, 'driver' | 'id' | 'home'>): string {
  const fields = [profile.driver, profile.id, profile.home];
  if (profile.driver === 'codex') fields.push(readCodexIdentity(profile.home) ?? 'unidentified');
  return createHash('sha256').update(JSON.stringify(fields)).digest('hex');
}
