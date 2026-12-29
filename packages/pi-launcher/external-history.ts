import { spawn } from 'node:child_process';
import { randomUUID } from 'node:crypto';
import { createReadStream } from 'node:fs';
import { link, mkdir, open, readFile, readdir, rm, stat, writeFile } from 'node:fs/promises';
import { basename, join } from 'node:path';
import { createInterface } from 'node:readline';
import { fileURLToPath } from 'node:url';

export type ExternalSource = 'Codex' | 'Claude' | 'Antigravity';
export type ExternalSession = { source: ExternalSource; id: string; title: string; cwd?: string; profile?: string; updated: number; transcript?: string };
export type ExternalTurn = { role: 'user' | 'assistant'; text: string; timestamp?: number };
export type ExternalTranscript = { turns: ExternalTurn[]; summary?: string; afterSummary?: number };
const archiveType = 'launcher-external-turn';
export const summaryType = 'launcher-external-summary';
const contextCharLimit = 12_000;

type TranscriptRow = {
  type?: string; cwd?: string; isMeta?: boolean; customTitle?: string; summary?: string; timestamp?: string;
  content?: unknown; created_at?: string;
  uuid?: string; parentUuid?: string | null; logicalParentUuid?: string | null; isSidechain?: boolean; isCompactSummary?: boolean;
  payload?: { type?: string; cwd?: string; message?: string; role?: string; content?: unknown; num_turns?: number; replacement_history?: unknown };
  message?: { role?: string; content?: unknown };
};
export const sessionId = /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;
export function historyTitle(value: string): string {
  return value.replace(/\p{Cc}/gu, ' ').replace(/\s+/g, ' ').trim().slice(0, 160);
}

function cleanText(value: string): string {
  return value.replace(/\r\n?/g, '\n').replace(/\p{Cc}/gu, (char: string): string => char === '\n' || char === '\t' ? char : '');
}

function messageText(content: unknown): string {
  if (typeof content === 'string') return cleanText(content);
  if (!Array.isArray(content)) return '';
  return content.flatMap((block) => block && /^(text|input_text|output_text)$/.test(block.type) && typeof block.text === 'string'
    ? [cleanText(block.text)] : []).join('\n');
}

function injectedPrompt(value: string): boolean {
  return /^\s*(?:<(?:environment_context|instructions|permissions instructions|app-context|local-command-caveat|local-command-stdout|command-name|system-reminder)(?:\s|>)|#*\s*AGENTS(?:\.override)?\.md instructions\b)/i.test(value);
}

function promptTitle(value: unknown): string {
  return typeof value === 'string' && !injectedPrompt(value) ? historyTitle(value) : '';
}

function parseRow(line: string): TranscriptRow | undefined {
  try {
    const row = JSON.parse(line) as TranscriptRow | null;
    return row && typeof row === 'object' ? row : undefined;
  } catch { return undefined; }
}

export async function codexHistory(home: string, profile?: string, selected?: string): Promise<ExternalSession[]> {
  const index = await readFile(join(home, 'session_index.jsonl'), 'utf8').catch(() => '');
  const names = new Map<string, { title: string; updated: number }>();
  for (const line of index.split(/\r?\n/)) {
    try {
      const row = JSON.parse(line);
      if (sessionId.test(row.id) && typeof row.thread_name === 'string') {
        names.set(row.id, { title: promptTitle(row.thread_name), updated: Date.parse(row.updated_at) || 0 });
      }
    } catch { continue; }
  }
  const matches = (name: string): boolean => !selected || name.endsWith(`-${selected}.jsonl`);
  const records = (await Promise.all(['sessions', 'archived_sessions'].map((folder) => transcriptFiles(join(home, folder), matches)))).flat();
  return await readRecent(records, async (path, updated) => {
    const id = basename(path).slice(-42, -6);
    if (!sessionId.test(id)) return;
    const [head, ...events] = await transcriptHead(path);
    const cwd = typeof head?.payload?.cwd === 'string' ? head.payload.cwd : undefined;
    const prompt = events.filter((row) => row.type === 'event_msg' && row.payload?.type === 'user_message')
      .map((row) => promptTitle(row.payload?.message)).find(Boolean)
      ?? events.filter((row) => row.type === 'response_item' && row.payload?.role === 'user')
        .map((row) => promptTitle(messageText(row.payload?.content))).find(Boolean);
    const title = names.get(id)?.title || prompt;
    return { source: 'Codex', id, cwd, profile, updated, transcript: path, title: title || (cwd ? basename(cwd) + ' conversation' : 'Untitled Codex conversation') };
  });
}

export async function claudeHistory(home: string, selected?: string): Promise<ExternalSession[]> {
  const records = await transcriptFiles(join(home, 'projects'), (name) => !selected || name === `${selected}.jsonl`, true);
  return await readRecent(records, async (path, updated) => {
    const id = basename(path, '.jsonl');
    if (!sessionId.test(id)) return;
    const events = await transcriptHead(path);
    const cwd = events.find((row) => typeof row.cwd === 'string')?.cwd;
    const first = events.filter((row) => row.type === 'user' && !row.isMeta && !row.isSidechain && row.message?.role === 'user')
      .map((row) => promptTitle(messageText(row.message?.content))).find(Boolean);
    const custom = [...events].reverse().find((row) => row.type === 'custom-title' && typeof row.customTitle === 'string');
    const summary = [...events].reverse().find((row) => row.type === 'summary' && typeof row.summary === 'string');
    const title = historyTitle(custom?.customTitle ?? summary?.summary ?? first ?? '');
    return { source: 'Claude', id, cwd, updated, transcript: path, title: title || (cwd ? basename(cwd) + ' conversation' : 'Untitled Claude conversation') };
  });
}

type AntigravityCatalog = {
  conversation_id: string; title: string; workspace_uris: string; last_modified_time: string;
  non_top_level: number; last_user_input_step_index: number;
};

async function antigravityCatalog(root: string): Promise<AntigravityCatalog[]> {
  const path = join(root, 'conversation_summaries.db');
  if (!(await stat(path).catch(() => undefined))?.isFile()) return [];
  try {
    const { DatabaseSync } = await import('node:sqlite');
    const db = new DatabaseSync(path, { readOnly: true });
    try {
      return db.prepare(`SELECT conversation_id, title, workspace_uris, last_modified_time,
        non_top_level, last_user_input_step_index FROM conversation_summaries`).all() as AntigravityCatalog[];
    } finally { db.close(); }
  } catch { return []; }
}

function antigravityCwd(value: string): string | undefined {
  try {
    const [uri] = JSON.parse(value) as string[];
    if (typeof uri === 'string') return fileURLToPath(uri);
  } catch { return undefined; }
}

function antigravityRequest(content: unknown): string {
  if (typeof content !== 'string') return '';
  return cleanText((/<USER_REQUEST>\s*([\s\S]*?)\s*<\/USER_REQUEST>/.exec(content)?.[1] ?? content).trim());
}

export async function antigravityStore(root: string, profile?: string, selected?: string): Promise<ExternalSession[]> {
  const [catalog, brain, files] = await Promise.all([
    antigravityCatalog(root), readdir(join(root, 'brain')).catch(() => []), readdir(join(root, 'conversations')).catch(() => []),
  ]);
  const metadata = new Map(catalog.map((row) => [row.conversation_id, row]));
  const databases = new Set(files.filter((name) => name.endsWith('.db')).map((name) => basename(name, '.db')));
  const ids = new Set(selected ? [selected] : [...brain, ...databases]);
  const output: ExternalSession[] = [];
  const valid = [...ids].filter((id) => sessionId.test(id) && !metadata.get(id)?.non_top_level);
  for (let offset = 0; offset < valid.length; offset += 24) {
    const page = await Promise.all(valid.slice(offset, offset + 24).map(async (id): Promise<ExternalSession | undefined> => {
      const row = metadata.get(id);
      const path = join(root, 'brain', id, '.system_generated', 'logs', 'transcript_full.jsonl');
      const file = await stat(path).catch(() => undefined);
      const transcript = file?.isFile() ? path : undefined;
      const knownUser = (row?.last_user_input_step_index ?? -1) >= 0;
      if (!transcript && (!knownUser || !databases.has(id))) return;
      const head = transcript && (!knownUser || !row?.title) ? await transcriptHead(transcript).catch(() => []) : [];
      const prompt = head.find((entry) => entry.type === 'USER_INPUT');
      if (!knownUser && !prompt) return;
      return { source: 'Antigravity', id, profile, transcript, cwd: antigravityCwd(row?.workspace_uris ?? ''),
        title: historyTitle(row?.title || antigravityRequest(prompt?.content) || 'Untitled Antigravity conversation'),
        updated: Math.max(Date.parse(row?.last_modified_time ?? '') || 0, file?.mtimeMs ?? 0) };
    }));
    output.push(...page.filter((row) => row !== undefined));
  }
  return output;
}

function externalTurn(role: unknown, text: string, time?: string): ExternalTurn | undefined {
  if ((role !== 'user' && role !== 'assistant') || !text.trim() || (role === 'user' && injectedPrompt(text))) return undefined;
  const timestamp = Date.parse(time ?? '');
  return Number.isFinite(timestamp) ? { role, text, timestamp } : { role, text };
}

function rollback(turns: ExternalTurn[], count: number): void {
  for (let index = turns.length - 1; index >= 0; index--) {
    if (turns[index].role === 'user' && --count === 0) {
      turns.length = index;
      return;
    }
  }
  turns.length = 0;
}

function codexCompaction(payload: TranscriptRow['payload']): string | undefined {
  const direct = messageText(payload?.message).trim();
  if (direct) return direct;
  if (!Array.isArray(payload?.replacement_history)) return undefined;
  for (const item of [...payload.replacement_history].reverse()) {
    if (!item || (item.type !== 'compaction' && item.type !== 'compaction_summary')) continue;
    const text = (messageText(item.summary) || messageText(item.content)).trim();
    if (text) return text;
  }
  return undefined;
}

export async function readExternalTranscript(row: ExternalSession): Promise<ExternalTranscript> {
  if (!row.transcript) throw new Error('The saved transcript is unavailable.');
  const input = createReadStream(row.transcript, { encoding: 'utf8' });
  const lines = createInterface({ input, crlfDelay: Infinity });
  const turns: ExternalTurn[] = [];
  const fallback: ExternalTurn[] = [];
  const nodes = new Map<string, { turn?: ExternalTurn; summary?: string; parent?: string | null }>();
  const compactions: { summary: string; index: number }[] = [];
  let leaf: string | undefined;
  let summary: string | undefined;
  let afterSummary: number | undefined;
  let previousKind: string | undefined;
  for await (const line of lines) {
    const record = parseRow(line);
    if (!record) continue;
    if (row.source === 'Antigravity') {
      if (record.type === 'CHECKPOINT' && typeof record.content === 'string' && record.content.trim()) {
        summary = cleanText(record.content).trim();
        afterSummary = turns.length;
      }
      const role = record.type === 'USER_INPUT' ? 'user' : record.type === 'PLANNER_RESPONSE' ? 'assistant' : undefined;
      const text = role === 'user' ? antigravityRequest(record.content) : messageText(record.content);
      const turn = externalTurn(role, text, record.created_at);
      if (turn) turns.push(turn);
      continue;
    }
    if (row.source === 'Claude') {
      if (record.isSidechain) continue;
      const text = messageText(record.message?.content);
      const compacted = record.type === 'user' && record.isCompactSummary ? text.trim() || undefined : undefined;
      if (compacted) { summary = compacted; afterSummary = fallback.length; }
      const turn = !record.isMeta && !record.isCompactSummary && record.type === record.message?.role
        ? externalTurn(record.type, text, record.timestamp) : undefined;
      if (typeof record.uuid === 'string') {
        nodes.set(record.uuid, { turn, summary: compacted, parent: record.parentUuid ?? record.logicalParentUuid });
        if (record.type === 'user' || record.type === 'assistant') leaf = record.uuid;
      }
      if (turn) fallback.push(turn);
      continue;
    }
    const { payload, timestamp } = record;
    if (record.type === 'compacted') {
      const text = codexCompaction(payload);
      if (text) compactions.push({ summary: text, index: turns.length });
      previousKind = undefined;
      continue;
    }
    if (record.type === 'event_msg' && payload?.type === 'thread_rolled_back') {
      const count = payload.num_turns;
      if (typeof count === 'number' && Number.isSafeInteger(count) && count > 0) {
        rollback(turns, count);
        while ((compactions.at(-1)?.index ?? 0) > turns.length) compactions.pop();
        previousKind = undefined;
      }
      continue;
    }
    const fromEvent = record.type === 'event_msg';
    const role = fromEvent ? payload?.type === 'user_message' ? 'user' : payload?.type === 'agent_message' ? 'assistant' : undefined : payload?.role;
    if (!fromEvent && record.type !== 'response_item') continue;
    const turn = externalTurn(role, messageText(fromEvent ? payload?.message : payload?.content), timestamp);
    if (!turn) continue;
    const previous = turns.at(-1);
    if (previousKind && previousKind !== record.type && previous?.role === turn.role && previous.text.trim() === turn.text.trim()) {
      previousKind = undefined;
      continue;
    }
    turns.push(turn);
    previousKind = record.type;
  }
  if (row.source === 'Antigravity') return { turns, summary, afterSummary };
  if (row.source === 'Codex') return { turns, summary: compactions.at(-1)?.summary, afterSummary: compactions.at(-1)?.index };
  if (!leaf) return { turns: fallback, summary, afterSummary };
  summary = undefined;
  afterSummary = undefined;
  while (leaf) {
    const current = nodes.get(leaf);
    if (!current) break;
    nodes.delete(leaf);
    if (summary === undefined && current.summary) { summary = current.summary; afterSummary = turns.length; }
    if (current.turn) turns.push(current.turn);
    leaf = current.parent ?? undefined;
  }
  return { turns: turns.reverse(), summary, afterSummary: afterSummary === undefined ? undefined : turns.length - afterSummary };
}

export function externalSessionPath(directory: string, row: ExternalSession): string {
  if (!sessionId.test(row.id)) throw new Error('Invalid external session ID.');
  return join(directory, `import-${row.source.toLowerCase()}-${row.id.toLowerCase()}-${Math.trunc(row.updated)}.jsonl`);
}

export function archivedExternalTurns(entries: readonly unknown[]): ExternalTurn[] {
  return entries.flatMap((entry) => {
    const stored = entry as { type?: string; customType?: string; data?: ExternalTurn } | null;
    if (stored?.type !== 'custom' || stored.customType !== archiveType || !stored.data) return [];
    return [stored.data];
  });
}

export function historyExcerpt(turns: readonly ExternalTurn[], range: string): string {
  const match = /^([1-9]\d*)(?:-([1-9]\d*))?$/.exec(range);
  const first = Number(match?.[1]);
  const last = Number(match?.[2] ?? match?.[1]);
  if (!match || last < first || last > turns.length) throw new Error(`Use a message number or range from 1 to ${turns.length}.`);
  const lines = ['Archived conversation excerpt (quoted background):'];
  let size = lines[0].length;
  for (let index = first - 1; index < last; index++) {
    const turn = turns[index];
    const line = `\n[${index + 1} ${turn.role}]\n${turn.text}`;
    size += line.length;
    if (size > contextCharLimit) throw new Error('Excerpt is too large. Choose a smaller range or copy a passage from /history.');
    lines.push(line);
  }
  return `${lines.join('\n')}\n\nQuestion: `;
}

function clip(text: string, limit: number): string {
  if (text.length <= limit) return text;
  const marker = '\n[Omitted to fit context]\n';
  const half = Math.floor((limit - marker.length) / 2);
  return `${text.slice(0, half)}${marker}${text.slice(-half)}`;
}

export function continuationContext(transcript: ExternalTranscript, summaryLabel: string = 'Saved compaction summary (background):'): string {
  const { summary, turns, afterSummary } = transcript;
  const prompts = turns.slice(summary ? afterSummary ?? turns.length : 0).filter((turn) => turn.role === 'user');
  const lastReply = summary ? undefined : turns.findLast((turn) => turn.role === 'assistant')?.text;
  const sections = summary
    ? [...(summaryLabel ? [summaryLabel] : []), clip(summary, prompts.length ? 7500 : 11_800)]
    : ['No readable compaction summary. Selected local messages (background):'];
  const reply = lastReply ? ['Last assistant reply:', clip(lastReply, 2000)] : [];
  if (prompts.length) {
    const heading = summary ? 'User prompts after the summary:' : 'Recent user prompts:';
    const kept: string[] = [];
    let remaining = contextCharLimit - [...sections, ...reply].join('\n\n').length - heading.length - 96;
    for (let index = prompts.length - 1; index >= 0 && remaining >= 256 && (summary || kept.length < 6); index--) {
      const prompt = clip(prompts[index].text, Math.min(remaining - 4, 3000));
      kept.push(prompt);
      remaining -= prompt.length + 2;
    }
    sections.push(heading);
    if (kept.length < prompts.length) sections.push(`[${prompts.length - kept.length} earlier prompts omitted]`);
    sections.push(...kept.reverse());
  }
  return [...sections, ...reply].join('\n\n');
}

export async function saveExternalSession(
  directory: string,
  row: ExternalSession,
  cwd: string,
  transcript: ExternalTranscript,
  originAccountName?: string,
): Promise<string> {
  const { turns, summary } = transcript;
  if (!turns.length && !summary) throw new Error('The conversation has no supported text history.');
  const file = externalSessionPath(directory, row);
  const timestamp = new Date(row.updated || Date.now()).toISOString();
  const entries: object[] = [{ type: 'session', version: 3, id: basename(file, '.jsonl'), timestamp, cwd }];
  let parentId: string | null = null;
  function append(entry: object, time: string = timestamp): void {
    const id = randomUUID();
    entries.push({ ...entry, id, parentId, timestamp: time });
    parentId = id;
  }
  const driver = row.source === 'Codex' ? 'codex' : row.source === 'Antigravity' ? 'antigravity' : undefined;
  for (const turn of turns) {
    const time = turn.timestamp === undefined ? timestamp : new Date(turn.timestamp).toISOString();
    append({ type: 'custom', customType: archiveType, data: turn }, time);
  }
  append({
    type: 'custom_message',
    customType: summaryType,
    content: continuationContext(transcript),
    display: true,
    details: { source: row.source, driver, accountId: row.profile, accountName: originAccountName },
  });
  append({ type: 'session_info', name: `[${row.source}] ${row.title}` });
  await mkdir(directory, { recursive: true });
  const staged = `${file}.${randomUUID()}.tmp`;
  try {
    await writeFile(staged, entries.map((entry) => JSON.stringify(entry)).join('\n') + '\n', { flag: 'wx', mode: 0o600 });
    await link(staged, file);
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code !== 'EEXIST') throw error;
  } finally {
    await rm(staged, { force: true });
  }
  return file;
}

type AcpReply = { result?: unknown; error?: { message?: string } };
type AcpRequest = (method: string, params: object) => Promise<unknown>;
type AcpUpdate = { sessionId?: string; update?: { sessionUpdate?: string; content?: { type?: string; text?: string } } };

async function antigravityAcp<T>(
  binary: string, args: readonly string[], env: NodeJS.ProcessEnv,
  operation: (request: AcpRequest) => Promise<T>, onUpdate?: (update: AcpUpdate) => void,
): Promise<T> {
  const child = spawn(binary, args, { env, stdio: ['pipe', 'pipe', 'ignore'], windowsHide: true });
  const closed = new Promise<void>((finish): void => { child.once('close', finish); });
  const lines = createInterface({ input: child.stdout, crlfDelay: Infinity });
  const pending = new Map<number, (reply: AcpReply) => void>();
  let nextId = 0;
  let timer: NodeJS.Timeout | undefined;
  try {
    return await new Promise<T>((finish, fail): void => {
      function exited(): void { fail(new Error('Antigravity ACP exited before completing the request.')); }
      child.once('error', fail);
      child.once('close', exited);
      child.stdin.on('error', fail);
      child.stdout.on('error', fail);
      timer = setTimeout(() => fail(new Error('Antigravity did not respond in time.')), 20_000);
      lines.on('line', (line: string): void => {
        let frame: AcpReply & { id?: number; method?: string; params?: AcpUpdate };
        try { frame = JSON.parse(line); } catch { return; }
        if (!frame) return;
        if (frame.method === 'session/update' && frame.params) onUpdate?.(frame.params);
        else if (typeof frame.id === 'number' && !frame.method) {
          pending.get(frame.id)?.(frame);
          pending.delete(frame.id);
        }
      });
      const request: AcpRequest = (method, params) => new Promise((resolve, reject): void => {
        const id = ++nextId;
        pending.set(id, ({ result, error }): void => {
          if (error) reject(new Error(error.message || `Antigravity rejected ${method}.`));
          else resolve(result);
        });
        child.stdin.write(JSON.stringify({ jsonrpc: '2.0', id, method, params }) + '\n');
      });
      void request('initialize', { protocolVersion: 1, clientCapabilities: {} }).then(() => operation(request)).then(finish, fail);
    });
  } finally {
    clearTimeout(timer);
    lines.close();
    child.kill();
    await closed;
  }
}

export function antigravityHistory(binary: string, args: readonly string[], env: NodeJS.ProcessEnv, profile?: string): Promise<ExternalSession[]> {
  return antigravityAcp(binary, args, env, async (request): Promise<ExternalSession[]> => {
    const sessions: ExternalSession[] = [];
    const cursors = new Set<string>();
    let cursor: string | undefined;
    do {
      const page = await request('session/list', cursor ? { cursor } : {}) as {
        sessions?: { sessionId?: string; cwd?: string; title?: string; updatedAt?: string }[]; nextCursor?: string;
      } | undefined;
      for (const row of page?.sessions ?? []) {
        if (typeof row.sessionId !== 'string' || !sessionId.test(row.sessionId)) continue;
        sessions.push({ source: 'Antigravity', profile, id: row.sessionId, cwd: row.cwd,
          title: historyTitle(row.title ?? '') || 'Untitled Antigravity conversation', updated: Date.parse(row.updatedAt ?? '') || 0 });
      }
      cursor = page?.nextCursor;
      if (!cursor || cursors.has(cursor)) break;
      cursors.add(cursor);
    } while (cursor);
    return sessions;
  });
}

export function readAntigravityTranscript(
  binary: string, args: readonly string[], env: NodeJS.ProcessEnv, row: ExternalSession, cwd: string,
): Promise<ExternalTranscript> {
  const turns: ExternalTurn[] = [];
  return antigravityAcp(binary, args, env, async (request): Promise<void> => {
    await request('session/load', { sessionId: row.id, cwd, mcpServers: [] });
  }, ({ sessionId: id, update }): void => {
    if (id !== row.id || update?.content?.type !== 'text' || typeof update.content.text !== 'string') return;
    const role = update.sessionUpdate === 'user_message_chunk' ? 'user' : update.sessionUpdate === 'agent_message_chunk' ? 'assistant' : undefined;
    if (!role) return;
    const text = cleanText(update.content.text);
    const previous = turns.at(-1);
    if (previous?.role === role) previous.text += text;
    else turns.push({ role, text });
  }).then(() => ({ turns: turns.filter((turn) => turn.text.trim()) }));
}

async function transcriptFiles(directory: string, include: (name: string) => boolean, claude: boolean = false): Promise<string[]> {
  const files = await readdir(directory, { recursive: true, withFileTypes: true }).catch(() => []);
  return files.filter((entry) => entry.isFile() && entry.name.endsWith('.jsonl') && include(entry.name)
    && (!claude || !/[\\/](subagents|tool-results)(?:[\\/]|$)/.test(entry.parentPath)))
    .map((entry) => join(entry.parentPath, entry.name));
}

async function readRecent(
  paths: string[],
  read: (path: string, updated: number) => Promise<ExternalSession | undefined>,
): Promise<ExternalSession[]> {
  const files = await Promise.all(paths.map(async (path) => ({ path, updated: (await stat(path).catch(() => undefined))?.mtimeMs ?? 0 })));
  const ordered = files.filter(({ updated }) => updated > 0).sort((a, b) => b.updated - a.updated);
  const output: ExternalSession[] = [];
  for (let offset = 0; offset < ordered.length; offset += 24) {
    const page = await Promise.all(ordered.slice(offset, offset + 24).map(({ path, updated }) => read(path, updated).catch(() => undefined)));
    output.push(...page.filter((row) => row !== undefined));
  }
  return output;
}

async function transcriptHead(path: string): Promise<TranscriptRow[]> {
  const fd = await open(path, 'r');
  try {
    const buffer = Buffer.alloc(192 * 1024);
    const { bytesRead } = await fd.read(buffer, 0, buffer.length, 0);
    return buffer.toString('utf8', 0, bytesRead).split(/\r?\n/).map(parseRow).filter((row) => row !== undefined);
  } finally { await fd.close(); }
}

