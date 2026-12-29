import { mkdirSync, mkdtempSync, readFileSync, renameSync, rmSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import type { RecoveryMode } from './quota-recovery.ts';

export const recoveryLabels: Record<RecoveryMode, string> = {
  off: 'Off',
  ask: 'Ask',
  switch: 'Choose account to switch to',
  auto: 'Automatically switch accounts',
  wait: 'Wait on this account',
  'wait-weekly': 'Wait 5 hours / ask on weekly limit',
};
export const recoveryModes = Object.keys(recoveryLabels) as RecoveryMode[];
export const resumeScopes = ['Project', 'All Projects', 'Codex', 'Claude', 'Antigravity'] as const;
export type ResumeScope = typeof resumeScopes[number];
type Preferences = { quotaRecovery?: RecoveryMode; resumeScope?: ResumeScope };

function readPreferences(directory: string): Preferences {
  try {
    return JSON.parse(readFileSync(join(directory, 'launcher-settings.json'), 'utf8').replace(/^\uFEFF/, '')) ?? {};
  } catch (error) {
    if (error instanceof SyntaxError || (error as NodeJS.ErrnoException).code === 'ENOENT') return {};
    throw error;
  }
}

export function updatePreferences(directory: string, patch: Preferences): void {
  mkdirSync(directory, { recursive: true });
  const stagingDirectory = mkdtempSync(join(directory, '.settings-'));
  const stagedSettings = join(stagingDirectory, 'launcher-settings.json');
  try {
    writeFileSync(stagedSettings, JSON.stringify({ ...readPreferences(directory), ...patch }, null, 2) + '\n');
    renameSync(stagedSettings, join(directory, 'launcher-settings.json'));
  } finally {
    rmSync(stagingDirectory, { recursive: true, force: true });
  }
}

export function readRecoveryMode(directory: string, override?: string): RecoveryMode {
  const value = override ?? readPreferences(directory).quotaRecovery;
  return recoveryModes.includes(value as RecoveryMode) ? value as RecoveryMode : 'ask';
}

export function readResumeScope(directory: string): ResumeScope {
  const scope = readPreferences(directory).resumeScope;
  return scope && resumeScopes.includes(scope) ? scope : 'All Projects';
}
