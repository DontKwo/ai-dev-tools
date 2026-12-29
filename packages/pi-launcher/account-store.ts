import { createHash, randomUUID } from 'node:crypto';
import { copyFileSync, existsSync, mkdirSync, readFileSync, realpathSync, renameSync, rmSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { accountIdentity, readCodexIdentity, readGoogleIdentity, resolveGoogleTokenFile, type AccountProfile } from './quota-client.ts';

export type ProviderInstance = {
  driver?: string;
  displayName?: string;
  enabled?: boolean;
  config?: {
    homePath?: string;
    shadowHomePath?: string;
    binaryPath?: string;
    authMethod?: string;
    launchArgs?: string;
    setupMode?: string;
  };
};

type T3Settings = {
  providerInstances?: Record<string, ProviderInstance>;
  [key: string]: unknown;
};

/** Compute the isolated Antigravity profile directory used by T3 and the launcher. */
export function googleProfileDirectory(home: string, id: string, env: NodeJS.ProcessEnv = process.env): string {
  const t3Root = env.T3CODE_HOME || join(home, '.t3');
  return join(t3Root, 'userdata', 'providers', 'antigravity', createHash('sha256').update(id).digest('hex'));
}

/** Return the T3 settings path backing shared Codex and Antigravity accounts. */
export function accountSettingsPath(home: string, env: NodeJS.ProcessEnv = process.env): string {
  const t3Root = env.T3CODE_HOME || join(home, '.t3');
  return join(t3Root, 'userdata', 'settings.json');
}

function splitArgs(raw?: string): string[] {
  return raw?.match(/(?:[^\s"']+|"[^"]*"|'[^']*')+/g)?.map((part) => part.replace(/^(['"])(.*)\1$/, '$2')) ?? [];
}

function readSettings(home: string, env: NodeJS.ProcessEnv = process.env): T3Settings {
  const path = accountSettingsPath(home, env);
  if (!existsSync(path)) return { providerInstances: {} };
  const parsed = JSON.parse(readFileSync(path, 'utf8').replace(/^\uFEFF/, '')) as T3Settings;
  if (!parsed || typeof parsed !== 'object') throw new Error(`Invalid account settings file: ${path}`);
  return parsed;
}

function writeSettings(home: string, settings: T3Settings, env: NodeJS.ProcessEnv = process.env): void {
  const targetFile = accountSettingsPath(home, env);
  mkdirSync(dirname(targetFile), { recursive: true });
  if (existsSync(targetFile)) {
    // Keep one reversible backup before mutating shared provider config (Ocean journaled config safety).
    copyFileSync(targetFile, `${targetFile}.bak`);
  }
  const stagedFile = `${targetFile}.${process.pid}.${Date.now()}.tmp`;
  writeFileSync(stagedFile, `${JSON.stringify(settings, null, 2)}\n`);
  renameSync(stagedFile, targetFile);
}

/** Restore T3 provider settings from the pre-edit `.bak` snapshot when present. */
export function restoreAccountSettings(home: string, env: NodeJS.ProcessEnv = process.env): boolean {
  const targetFile = accountSettingsPath(home, env);
  const backupFile = `${targetFile}.bak`;
  if (!existsSync(backupFile)) return false;
  JSON.parse(readFileSync(backupFile, 'utf8').replace(/^\uFEFF/, ''));
  copyFileSync(backupFile, targetFile);
  return true;
}

/** List enabled Codex and personal-OAuth Antigravity accounts from T3 settings. */
export function readStoredAccounts(home: string, env: NodeJS.ProcessEnv = process.env): AccountProfile[] {
  return profilesFromSettings(home, readSettings(home, env), env);
}

function profilesFromSettings(home: string, settings: T3Settings, env: NodeJS.ProcessEnv, includeDisabled: boolean = false): AccountProfile[] {
  const instances = settings.providerInstances ?? {};
  const accounts: AccountProfile[] = [];
  for (const [id, entry] of Object.entries(instances)) {
    const driver = entry?.driver;
    const config = entry?.config;
    if ((!includeDisabled && !entry?.enabled) || (driver !== 'codex' && driver !== 'antigravity') || !config?.binaryPath) continue;
    if (driver === 'antigravity' && config.authMethod !== 'oauth-personal') continue;
    const accountHome = driver === 'codex'
      ? (config.shadowHomePath ?? config.homePath ?? env.CODEX_HOME ?? join(home, '.codex'))
      : googleProfileDirectory(home, id, env);
    accounts.push({
      id,
      driver,
      name: entry.displayName?.trim() || id,
      home: accountHome,
      binary: config.binaryPath,
      args: splitArgs(config.launchArgs),
    });
  }
  return accounts;
}

/** Resolve a driver binary path from existing accounts or standard install locations. */
export function resolveDriverBinary(home: string, driver: 'codex' | 'antigravity', env: NodeJS.ProcessEnv = process.env): string {
  const existing = readStoredAccounts(home, env).find((account) => account.driver === driver)?.binary;
  if (existing && existsSync(existing)) return existing;
  if (driver === 'antigravity') {
    const localBase = env.LOCALAPPDATA ?? join(home, 'Local');
    const localAgy = join(localBase, 'agy', 'bin', 'agy.exe');
    if (existsSync(localAgy)) return localAgy;
    return 'agy';
  }
  const npmPrefix = env.npm_config_prefix ?? (env.LOCALAPPDATA ? join(dirname(env.LOCALAPPDATA), 'Roaming', 'npm') : home);
  const npmCodex = join(
    npmPrefix, 'node_modules', '@openai', 'codex', 'node_modules',
    '@openai', 'codex-win32-x64', 'vendor', 'x86_64-pc-windows-msvc', 'bin', 'codex.exe',
  );
  return existsSync(npmCodex) ? npmCodex : 'codex';
}

function nextAccountId(home: string, instances: Record<string, ProviderInstance>, driver: 'codex' | 'antigravity', env: NodeJS.ProcessEnv): string {
  const used = (id: string): boolean => !!instances[id] || (driver === 'antigravity' && existsSync(googleProfileDirectory(home, id, env)));
  if (!used(driver)) return driver;
  let index = 2;
  while (used(`${driver}-account-${index}`)) index += 1;
  return `${driver}-account-${index}`;
}

/** Prepare an isolated account ID, home directory, and T3 descriptor before sign-in completes. */
export function prepareAccountDraft(
  home: string,
  driver: 'codex' | 'antigravity',
  displayName: string,
  env: NodeJS.ProcessEnv = process.env,
): { profile: AccountProfile; instance: ProviderInstance } {
  const cleanName = displayName.trim();
  if (!cleanName) throw new Error('Account name cannot be empty.');
  const settings = readSettings(home, env);
  const instances = settings.providerInstances ?? {};
  const id = nextAccountId(home, instances, driver, env);
  const binary = resolveDriverBinary(home, driver, env);

  if (driver === 'codex') {
    const sibling = Object.values(instances).find((item) => item?.driver === 'codex');
    const shadowHome = join(home, '.codex-t3', `${id}-${randomUUID()}`);
    return {
      profile: { id, driver, name: cleanName, home: shadowHome, binary, args: splitArgs(sibling?.config?.launchArgs) },
      instance: {
        driver: 'codex',
        displayName: cleanName,
        enabled: true,
        config: {
          setupMode: 'existing',
          homePath: join(home, '.codex'),
          shadowHomePath: shadowHome,
          binaryPath: binary,
          ...(sibling?.config?.launchArgs ? { launchArgs: sibling.config.launchArgs } : {}),
        },
      },
    };
  }

  const agyRoot = googleProfileDirectory(home, id, env);
  return {
    profile: { id, driver, name: cleanName, home: agyRoot, binary, args: [] },
    instance: {
      driver: 'antigravity',
      displayName: cleanName,
      enabled: true,
      config: { binaryPath: binary, authMethod: 'oauth-personal' },
    },
  };
}

export function requireDistinctSignIn(profile: AccountProfile, accounts: readonly AccountProfile[], identity: string | undefined = accountIdentity(profile)): void {
  if (!identity) return;
  const duplicate = accounts.find((other) => other.driver === profile.driver && other.id !== profile.id && accountIdentity(other) === identity);
  if (duplicate) throw new Error(`Sign-in already used by ${duplicate.name}. Choose a different account via /accounts in plain Pi.`);
}

function installCredential(path: string, contents: string | Buffer): void {
  mkdirSync(dirname(path), { recursive: true });
  const staged = `${path}.${randomUUID()}.tmp`;
  try {
    writeFileSync(staged, contents, { mode: 0o600, flag: 'wx' });
    renameSync(staged, path);
  } finally {
    rmSync(staged, { force: true });
  }
}

/** Install a provider credential only after the isolated browser sign-in has been validated. */
export function completeAccountSignIn(home: string, profile: AccountProfile, stagedHome: string, instance?: ProviderInstance, env: NodeJS.ProcessEnv = process.env): void {
  const lock = `${accountSettingsPath(home, env)}.signin-lock`;
  mkdirSync(dirname(lock), { recursive: true });
  try { mkdirSync(lock); } catch (error) {
    if ((error as NodeJS.ErrnoException).code !== 'EEXIST') throw error;
    throw new Error('Another Pi sign-in is being saved. Finish that sign-in and retry.', { cause: error });
  }
  try {
    const settings = readSettings(home, env);
    const instances = (settings.providerInstances ??= {});
    const accounts = profilesFromSettings(home, settings, env, true);
    if (instance && instances[profile.id]) throw new Error('That account slot already exists. Retry adding the account.');
    const target = accounts.find(({ id }) => id === profile.id);
    if (!instance && (target?.home !== profile.home || target.driver !== profile.driver)) throw new Error('Account changed during sign-in. Reopen /accounts and retry.');
    const codex = profile.driver === 'codex';
    const identity = codex ? readCodexIdentity(stagedHome) && readCodexIdentity(stagedHome, 'native', 'user') : readGoogleIdentity(stagedHome);
    if (!identity) throw new Error('The sign-in could not be verified. Choose a provider account in the browser and retry.');
    requireDistinctSignIn(profile, accounts, identity);
    if (existsSync(profile.home)) {
      const actualHome = realpathSync(profile.home);
      const alias = accounts.find((other) => other.id !== profile.id && existsSync(other.home) && realpathSync(other.home) === actualHome);
      if (alias) throw new Error(`This credentials folder is also used by ${alias.name}. Add a new isolated Pi account instead.`);
    }
    const source = codex ? join(stagedHome, 'auth.json') : resolveGoogleTokenFile(stagedHome);
    if (!source) throw new Error('The verified credential is no longer available. Sign in again.');
    const path = join(profile.home, ...(codex ? ['auth.json'] : ['antigravity-acp', 'antigravity-oauth-token']));
    if (!codex && existsSync(join(dirname(path), 'antigravity-oauth-token-unified-session'))) {
      throw new Error('This account uses a unified Google sign-in. Add a new isolated Pi account instead.');
    }
    installCredential(path, readFileSync(source));
    if (instance) {
      instances[profile.id] = instance;
      try { writeSettings(home, settings, env); } catch (error) {
        rmSync(path, { force: true });
        throw error;
      }
    }
  } finally {
    rmSync(lock, { recursive: true, force: true });
  }
}

/** Copy a Pi OAuth credential after checking that it matches the linked native Codex identity. */
export function installPiCodexSignIn(directory: string, stagedHome: string, expected: string): boolean {
  if (readCodexIdentity(stagedHome, 'pi') !== expected) return false;
  const path = join(directory, 'auth.json');
  const stored = existsSync(path) ? JSON.parse(readFileSync(path, 'utf8').replace(/^\uFEFF/, '')) : {};
  const staged = JSON.parse(readFileSync(join(stagedHome, 'auth.json'), 'utf8'));
  stored['openai-codex'] = staged['openai-codex'];
  installCredential(path, `${JSON.stringify(stored, null, 2)}\n`);
  return true;
}

/** Persist a newly created account into T3 settings. */
export function saveAccountDraft(
  home: string,
  id: string,
  instance: ProviderInstance,
  env: NodeJS.ProcessEnv = process.env,
): void {
  const settings = readSettings(home, env);
  const instances = (settings.providerInstances ??= {});
  instances[id] = instance;
  writeSettings(home, settings, env);
}

/** Add a new Codex or Antigravity account directly into the persistent store. */
export function addStoredAccount(
  home: string,
  driver: 'codex' | 'antigravity',
  displayName: string,
  env: NodeJS.ProcessEnv = process.env,
): AccountProfile {
  const { profile, instance } = prepareAccountDraft(home, driver, displayName, env);
  saveAccountDraft(home, profile.id, instance, env);
  return profile;
}

/** Rename an existing account and mirror any linked Pi T3 entry display name. */
export function renameStoredAccount(
  home: string,
  id: string,
  displayName: string,
  env: NodeJS.ProcessEnv = process.env,
): AccountProfile {
  const cleanName = displayName.trim();
  if (!cleanName) throw new Error('Account name cannot be empty.');
  const settings = readSettings(home, env);
  const instances = settings.providerInstances ?? {};
  const target = instances[id];
  if (!target) throw new Error(`Account "${id}" was not found.`);
  target.displayName = cleanName;
  const linkedPi = id === 'codex' ? instances.pi : instances[`pi-${id}`];
  if (linkedPi && linkedPi.driver === 'pi') linkedPi.displayName = `Pi \u2022 ${cleanName}`;
  writeSettings(home, settings, env);
  const updated = readStoredAccounts(home, env).find((item) => item.id === id);
  if (!updated) throw new Error(`Account "${id}" is disabled or incomplete.`);
  return updated;
}

/** Remove an account entry from T3 settings while preserving on-disk session history. */
export function removeStoredAccount(home: string, id: string, env: NodeJS.ProcessEnv = process.env): boolean {
  const settings = readSettings(home, env);
  const instances = settings.providerInstances ?? {};
  if (!instances[id]) return false;
  delete instances[id];
  writeSettings(home, settings, env);
  return true;
}
