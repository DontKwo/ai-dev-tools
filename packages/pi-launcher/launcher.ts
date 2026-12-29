import { execFile, spawn } from 'node:child_process';
import { createHash, randomUUID } from 'node:crypto';
import { copyFileSync, existsSync, mkdirSync, mkdtempSync, readFileSync, renameSync, rmdirSync, rmSync, symlinkSync, writeFileSync } from 'node:fs';
import { readdir, rm } from 'node:fs/promises';
import { enableCompileCache } from 'node:module';

enableCompileCache();
import { homedir, tmpdir } from 'node:os';
import { basename, dirname, isAbsolute, join, resolve } from 'node:path';
import { clearScreenDown, createInterface, cursorTo, moveCursor } from 'node:readline';
import { createInterface as createPrompt } from 'node:readline/promises';
import { setTimeout as pause } from 'node:timers/promises';
import { pathToFileURL } from 'node:url';
import { parseArgs, promisify } from 'node:util';
import { choosePiAccount, type AccountUsage, type Quota } from './account-menu.ts';
import { readActiveSessionsByAccount, type ActiveSessionRecord } from './active-sessions.ts';
import { installPiCodexSignIn, readStoredAccounts, requireDistinctSignIn } from './account-store.ts';
import { googleEnvironment } from './google-environment.ts';
import { sharePiSessions } from './pi-sessions.ts';
import { accountCacheKey, accountIdentity, fetchCodexQuotaDirect, fetchGoogleQuotaDirect, readCodexIdentity, sharedSignIns, type AccountProfile } from './quota-client.ts';
import type { Recovery, RecoveryMode, Windows } from './quota-recovery.ts';
import { renderUsageTable } from './usage-menu.ts';
import type { ExternalSession, ExternalSource, ExternalTranscript } from './external-history.ts';

type Launcher = 't3' | 'pi';
type Profile = AccountProfile;
type CodexWindow = { windowDurationMins?: number; usedPercent?: number; resetsAt?: number };
type CodexLimits = { primary?: CodexWindow; secondary?: CodexWindow };
type GoogleGroup = { name?: string; buckets?: { window?: string; remaining_fraction?: number; reset_time?: string; disabled?: boolean }[] };

const run = promisify(execFile);
const home = homedir();
const state = join(process.env.T3CODE_HOME || join(home, '.t3'), 'userdata');
const piHome = process.env.AGENT_LAUNCHER_SHARED_DIR || process.env.PI_CODING_AGENT_DIR || join(home, '.pi', 'agent');
const defaultPiHome = process.env.PI_CODING_AGENT_DIR || piHome;
const piRoot = process.env.AGENT_LAUNCHER_PI_ROOT || join(process.env.AGENT_LAUNCHER_NPM || '', 'node_modules', '@earendil-works', 'pi-coding-agent');
const piDist = join(piRoot, 'dist');
const piCli = join(piDist, 'bundle', 'cli.js');
const piCommands = new Set(['install', 'remove', 'uninstall', 'update', 'list', 'config', 'auth', 'mcp']);
const googleProvider = 'antigravity-acp-cli';
const quotaExtension = join(import.meta.dirname, 'pi-quota.ts');
const presentationExtension = join(import.meta.dirname, 'pi-workspace.ts');
const interactiveEntry = join(import.meta.dirname, 'pi-interactive.ts');
const personalGoogleToken = 'antigravity-oauth-token';
const unifiedGoogleToken = `${personalGoogleToken}-unified`;
const unifiedGoogleSession = `${unifiedGoogleToken}-session`;
const modelCacheTtl = 24 * 60 * 60 * 1000;
type GoogleModel = { modelId: string; name: string };

function cleanPercent(value: unknown): number | undefined {
  return typeof value === 'number' && Number.isFinite(value) ? Math.max(0, Math.min(100, value)) : undefined;
}

function readJson<T>(file: string): T {
  return JSON.parse(readFileSync(file, 'utf8').replace(/^\uFEFF/, '')) as T;
}

function writeLine(value: string): void {
  process.stdout.write(value + '\n');
}

function profiles(): Profile[] {
  return readStoredAccounts(home, process.env);
}

function codexEnvironment(profile: Profile): NodeJS.ProcessEnv {
  return { ...process.env, CODEX_HOME: profile.home };
}

function codexQuota(profile: Profile, signal?: AbortSignal): Promise<Quota | undefined> {
  return new Promise((finish): void => {
    const child = spawn(profile.binary, ['app-server', '--listen', 'stdio://'], {
      env: codexEnvironment(profile), stdio: ['pipe', 'pipe', 'ignore'], windowsHide: true, signal,
    });
    const lines = createInterface({ input: child.stdout });
    const timeout = setTimeout((): void => done(), 10000);
    function done(quota?: Quota): void {
      clearTimeout(timeout);
      lines.close();
      child.kill();
      finish(quota);
    }
    function send(frame: object): void {
      child.stdin.write(`${JSON.stringify(frame)}\n`);
    }
    child.once('error', (): void => done());
    child.once('exit', (): void => done());
    child.stdin.on('error', (): void => done());
    lines.on('line', (line: string): void => {
      let frame: { id?: number; error?: unknown; result?: { rateLimits?: CodexLimits; rateLimitsByLimitId?: Record<string, CodexLimits> } };
      try { frame = JSON.parse(line); } catch { return; }
      if (frame.error) return done();
      if (frame.id === 1) {
        send({ method: 'initialized' });
        send({ id: 2, method: 'account/rateLimits/read' });
      }
      if (frame.id === 2) {
        const limits = frame.result?.rateLimitsByLimitId?.codex ?? frame.result?.rateLimits;
        if (!limits) return done();
        const windows = [limits.primary, limits.secondary];
        const fiveHour = windows.find((window) => window?.windowDurationMins === 300);
        const weekly = windows.find((window) => window?.windowDurationMins === 10080);
        done({ primary: {
          fiveHour: cleanPercent(fiveHour?.usedPercent), weekly: cleanPercent(weekly?.usedPercent),
          fiveHourResetAt: fiveHour?.resetsAt ? fiveHour.resetsAt * 1000 : undefined,
          weeklyResetAt: weekly?.resetsAt ? weekly.resetsAt * 1000 : undefined,
        } });
      }
    });
    send({ id: 1, method: 'initialize', params: { clientInfo: { name: 'agent-launcher', version: '1.0.0' } } });
  });
}

function activeGoogleToken(directory: string): string {
  return existsSync(join(directory, unifiedGoogleSession)) ? unifiedGoogleToken : personalGoogleToken;
}

async function withGoogleProfile<T>(profile: Profile, forSession: boolean, withProfile: (env: NodeJS.ProcessEnv, folder: string) => Promise<T>): Promise<T> {
  const tempRoot = resolve(tmpdir());
  const folder = mkdtempSync(join(tempRoot, 'agent-launcher-agy-'));
  const gemini = join(folder, '.gemini');
  const cliConfig = join(gemini, 'antigravity-cli');
  const junctions: string[] = [];
  try {
    const source = join(profile.home, 'antigravity-acp');
    const token = activeGoogleToken(source);
    if (!existsSync(join(source, token))) throw new Error(`${profile.name} needs its Google sign-in in T3.`);
    if (forSession) {
      mkdirSync(gemini);
      symlinkSync(source, cliConfig, 'junction');
      junctions.push(cliConfig);
      const sharedGemini = join(home, '.gemini');
      const configuration = join(gemini, 'config');
      mkdirSync(configuration);
      const configFiles = ['AGENTS.md', 'GEMINI.md', 'hooks.json', 'mcp_config.json', 'skills.json'];
      for (const file of ['AGENTS.md', 'GEMINI.md', ...configFiles.map((name) => join('config', name))]) {
        const original = join(sharedGemini, file);
        if (existsSync(original)) copyFileSync(original, join(gemini, file));
      }
      const sharedConfig = join(sharedGemini, 'config');
      for (const directory of ['skills', 'agents', 'commands', 'plugins', 'rules']) {
        const original = join(sharedConfig, directory);
        if (!existsSync(original)) continue;
        const target = join(configuration, directory);
        symlinkSync(original, target, 'junction');
        junctions.push(target);
      }
    } else {
      mkdirSync(cliConfig, { recursive: true });
      copyFileSync(join(source, token), join(cliConfig, token));
      if (token === unifiedGoogleToken) writeFileSync(join(cliConfig, unifiedGoogleSession), '');
    }
    return await withProfile(googleEnvironment(folder), folder);
  } finally {
    for (const junction of junctions) rmSync(junction, { force: true });
    if (dirname(folder) === tempRoot && basename(folder).startsWith('agent-launcher-agy-')) {
      rmSync(folder, { recursive: true, force: true, maxRetries: 5, retryDelay: 100 });
    }
  }
}

function googleWindows(group?: GoogleGroup): Windows {
  const fiveHour = group?.buckets?.find(({ window }) => window === '5h');
  const weekly = group?.buckets?.find(({ window }) => window === 'weekly');
  return {
    fiveHour: fiveHour?.disabled || fiveHour?.remaining_fraction === undefined ? undefined : cleanPercent((1 - fiveHour.remaining_fraction) * 100),
    weekly: weekly?.disabled || weekly?.remaining_fraction === undefined ? undefined : cleanPercent((1 - weekly.remaining_fraction) * 100),
    ...(fiveHour?.disabled ? { fiveHourDisabled: true } : {}),
    ...(weekly?.disabled ? { weeklyDisabled: true } : {}),
    fiveHourResetAt: fiveHour?.reset_time ? Date.parse(fiveHour.reset_time) || undefined : undefined,
    weeklyResetAt: weekly?.reset_time ? Date.parse(weekly.reset_time) || undefined : undefined,
  };
}

async function googleQuota(profile: Profile, signal?: AbortSignal): Promise<Quota | undefined> {
  try {
    return await withGoogleProfile(profile, false, async (env, folder): Promise<Quota | undefined> => {
      const { stdout } = await run(profile.binary, ['--log-file', join(folder, 'usage.log'), 'usage', '--json'], {
        env, cwd: folder, timeout: 12000, windowsHide: true, signal,
      });
      const result = JSON.parse(stdout) as { status?: string; command?: { data?: { groups?: GoogleGroup[] } } };
      const groups = result.command?.data?.groups ?? [];
      if (result.status !== 'SUCCESS' || !groups.length) return undefined;
      const primary = groups.find((group) => /gemini/i.test(group.name ?? '')) ?? groups[0];
      const extra = groups.filter((group) => group !== primary).map((group) => ({ label: group.name || 'Other models', windows: googleWindows(group) }));
      return { primary: googleWindows(primary), label: primary.name, extra };
    });
  } catch {
    return undefined;
  }
}

function piProfileHome(profile: Profile): string {
  const key = createHash('sha256').update(profile.id).digest('hex').slice(0, 16);
  return join(home, '.pi', 'accounts', key);
}

function tokenEmail(token?: string): string | undefined {
  if (!token) return undefined;
  try {
    const claims = JSON.parse(Buffer.from(token.split('.')[1], 'base64url').toString('utf8'));
    const email = claims['https://api.openai.com/profile']?.email ?? claims.email;
    return typeof email === 'string' ? email.trim().toLowerCase() : undefined;
  } catch { return undefined; }
}

function codexEmail(profile: Profile): string | undefined {
  try {
    const { tokens } = readJson<{ tokens?: { id_token?: string; access_token?: string } }>(join(profile.home, 'auth.json'));
    return tokenEmail(tokens?.id_token) ?? tokenEmail(tokens?.access_token);
  } catch { return undefined; }
}

function piStatus(profile: Profile): 'ready' | 'sign in' {
  const expected = readCodexIdentity(profile.home);
  return expected && (readCodexIdentity(piHome, 'pi') === expected || readCodexIdentity(piProfileHome(profile), 'pi') === expected)
    ? 'ready' : 'sign in';
}

function interactive(command: string, args: string[], env: NodeJS.ProcessEnv = process.env, cwd?: string): Promise<number> {
  return new Promise((finish, fail): void => {
    const child = spawn(command, args, { cwd, env, stdio: 'inherit', windowsHide: true });
    child.once('error', fail);
    child.once('exit', (code, signal): void => finish(code ?? (signal === 'SIGINT' ? 130 : 1)));
  });
}

function nativeGoogle(accounts: Profile[]): string {
  const local = process.env.LOCALAPPDATA;
  const common = local ? join(local, 'agy', 'bin', 'agy.exe') : undefined;
  return common && existsSync(common) ? common : accounts.find((account) => account.driver === 'antigravity')?.binary ?? 'agy';
}

type HistorySelection = { id: string; profile?: string };

function sortedHistory(records: ExternalSession[]): ExternalSession[] {
  const unique = new Map<string, ExternalSession>();
  for (const row of records) {
    const current = unique.get(row.id);
    if (!current || (row.transcript && !current.transcript)
      || (Boolean(row.transcript) === Boolean(current.transcript) && row.updated > current.updated)) unique.set(row.id, row);
  }
  return Array.from(unique.values()).sort((a, b) => b.updated - a.updated);
}

async function externalHistory(source: ExternalSource, accounts: Profile[], selection?: HistorySelection): Promise<ExternalSession[]> {
  const { antigravityHistory, antigravityStore, claudeHistory, codexHistory } = await import('./external-history.ts');
  if (source === 'Claude') {
    const roots = new Set([resolve(process.env.CLAUDE_CONFIG_DIR || join(home, '.claude')), join(home, '.claude')]);
    return sortedHistory((await Promise.all([...roots].map((root) => claudeHistory(root, selection?.id)))).flat());
  }
  const matching = accounts.filter((account) => account.driver === (source === 'Codex' ? 'codex' : 'antigravity'));
  if (source === 'Codex') {
    const roots = new Map<string, string | undefined>([[join(home, '.codex'), undefined]]);
    if (process.env.CODEX_HOME) roots.set(resolve(process.env.CODEX_HOME), undefined);
    for (const account of matching) roots.set(resolve(account.home), account.id);
    const targets = [...roots].filter(([, id]) => !selection || id === selection.profile);
    const records = await Promise.all(targets.map(([root, id]) => codexHistory(root, id, selection?.id)));
    return sortedHistory(records.flat());
  }
  const profileRoot = join(state, 'providers', 'antigravity');
  const profiles = await readdir(profileRoot, { withFileTypes: true }).catch(() => []);
  const stores = new Map<string, string | undefined>(profiles.filter((entry) => entry.isDirectory())
    .map((entry) => [join(profileRoot, entry.name, 'antigravity-acp'), undefined]));
  for (const account of matching) stores.set(join(account.home, 'antigravity-acp'), account.id);
  for (const name of ['antigravity', 'antigravity-cli']) stores.set(join(home, '.gemini', name), undefined);
  const local = await Promise.all([...stores].filter(([, id]) => !selection || selection.profile === id)
    .map(([root, id]) => antigravityStore(root, id, selection?.id)));
  if (local.some((records) => records.length > 0)) return sortedHistory(local.flat());
  const account = matching.find(({ id }) => id === selection?.profile);
  const list = (binary: string, env: NodeJS.ProcessEnv): Promise<ExternalSession[]> =>
    antigravityHistory(binary, ['acp'], env, account?.id);
  return account ? withGoogleProfile(account, true, (env) => list(account.binary, env)) : list(nativeGoogle(accounts), process.env);
}

async function importExternalConversation(source: ExternalSource, accounts: Profile[], selection: HistorySelection, directory: string): Promise<string> {
  const { readExternalTranscript, readAntigravityTranscript, saveExternalSession, sessionId } = await import('./external-history.ts');
  if (!sessionId.test(selection.id)) throw new Error('Invalid external session ID.');
  const row = (await externalHistory(source, accounts, selection)).find((entry) => entry.id === selection.id && entry.profile === selection.profile);
  if (!row) throw new Error(`The saved ${source} conversation is no longer available.`);
  const project = row.cwd && isAbsolute(row.cwd) ? row.cwd : process.cwd();
  let transcript: ExternalTranscript;
  if (row.transcript) {
    transcript = await readExternalTranscript(row);
  } else if (row.source === 'Antigravity') {
    const cwd = existsSync(project) ? project : process.cwd();
    const account = accounts.find((profile) => profile.id === row.profile && profile.driver === 'antigravity');
    const read = (binary: string, env: NodeJS.ProcessEnv): Promise<ExternalTranscript> =>
      readAntigravityTranscript(binary, ['acp'], env, row, cwd);
    transcript = await (account ? withGoogleProfile(account, true, (env) => read(account.binary, env)) : read(nativeGoogle(accounts), process.env));
  } else {
    throw new Error('The saved transcript is unavailable.');
  }
  const originName = row.profile ? accounts.find((profile) => profile.id === row.profile)?.name : undefined;
  return saveExternalSession(directory, row, project, transcript, originName);
}

function preparePiHome(profile: Profile): string {
  if (!existsSync(piCli)) throw new Error('Pi is unavailable. Launch from the installed pi -b command.');
  const directory = piProfileHome(profile);
  mkdirSync(directory, { recursive: true });
  for (const file of ['SYSTEM.md', 'APPEND_SYSTEM.md', 'settings.json', 'AGENTS.md', 'mcp.json', 'keybindings.json']) {
    const target = join(directory, file);
    const source = join(piHome, file);
    if (!existsSync(target) && existsSync(source)) copyFileSync(source, target);
  }
  for (const resource of ['extensions', 'prompts', 'skills', 'themes']) {
    const target = join(directory, resource);
    const source = join(piHome, resource);
    if (!existsSync(target) && existsSync(source)) symlinkSync(source, target, 'junction');
  }
  const sharedBinaries = join(piHome, 'bin');
  if (!existsSync(join(directory, 'bin')) && existsSync(sharedBinaries)) {
    symlinkSync(sharedBinaries, join(directory, 'bin'), 'junction');
  }
  sharePiSessions(piHome, directory);
  return directory;
}

async function connectPi(profile: Profile): Promise<string> {
  const expected = readCodexIdentity(profile.home);
  if (!expected) throw new Error(`${profile.name} needs its ChatGPT sign-in. Reconnect it via /accounts in plain Pi.`);
  requireDistinctSignIn(profile, profiles());
  if (readCodexIdentity(piHome, 'pi') === expected) {
    const previous = piProfileHome(profile);
    if (existsSync(previous)) sharePiSessions(piHome, previous);
    return piHome;
  }
  const directory = preparePiHome(profile);
  if (readCodexIdentity(directory, 'pi') === expected) return directory;
  const email = codexEmail(profile);
  writeLine(`Sign in to Pi as ${profile.name}${email ? ` (${email})` : ''}. Choose the matching account and workspace.`);
  const staging = mkdtempSync(join(tmpdir(), 'pi-oauth-'));
  try {
    const env = { ...process.env, PI_CODING_AGENT_DIR: staging };
    const result = await interactive(process.execPath, [piCli, 'auth', 'login', 'openai-codex'], env);
    requireDistinctSignIn(profile, profiles());
    if (result !== 0 || readCodexIdentity(profile.home) !== expected || !installPiCodexSignIn(directory, staging, expected)) {
      throw new Error(`Pi still needs the sign-in for ${profile.name}. Choose the matching account in the browser.`);
    }
    return directory;
  } finally {
    rmSync(staging, { recursive: true, force: true });
  }
}

async function getQuota(account: Profile, signal?: AbortSignal, preferNativeWindows: boolean = false): Promise<Quota | undefined> {
  if (account.driver === 'codex') {
    if (existsSync(join(account.home, 'auth.json'))) {
      const direct = await fetchCodexQuotaDirect(account, signal).catch(() => undefined);
      if (direct || signal?.aborted) return direct;
    }
    return codexQuota(account, signal);
  }
  if (preferNativeWindows) {
    const native = await googleQuota(account, signal);
    if (native || signal?.aborted) return native;
  }
  const direct = await fetchGoogleQuotaDirect(account, piHome, signal).catch(() => undefined);
  if (direct || signal?.aborted || preferNativeWindows) return direct;
  return googleQuota(account, signal);
}

function usageTable(launcher: Launcher, accounts: Profile[], quotas: (Quota | undefined)[]): string {
  const shared = sharedSignIns(accounts);
  const activeMap = readActiveSessionsByAccount(piHome);
  return renderUsageTable(accounts.flatMap((profile, index) => {
    const quota = quotas[index];
    const group = shared.has(profile.id) ? 'Duplicate sign-in' : profile.driver === 'antigravity' ? quota?.label ?? 'Gemini'
      : launcher === 'pi' ? `Codex (${piStatus(profile)})` : 'Codex';
    const inUse = activeMap.get(profile.id)?.map((session) => session.title);
    return [{ number: index + 1, name: profile.name, group, ...(inUse?.length ? { inUse } : {}), ...quota?.primary },
      ...(quota?.extra?.map(({ label, windows }) => ({ group: label, ...windows })) ?? [])];
  }), process.stdout.columns, process.platform === 'win32');
}

async function pickAccount(launcher: Launcher, accounts: Profile[]): Promise<string> {
  if (launcher === 'pi' && process.stdin.isTTY && process.stdout.isTTY && process.env.TERM !== 'dumb'
    && process.stdout.columns >= 24 && process.stdout.rows >= 7) return pickPiAccount(accounts);
  const question = `Choose account [1-${accounts.length}, Enter to cancel] `;
  if (launcher === 'pi' || !process.stdin.isTTY || !process.stdout.isTTY || process.stdout.columns < 40) {
    writeLine(usageTable(launcher, accounts, await Promise.all(accounts.map((account) => getQuota(account)))));
    return ask(question);
  }
  writeLine(usageTable(launcher, accounts, []));
  writeLine('Checking live usage...');
  const prompt = createInterface({ input: process.stdin, output: process.stdout });
  const result = new Promise<string>((resolve) => {
    prompt.once('close', () => resolve(''));
    prompt.question(question, (answer) => resolve(answer.trim()));
  });
  let choosing = true;
  void Promise.allSettled(accounts.map((account) => getQuota(account))).then((results) => {
    if (!choosing || prompt.line) return;
    const rowCount = usageTable(launcher, accounts, []).split('\n').length;
    moveCursor(process.stdout, 0, -(rowCount + 1));
    cursorTo(process.stdout, 0);
    clearScreenDown(process.stdout);
    writeLine(usageTable(launcher, accounts, results.map((result) => result.status === 'fulfilled' ? result.value : undefined)));
    prompt.prompt();
  });
  prompt.setPrompt(question);
  try { return await result; }
  finally { choosing = false; prompt.close(); }
}

function hasUsage(quota?: Quota): quota is Quota {
  return [quota?.primary, ...(quota?.extra?.map(({ windows }) => windows) ?? [])]
    .some((window) => window?.fiveHour !== undefined || window?.weekly !== undefined || window?.fiveHourDisabled || window?.weeklyDisabled);
}

function cachedUsage(file: string): Quota | undefined {
  try {
    const cached = readJson<{ checkedAt: number; quota?: Quota }>(file);
    const age = Date.now() - cached.checkedAt;
    return age >= 0 && age < 7 * 24 * 60 * 60_000 && hasUsage(cached.quota) ? cached.quota : undefined;
  } catch {
    return undefined;
  }
}

async function cacheUsage(directory: string, file: string, quota: Quota): Promise<Quota> {
  const staged = `${file}.${randomUUID()}.tmp`;
  try {
    mkdirSync(directory, { recursive: true });
    writeFileSync(staged, JSON.stringify({ checkedAt: Date.now(), quota }));
    renameSync(staged, file);
  } catch {
    await rm(staged, { force: true }).catch(() => undefined);
  }
  return quota;
}

function accountUsage(account: Profile, duplicateOf?: string, activeMap?: Map<string, ActiveSessionRecord[]>): AccountUsage {
  const file = join(piHome, 'launcher-usage', `${accountCacheKey(account)}.json`);
  const activeSessions = activeMap?.get(account.id)?.map((session) => session.title);
  return { name: account.name, group: account.driver === 'codex' ? 'Codex' : 'Gemini', quota: duplicateOf ? undefined : cachedUsage(file), duplicateOf,
    ...(activeSessions?.length ? { activeSessions } : {}),
    signIn: account.driver === 'codex' ? piStatus(account) === 'sign in' : !accountIdentity(account), state: 'checking' };
}

async function refreshAccountUsage(account: Profile, signal?: AbortSignal, preferNativeWindows: boolean = false): Promise<Quota | undefined> {
  if (!accountIdentity(account)) return undefined;
  const key = accountCacheKey(account);
  const quota = await getQuota(account, signal, preferNativeWindows);
  if (signal?.aborted || !hasUsage(quota) || key !== accountCacheKey(account)) return undefined;
  const dir = join(piHome, 'launcher-usage');
  return cacheUsage(dir, join(dir, `${key}.json`), quota);
}

async function pickPiAccount(accounts: Profile[]): Promise<string> {
  const shared = sharedSignIns(accounts);
  const initialActive = readActiveSessionsByAccount(piHome);
  const items = accounts.map((account) => accountUsage(account, shared.get(account.id), initialActive));
  return choosePiAccount(items, async (index, signal) => {
    const active = readActiveSessionsByAccount(piHome).get(accounts[index].id)?.map((session) => session.title);
    items[index].activeSessions = active?.length ? active : undefined;
    return shared.has(accounts[index].id) ? undefined : refreshAccountUsage(accounts[index], signal);
  });
}

async function listAccountUsage(accounts: Profile[], live: boolean, selected?: string): Promise<void> {
  const targets = selected === undefined ? accounts : accounts.filter(({ id }) => id === selected);
  if (selected !== undefined && !targets.length) throw new Error('Unknown linked account for usage.');
  const shared = sharedSignIns(accounts);
  const activeMap = readActiveSessionsByAccount(piHome);
  const rows = await Promise.all(targets.map(async (account) => {
    const cached = accountUsage(account, shared.get(account.id), activeMap);
    const quota = live && !cached.duplicateOf ? await refreshAccountUsage(account, undefined, true).catch(() => undefined) : undefined;
    const state: AccountUsage['state'] = quota ? 'live' : 'unavailable';
    return { ...cached, id: account.id, quota: quota ?? cached.quota, state };
  }));
  writeLine(JSON.stringify(rows));
}

async function ask(question: string): Promise<string> {
  const prompt = createPrompt({ input: process.stdin, output: process.stdout });
  try {
    return (await prompt.question(question)).trim();
  } finally { prompt.close(); }
}

async function openNative(profile: Profile, extra: string[]): Promise<number> {
  requireDistinctSignIn(profile, profiles());
  if (/^(login|logout)$/.test(extra[0] ?? '')) throw new Error('Manage linked credentials with /accounts in plain Pi.');
  if (profile.driver === 'antigravity') {
    return await withGoogleProfile(profile, true, (env, folder): Promise<number> => interactive(profile.binary, [
      '--no-server', '--dangerously-skip-permissions', '--log-file', join(folder, 'session.log'), ...extra,
    ], env));
  }
  return await interactive(profile.binary, ['--dangerously-bypass-approvals-and-sandbox', ...extra], codexEnvironment(profile));
}

async function openPiAntigravity(profile: Profile, piEnv: NodeJS.ProcessEnv, extra: string[], entry: string): Promise<number> {
  const extension = join(import.meta.dirname, 'pi-antigravity.ts');
  if (!existsSync(join(import.meta.dirname, 'node_modules', 'pi-antigravity-acp-provider', 'package.json'))) {
    throw new Error('The Pi Antigravity extension is missing. Run npm ci in the agent-launcher directory.');
  }
  return await withGoogleProfile(profile, true, async (env, folder): Promise<number> => {
    const models = await googleModels(profile, env, folder);
    return interactive(process.execPath, [entry, '--approve', '--extension', extension, '--models', `${googleProvider}/*`, ...extra], {
      ...piEnv,
      AGY_ACP_CLI: profile.binary,
      AGENT_LAUNCHER_AGY_HOME: folder,
      AGENT_LAUNCHER_AGY_MODELS: JSON.stringify(models),
    });
  });
}

async function refreshGoogleModelsCache(profile: Profile, env: NodeJS.ProcessEnv, folder: string, cache: string): Promise<GoogleModel[]> {
  const { stdout } = await run(profile.binary, ['--log-file', join(folder, 'models.log'), 'models'], {
    env, cwd: folder, timeout: 15000, windowsHide: true,
  });
  const models = stdout.split(/\r?\n/).flatMap((line) => {
    const row = /^([a-z0-9][a-z0-9_.-]*)\t(.+)$/i.exec(line.trim());
    return row ? [{ modelId: row[1], name: row[2] }] : [];
  });
  if (!models.length) throw new Error(`Antigravity returned no models for ${profile.name}.`);
  writeFileSync(cache, JSON.stringify({ cachedAt: Date.now(), models }));
  return models;
}

async function googleModels(profile: Profile, env: NodeJS.ProcessEnv, folder: string): Promise<GoogleModel[]> {
  const cache = join(piProfileHome(profile), 'launcher-models.json');
  try {
    const saved = readJson<{ cachedAt: number; models: GoogleModel[] }>(cache);
    if (Array.isArray(saved.models) && saved.models.length) {
      if (Date.now() - saved.cachedAt >= modelCacheTtl) {
        // Return stale models immediately to keep startup non-blocking; refresh cache in background.
        void withGoogleProfile(profile, false, (bgEnv, bgFolder) => refreshGoogleModelsCache(profile, bgEnv, bgFolder, cache)).catch(() => {});
      }
      return saved.models;
    }
  } catch (error) {
    if (!(error instanceof SyntaxError) && (error as NodeJS.ErrnoException).code !== 'ENOENT') throw error;
  }
  return refreshGoogleModelsCache(profile, env, folder, cache);
}

type PiArgs = {
  resumeFlags: string[];
  unknownFlags: Map<string, unknown>;
  mode?: 'text' | 'json' | 'rpc';
  tuiMode?: string;
  sessionDir?: string;
  model?: string;
  models?: string[];
  provider?: string;
  session?: string;
  sessionId?: string;
  fork?: string;
  continue?: boolean;
  resume?: boolean;
  apiKey?: string;
  print?: boolean;
  noSession?: boolean;
  noSkills?: boolean;
  offline?: boolean;
};

function googleWindowsForModel(quota: Quota | undefined, thirdParty: boolean): Windows | undefined {
  return thirdParty ? quota?.extra?.find(({ label }) => /claude|gpt/i.test(label))?.windows : quota?.primary;
}

function accountProvider(account: Profile): string {
  return account.driver === 'codex' ? 'openai-codex' : googleProvider;
}

function recoverableArgs(parsed: PiArgs, extra: string[]): boolean {
  return !parsed.noSession && !parsed.noSkills && !parsed.apiKey && parsed.mode !== 'rpc'
    && !parsed.unknownFlags.size && !extra.includes('--agent-dir');
}

async function openPi(first: Profile | undefined, accounts: Profile[], override: RecoveryMode | undefined, extra: string[]): Promise<number> {
  if (!existsSync(piCli)) throw new Error('Pi is unavailable. Run adt pi setup.');
  if (first && extra[0] === 'auth' && /^(login|logout)$/.test(extra[1] ?? '')) throw new Error('Manage linked credentials with /accounts in plain Pi.');
  if (piCommands.has(extra[0])) {
    const directory = first?.driver === 'codex' ? await connectPi(first) : first ? preparePiHome(first) : defaultPiHome;
    return interactive(process.execPath, [piCli, ...extra], { ...process.env, PI_CODING_AGENT_DIR: directory });
  }
  const nativeArgs = await import(pathToFileURL(resolve(piDist, 'cli', 'args.js')).href) as { parseArgs: (args: string[]) => PiArgs };
  const parsed = nativeArgs.parseArgs(extra);
  const interactiveMode = !parsed.mode && !parsed.print && process.stdin.isTTY && process.stdout.isTTY;
  const canRecover = accounts.length > 0 && recoverableArgs(parsed, extra) && override !== 'off';
  const folder = canRecover ? mkdtempSync(join(tmpdir(), 'pi-quota-')) : undefined;
  const handoff = folder ? join(folder, 'handoff.json') : undefined;
  const transferFolder = interactiveMode ? mkdtempSync(join(tmpdir(), 'pi-transfer-')) : undefined;
  const sessionHandoffFile = transferFolder ? join(transferFolder, 'session-handoff.json') : undefined;
  const targetGroups = new Map<Profile, boolean | undefined>();
  const { isThirdPartyGoogleModel, recoveryInput } = await import('./pi-quota.ts');
  const { hasQuota, recoverPi } = await import('./quota-recovery.ts');
  const { readRecoveryMode } = await import('./launcher-preferences.ts');

  let transferSession: string | undefined;

  async function launch(account: Profile | undefined, recovery?: Recovery): Promise<{ code: number; recovery?: Recovery }> {
    if (account?.driver === 'antigravity') requireDistinctSignIn(account, profiles());
    const directory = account?.driver === 'codex' ? await connectPi(account) : account ? preparePiHome(account) : defaultPiHome;
    const provider = account ? accountProvider(account) : undefined;
    const group = account ? targetGroups.get(account) : undefined;
    const defaultStart = !recovery && !transferSession && !parsed.model && !parsed.provider
      && !parsed.models && !parsed.session && !parsed.sessionId && !parsed.fork && !parsed.continue && !parsed.resume;
    const env = {
      ...process.env,
      PI_CODING_AGENT_DIR: directory,
      AGENT_LAUNCHER_PI_PROVIDER: recovery || transferSession || (!parsed.model && !parsed.provider) ? provider : undefined,
      AGENT_LAUNCHER_PI_CODEX_DEFAULT: account?.driver === 'codex' && defaultStart ? '1' : undefined,
      AGENT_LAUNCHER_PI_ANTIGRAVITY_DEFAULT: account?.driver === 'antigravity' && defaultStart ? '1' : undefined,
      AGENT_LAUNCHER_PI_HANDOFF: account ? handoff : undefined,
      AGENT_LAUNCHER_PI_TASK: recovery?.task,
      AGENT_LAUNCHER_PI_MODEL: recovery?.model,
      AGENT_LAUNCHER_PI_GOOGLE_GROUP: group === undefined ? undefined : group ? 'third-party' : 'gemini',
      AGENT_LAUNCHER_SHARED_DIR: piHome,
      AGENT_LAUNCHER_ACCOUNT: account?.name ?? 'Default profile',
      AGENT_LAUNCHER_ACCOUNT_ID: account?.id,
      AGENT_LAUNCHER_ACCOUNT_DRIVER: account?.driver,
      AGENT_LAUNCHER_ACCOUNT_CACHE_KEY: account ? accountCacheKey(account) : undefined,
      AGENT_LAUNCHER_PI_ON_LIMIT: override,
      AGENT_LAUNCHER_SESSION_HANDOFF: sessionHandoffFile,
      AGENT_LAUNCHER_PI_ROOT: piRoot,
      PI_SKIP_VERSION_CHECK: process.env.PI_SKIP_VERSION_CHECK ?? '1',
    };
    const session = recovery?.sessionFile ?? transferSession;
    if (!recovery) transferSession = undefined;
    const args = session ? [
      ...parsed.resumeFlags, ...(parsed.mode ? ['--mode', parsed.mode] : []), ...(parsed.print ? ['--print'] : []),
      ...(parsed.sessionDir ? ['--session-dir', parsed.sessionDir] : []), ...(parsed.tuiMode ? ['--tui-mode', parsed.tuiMode] : []),
      ...(parsed.offline ? ['--offline'] : []), '--session', session, ...(recovery ? ['--', recoveryInput] : []),
    ] : extra;
    const entry = interactiveMode ? interactiveEntry : piCli;
    const piArgs = [...(account ? ['--extension', quotaExtension] : []),
      ...(interactiveMode ? ['--extension', presentationExtension] : []), ...args];
    const code = account?.driver === 'antigravity'
      ? await openPiAntigravity(account, env, piArgs, entry)
      : await interactive(process.execPath, [entry, ...(account ? ['--approve'] : []),
        ...(provider ? ['--models', `${provider}/*`] : []), ...piArgs], env);
    if (!handoff || !existsSync(handoff)) return { code };
    const signal = readJson<Recovery>(handoff);
    rmSync(handoff);
    return { code, recovery: signal };
  }

  try {
    let currentAccount = first;
    while (true) {
      let exitCode = 0;
      if (!folder || !currentAccount) {
        ({ code: exitCode } = await launch(currentAccount));
      } else {
        const driver = currentAccount.driver;
        const connected = profiles();
        const ordered = [...connected.filter((account) => account.driver === driver), ...connected.filter((account) => account.driver !== driver)];
        const duplicates = sharedSignIns(ordered);
        exitCode = await recoverPi(() => readRecoveryMode(piHome, override), ordered, currentAccount, {
          launch,
          available: async (account, recovery, exhausted) => {
            const identity = accountIdentity(account);
            if (duplicates.has(account.id) || (identity && account.driver === exhausted.driver && identity === accountIdentity(exhausted))) return false;
            if (account.driver === 'codex') return piStatus(account) === 'ready' && hasQuota((await getQuota(account))?.primary);
            const quota = await getQuota(account);
            const thirdParty = isThirdPartyGoogleModel(recovery.model);
            for (const group of [thirdParty, !thirdParty]) {
              if (!hasQuota(googleWindowsForModel(quota, group))) continue;
              targetGroups.set(account, group);
              return true;
            }
            return false;
          },
          windows: async (account, recovery) => {
            const quota = await getQuota(account);
            return account.driver === 'codex' ? quota?.primary : googleWindowsForModel(quota, isThirdPartyGoogleModel(recovery.model));
          },
          choose: async (account, candidates, recovery, canWait) => {
            console.error(`\n${account.name} stopped at a ${canWait ? 'usage limit' : 'provider rate limit'}. Pi saved the session.`);
            candidates.forEach((candidate, index) => writeLine(`  ${index + 1}. Resume with ${candidate.name}`));
            if (canWait) writeLine(`  w. Wait on ${account.name} and resume`);
            if (!process.stdin.isTTY) return undefined;
            const answer = await ask('Choose recovery [Enter to keep the saved session] ');
            if (answer.toLowerCase() === 'w' && canWait) return { action: 'wait' };
            const next = candidates[Number(answer) - 1];
            if (next) return { action: 'switch', account: next };
            console.error(`Resume manually with pi -b -- --session "${recovery.sessionFile}"`);
            return undefined;
          },
          wait: async (delay) => {
            const abort = new AbortController();
            const cancel = (): void => abort.abort();
            process.once('SIGINT', cancel);
            try { await pause(delay, undefined, { signal: abort.signal }); }
            finally { process.removeListener('SIGINT', cancel); }
          },
          now: Date.now,
          status: (account, action, resetAt) => {
            if (action === 'wait') {
              const when = resetAt ? ` until ${new Date(resetAt).toLocaleString()}` : ' for available quota';
              console.error(`Waiting on ${account.name}${when}. Ctrl+C stops waiting. Your Pi session is saved.`);
            } else {
              if (action === 'resume') targetGroups.set(account, undefined);
              console.error(`Resuming the saved Pi session with ${account.name}.`);
            }
          },
        });
      }
      if (sessionHandoffFile && existsSync(sessionHandoffFile)) {
        const handoffPayload = readJson<{ targetAccountId: string; sessionPath: string }>(sessionHandoffFile);
        rmSync(sessionHandoffFile, { force: true });
        const nextAccount = profiles().find((account) => account.id === handoffPayload.targetAccountId);
        if (nextAccount && handoffPayload.sessionPath) {
          currentAccount = nextAccount;
          transferSession = handoffPayload.sessionPath;
          continue;
        }
        console.error(`Destination account is no longer configured. Handoff saved at ${handoffPayload.sessionPath}.`);
      }
      return exitCode;
    }
  } catch (error) {
    if (error instanceof Error && error.name === 'AbortError') return 130;
    throw error;
  } finally {
    if (handoff) rmSync(handoff, { force: true });
    if (folder) rmdirSync(folder);
    if (sessionHandoffFile) rmSync(sessionHandoffFile, { force: true });
    if (transferFolder) rmdirSync(transferFolder);
  }
}

async function main(argv: string[]): Promise<number> {
  const [launcher, flag] = argv;
  if (launcher === 'pi' && flag === '--native') return openPi(undefined, profiles(), undefined, argv.slice(2));
  if ((launcher !== 't3' && launcher !== 'pi') || flag !== '-b') throw new Error('Use t3 -b or pi -b.');
  const args = argv.slice(2);
  const separator = args.indexOf('--');
  const options = separator === -1 ? args : args.slice(0, separator);
  const extra = separator === -1 ? [] : args.slice(separator + 1);
  const { values } = parseArgs({ args: options, options: {
    list: { type: 'boolean' }, account: { type: 'string' }, login: { type: 'string' }, help: { type: 'boolean' },
    ...(launcher === 'pi' ? {
      auto: { type: 'boolean' as const }, codex: { type: 'boolean' as const }, agy: { type: 'boolean' as const },
      'on-limit': { type: 'string' as const }, history: { type: 'string' as const }, doctor: { type: 'boolean' as const },
      'usage-json': { type: 'string' as const }, 'usage-account': { type: 'string' as const },
      conversation: { type: 'string' as const }, 'history-profile': { type: 'string' as const }, 'history-save-dir': { type: 'string' as const },
    } : {}),
  } });
  const mode = values['on-limit'] as RecoveryMode | undefined;
  const { recoveryModes } = await import('./launcher-preferences.ts');
  if (mode !== undefined && !recoveryModes.includes(mode)) throw new Error(`Use --on-limit ${recoveryModes.join(', ')}.`);
  if (values.help) {
    writeLine(`Use ${launcher} -b [--list | --account PROFILE | ${launcher === 'pi' ? '--auto [--codex | --agy] | ' : ''}--doctor]${launcher === 'pi' ? ` [--on-limit ${recoveryModes.join('|')}]` : ''} [-- agent arguments]`);
    if (launcher === 'pi') writeLine('Use /settings for quota recovery & accounts, /handoff for compact session transfer, and /doctor for MCP schema cost.');
    return 0;
  }
  if (values.codex && values.agy) throw new Error('Choose only one of --codex or --agy.');
  if ((values.codex || values.agy) && !values.auto) throw new Error('Use --codex or --agy with --auto.');
  if ([values.list, values.account, values.login, values.doctor, values.auto].filter(Boolean).length > 1) {
    throw new Error('Choose one of --list, --account, --login, --auto, or --doctor.');
  }
  const accounts = profiles();
  if (values['usage-json'] !== undefined) {
    if (values['usage-json'] !== 'cached' && values['usage-json'] !== 'live') throw new Error('Use --usage-json cached or live.');
    await listAccountUsage(accounts, values['usage-json'] === 'live', values['usage-account']);
    return 0;
  }
  if (values['usage-account'] !== undefined) throw new Error('Use --usage-account with --usage-json.');
  if (values.doctor) {
    const { formatDoctorReport, runPiDoctor } = await import('./mcp-audit.ts');
    writeLine(formatDoctorReport(await runPiDoctor(accounts, piHome)));
    return 0;
  }
  if (values.history === 'Codex' || values.history === 'Claude' || values.history === 'Antigravity') {
    const directory = values['history-save-dir'];
    if (values.conversation !== undefined) {
      if (!directory) throw new Error('A Pi session directory is required to import a conversation.');
      writeLine(JSON.stringify(await importExternalConversation(values.history, accounts, { id: values.conversation, profile: values['history-profile'] }, directory)));
    } else {
      const data = (await externalHistory(values.history, accounts)).map(({ transcript: _transcript, ...row }) => row);
      writeLine(JSON.stringify(data));
    }
    return 0;
  }
  if (values.history !== undefined || values.conversation !== undefined || values['history-profile'] !== undefined || values['history-save-dir'] !== undefined) {
    throw new Error('Use --history Codex, Claude, or Antigravity.');
  }
  if (!accounts.length && launcher === 'pi' && !values.account && !values.login && !values.list) {
    return openPi(undefined, accounts, mode, ['--approve', ...extra]);
  }
  if (!accounts.length) throw new Error('No enabled Codex or Antigravity profiles in T3.');
  if (values.account || values.login) {
    const profile = accounts.find(({ id }) => id === (values.account ?? values.login));
    if (!profile) throw new Error('Unknown T3 profile ID.');
    if (values.account) return launcher === 'pi' ? openPi(profile, accounts, mode, extra) : openNative(profile, extra);
    if (launcher !== 'pi' || profile.driver !== 'codex') throw new Error('Pi sign-in applies to Codex profiles.');
    await connectPi(profile);
    writeLine(`${profile.name} is ready in Pi.`);
    return 0;
  }
  if (values.list) {
    writeLine(usageTable(launcher, accounts, await Promise.all(accounts.map((account) => getQuota(account)))));
    return 0;
  }
  if (values.auto && launcher === 'pi') {
    const { formatAutoPickSummary, selectAutoAccount } = await import('./auto-pick.ts');
    const driverFilter = values.codex ? 'codex' : values.agy ? 'antigravity' : undefined;
    const shared = sharedSignIns(accounts);
    const activeMap = readActiveSessionsByAccount(piHome);
    const candidates = await Promise.all(accounts.map(async (account) => {
      const base = accountUsage(account, shared.get(account.id), activeMap);
      if (driverFilter && account.driver !== driverFilter) return { account, usage: base };
      const live = !base.duplicateOf && !base.signIn
        ? await refreshAccountUsage(account, AbortSignal.timeout(6_000)).catch(() => undefined)
        : undefined;
      return {
        account,
        usage: { ...base, quota: live ?? base.quota, state: (live ? 'live' : base.quota ? 'cached' : 'unavailable') as AccountUsage['state'] },
      };
    }));
    const picked = selectAutoAccount(candidates, driverFilter);
    console.error(formatAutoPickSummary(picked));
    return openPi(picked.account, accounts, mode, extra);
  }
  let answer = await pickAccount(launcher, accounts);
  while (answer) {
    const profile = /^\d+$/.test(answer) ? accounts[Number(answer) - 1] : undefined;
    if (profile) return launcher === 'pi' ? openPi(profile, accounts, mode, extra) : openNative(profile, extra);
    if (!process.stdin.isTTY) throw new Error('Choose a number from the account list.');
    answer = await ask(`Choose 1-${accounts.length}, or press Enter to cancel: `);
  }
  return 0;
}

main(process.argv.slice(2)).then((code): void => { process.exitCode = code; }).catch((error: Error): void => {
  console.error(error.message);
  process.exitCode = 1;
});
