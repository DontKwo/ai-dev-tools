import { randomUUID } from 'node:crypto';
import { existsSync, mkdirSync, readdirSync, readFileSync, renameSync, rmSync, writeFileSync } from 'node:fs';
import { basename, join } from 'node:path';

export type ActiveSessionRecord = {
  pid: number;
  accountId: string;
  accountName: string;
  sessionId?: string;
  sessionFile?: string;
  title: string;
  cwd: string;
  updatedAt: number;
};

const MAX_TITLE_LENGTH = 48;

/** Return the directory holding per-PID active session descriptors. */
export function activeSessionsDir(sharedDir: string): string {
  return join(sharedDir, 'launcher-active-sessions');
}

/** Check whether a local OS process ID is currently alive. */
export function isProcessAlive(pid: number): boolean {
  if (!Number.isInteger(pid) || pid <= 0) return false;
  try {
    process.kill(pid, 0);
    return true;
  } catch (error) {
    return (error as NodeJS.ErrnoException).code === 'EPERM';
  }
}

function extractMessageText(content: unknown): string {
  if (typeof content === 'string') return content;
  if (!Array.isArray(content)) return '';
  const parts: string[] = [];
  for (const item of content) {
    if (!item || typeof item !== 'object') continue;
    const block = item as { type?: unknown; text?: unknown };
    if (block.type === 'text' && typeof block.text === 'string') parts.push(block.text);
  }
  return parts.join(' ');
}

/** Sanitize a raw prompt or session name into a compact single-line conversation title. */
export function cleanSessionTitle(raw: string, fallback: string): string {
  const userRequest = /<USER_REQUEST>([\s\S]*?)<\/USER_REQUEST>/i.exec(raw)?.[1] ?? raw;
  const cleaned = userRequest
    .replace(/<(?:environment_context|INSTRUCTIONS|turn_context)[^>]*>[\s\S]*?<\/(?:environment_context|INSTRUCTIONS|turn_context)>/gi, ' ')
    .replace(/^\/skill:[^\s]+\s*/i, '')
    .replace(/^#+\s+/gm, '')
    .replace(/\s+/g, ' ')
    .trim();
  if (!cleaned) return fallback;
  return cleaned.length <= MAX_TITLE_LENGTH ? cleaned : `${cleaned.slice(0, MAX_TITLE_LENGTH - 1).trimEnd()}\u2026`;
}

/** Derive a human-readable conversation title from session name, branch prompts, or cwd. */
export function deriveSessionTitle(options: {
  sessionName?: string;
  branch?: readonly unknown[];
  cwd?: string;
  prompt?: string;
}): string {
  const folder = options.cwd ? basename(options.cwd) || options.cwd : 'session';
  const fallback = `New session (${folder})`;
  if (options.sessionName?.trim()) return cleanSessionTitle(options.sessionName, fallback);
  if (Array.isArray(options.branch)) {
    for (const raw of options.branch) {
      if (!raw || typeof raw !== 'object') continue;
      const entry = raw as { type?: unknown; message?: { role?: unknown; content?: unknown } };
      if (entry.type !== 'message' || entry.message?.role !== 'user') continue;
      const candidate = cleanSessionTitle(extractMessageText(entry.message.content), '');
      if (candidate) return candidate;
    }
  }
  if (options.prompt?.trim()) return cleanSessionTitle(options.prompt, fallback);
  return fallback;
}

/** Atomically register or update a running Pi session for an account. */
export function registerActiveSession(sharedDir: string, record: ActiveSessionRecord): void {
  const directory = activeSessionsDir(sharedDir);
  mkdirSync(directory, { recursive: true });
  const target = join(directory, `${record.pid}.json`);
  const staged = `${target}.${randomUUID()}.tmp`;
  try {
    writeFileSync(staged, JSON.stringify(record));
    renameSync(staged, target);
  } finally {
    rmSync(staged, { force: true });
  }
}

/** Remove the active session descriptor when a Pi process shuts down. */
export function unregisterActiveSession(sharedDir: string, pid: number): void {
  rmSync(join(activeSessionsDir(sharedDir), `${pid}.json`), { force: true });
}

/** Read live active sessions grouped by account ID, pruning dead PID records. */
export function readActiveSessionsByAccount(
  sharedDir: string,
  checkAlive: (pid: number) => boolean = isProcessAlive,
): Map<string, ActiveSessionRecord[]> {
  const directory = activeSessionsDir(sharedDir);
  const grouped = new Map<string, ActiveSessionRecord[]>();
  if (!existsSync(directory)) return grouped;
  let files: string[];
  try {
    files = readdirSync(directory);
  } catch {
    return grouped;
  }
  for (const file of files) {
    if (!file.endsWith('.json')) continue;
    const fullPath = join(directory, file);
    let parsed: ActiveSessionRecord | undefined;
    try {
      parsed = JSON.parse(readFileSync(fullPath, 'utf8')) as ActiveSessionRecord;
    } catch {
      rmSync(fullPath, { force: true });
      continue;
    }
    if (!parsed || typeof parsed.pid !== 'number' || typeof parsed.accountId !== 'string' || !parsed.accountId) {
      rmSync(fullPath, { force: true });
      continue;
    }
    if (!checkAlive(parsed.pid)) {
      rmSync(fullPath, { force: true });
      continue;
    }
    const existing = grouped.get(parsed.accountId) ?? [];
    existing.push(parsed);
    grouped.set(parsed.accountId, existing);
  }
  for (const [accountId, records] of grouped) {
    records.sort((a, b) => b.updatedAt - a.updatedAt);
    const seen = new Set<string>();
    const unique: ActiveSessionRecord[] = [];
    for (const record of records) {
      const key = record.sessionId || String(record.pid);
      if (seen.has(key)) continue;
      seen.add(key);
      unique.push(record);
    }
    grouped.set(accountId, unique);
  }
  return grouped;
}

/** Format an inline "in use" summary with singular or plural conversation names. */
export function formatInUseLabel(titles: readonly string[]): string {
  if (!titles.length) return '';
  const count = titles.length > 1 ? ` (${titles.length})` : '';
  return `in use${count}: ${titles.join(', ')}`;
}
