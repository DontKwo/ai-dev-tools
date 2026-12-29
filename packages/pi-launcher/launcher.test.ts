import assert from 'node:assert/strict';
import { mkdirSync, mkdtempSync, readFileSync, realpathSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { DatabaseSync } from 'node:sqlite';
import { test, type TestContext } from 'node:test';
import { pathToFileURL } from 'node:url';
import stringWidth from 'string-width';
import { renderUsageTable } from './usage-menu.ts';
import { classifyQuotaError, recoverPi, type Recovery } from './quota-recovery.ts';
import { sharePiSessions } from './pi-sessions.ts';
import { readRecoveryMode, readResumeScope, updatePreferences } from './launcher-preferences.ts';
import { archivedExternalTurns, antigravityHistory, antigravityStore, claudeHistory, codexHistory, continuationContext, historyExcerpt, readAntigravityTranscript, readExternalTranscript, saveExternalSession } from './external-history.ts';

test('usage columns stay aligned for mixed labels, percentages, and missing windows', () => {
  const rows = [
    { number: 1, name: '36005 Codex', group: 'Codex (ready)', fiveHour: 0, weekly: 100 },
    { number: 2, name: '模型 \u{1f469}\u200d\u{1f4bb}', group: 'Gemini', fiveHour: 9, weekly: 73 },
    { group: 'Claude and GPT models', fiveHour: 99 },
  ];
  for (const width of [36, 48, 80, 120]) {
    const [heading, first, second, extra] = renderUsageTable(rows, width).split('\n');
    const position = (line: string, column: string): number => stringWidth(line.split(column)[0]);
    assert.equal(position(first, '['), position(second, '['));
    assert.equal(position(first, '%'), position(second, '%'));
    assert.equal(stringWidth(first.slice(0, first.lastIndexOf('Code'))), position(second, 'Gemi'));
    assert.equal(position(extra, '['), position(second, '['));
    assert.match(heading, /(?:5h|5-hour).*Weekly/);
    assert.match(first, /\[░{3,6}\]\s+0%.*\[█{3,6}\]\s+100%/u);
    assert.match(extra, /\[·{3,6}\]\s+n\/a/u);
    assert.ok([heading, first, second, extra].every((line) => stringWidth(line) <= width));
    const windows = renderUsageTable(rows, width, true);
    assert.match(windows, /\[[#-]{3,6}\]\s+\d+%/);
    assert.doesNotMatch(windows, /[█░·]/u);
  }
  for (const row of renderUsageTable(rows, 30, true).split('\n')) assert.ok(stringWidth(row) <= 30);
});

test('shared preferences keep independent settings and respect a launch override', () => {
  const directory = mkdtempSync(join(tmpdir(), 'pi-preferences-test-'));
  try {
    assert.equal(readRecoveryMode(directory), 'ask');
    assert.equal(readResumeScope(directory), 'All Projects');
    updatePreferences(directory, { quotaRecovery: 'wait' });
    updatePreferences(directory, { resumeScope: 'Claude' });
    assert.equal(readRecoveryMode(directory, 'off'), 'off');
    assert.equal(readRecoveryMode(directory), 'wait');
    assert.equal(readResumeScope(directory), 'Claude');
  } finally {
    rmSync(directory, { recursive: true, force: true });
  }
});

test('external history uses the human request when an index title contains agent instructions', async () => {
  const directory = mkdtempSync(join(tmpdir(), 'pi-history-test-'));
  const id = 'afd468ab-f932-4bf5-9f47-3812a18dcac5';
  const instructions = '# AGENTS.md instructions\n<INSTRUCTIONS>Scoped rules';
  try {
    mkdirSync(join(directory, 'sessions'));
    writeFileSync(join(directory, 'session_index.jsonl'), JSON.stringify({ id, thread_name: instructions }));
    const messages = [
      { type: 'session_meta', payload: { id, cwd: directory } },
      { type: 'response_item', payload: { role: 'user', content: [{ type: 'input_text', text: instructions }] } },
      { type: 'response_item', payload: { role: 'user', content: [{ type: 'input_text', text: 'Repair the retry policy' }] } },
    ];
    writeFileSync(join(directory, 'sessions', `rollout-${id}.jsonl`), messages.map((row) => JSON.stringify(row)).join('\n'));
    const [session] = await codexHistory(directory, 'account');
    assert.equal(session.title, 'Repair the retry policy');
    assert.equal(session.cwd, directory);
    assert.equal(session.profile, 'account');
  } finally {
    rmSync(directory, { recursive: true, force: true });
  }
});

test('imports Codex and Claude text from the active branch without rewriting the source or saved Pi session', async (t: TestContext): Promise<void> => {
  const directory = mkdtempSync(join(tmpdir(), 'pi-import-test-'));
  t.after(() => rmSync(directory, { recursive: true, force: true }));
  const id = 'afd468ab-f932-4bf5-9f47-3812a18dcac5';
  const cwd = join(directory, 'workspace');
  mkdirSync(cwd);
  const codex = join(directory, 'sessions', `rollout-${id}.jsonl`);
  const claude = join(directory, 'projects', 'workspace', `${id}.jsonl`);
  function jsonl(path: string, rows: object[]): string {
    mkdirSync(join(path, '..'), { recursive: true });
    const text = rows.map((row) => JSON.stringify(row)).join('\n');
    writeFileSync(path, text);
    return text;
  }
  const codexSource = jsonl(codex, [
    { type: 'session_meta', payload: { id, cwd } },
    { type: 'response_item', payload: { role: 'user', content: [{ type: 'input_text', text: '<environment_context>Skip this</environment_context>' }] } },
    { type: 'response_item', payload: { role: 'user', content: [{ type: 'input_text', text: 'Fix it.' }] } },
    { type: 'event_msg', payload: { type: 'user_message', message: 'Fix it.' } },
    { type: 'response_item', payload: { role: 'assistant', content: [{ type: 'output_text', text: 'Fixed.' }] } },
    { type: 'compacted', payload: { message: 'Stale summary' } },
    { type: 'compacted', payload: { message: 'Current summary' } },
    { type: 'response_item', payload: { role: 'user', content: [{ type: 'input_text', text: 'Rolled back' }] } },
    { type: 'compacted', payload: { message: 'Rolled-back summary' } },
    { type: 'event_msg', payload: { type: 'thread_rolled_back', num_turns: 1 } },
    { type: 'compacted', payload: { message: '', replacement_history: [{ type: 'compaction', encrypted_content: 'unreadable' },
      { type: 'message', role: 'user', content: [{ type: 'input_text', text: 'Raw retained text' }] }] } },
    { type: 'event_msg', payload: { type: 'user_message', message: 'Fix the remaining Codex issue.' } },
  ]);
  function message(role: string, uuid: string, parentUuid: string | null, content: unknown, isSidechain: boolean = false): object {
    return { type: role, uuid, parentUuid, cwd, message: { role, content }, isSidechain };
  }
  const claudeSource = jsonl(claude, [
    message('user', 'command', null, '<command-name>/model</command-name>'),
    message('user', 'user', 'command', [{ type: 'text', text: 'Fix it.' }]),
    message('assistant', 'old', 'user', 'Abandoned branch'),
    { ...message('user', 'abandoned-summary', 'old', 'Abandoned summary'), isCompactSummary: true },
    { ...message('user', 'summary1', 'user', 'Stale summary'), isCompactSummary: true },
    message('assistant', 'live', 'summary1', [{ type: 'thinking', thinking: 'Private' }, { type: 'text', text: 'Fixed.' }]),
    { type: 'system', subtype: 'compact_boundary', uuid: 'boundary', parentUuid: null, logicalParentUuid: 'live' },
    { ...message('user', 'summary2', 'boundary', 'Current summary'), isCompactSummary: true },
    message('user', 'result', 'summary2', [{ type: 'tool_result', content: 'Do not replay' }]),
    message('user', 'latest', 'result', 'Fix the remaining Claude issue.'),
    message('assistant', 'side', 'latest', 'Sidechain', true),
  ]);
  const records = [...await codexHistory(directory, undefined, id), ...await claudeHistory(directory, id)];
  assert.deepEqual(records.map((row) => row.title), ['Fix it.', 'Fix it.']);
  for (const [index, row] of records.entries()) {
    const transcript = await readExternalTranscript(row);
    const newest = `Fix the remaining ${row.source} issue.`;
    assert.deepEqual(transcript.turns.map(({ role, text }) => [role, text]), [['user', 'Fix it.'], ['assistant', 'Fixed.'], ['user', newest]]);
    assert.equal(transcript.summary, 'Current summary');
    const path = await saveExternalSession(directory, row, cwd, transcript);
    const entries = readFileSync(path, 'utf8').trim().split('\n').map((line) => JSON.parse(line));
    assert.deepEqual(entries.map((entry) => entry.type), ['session', 'custom', 'custom', 'custom', 'custom_message', 'session_info']);
    assert.equal(entries[0].cwd, cwd);
    assert.equal(entries[2].parentId, entries[1].id);
    assert.equal(entries[2].data.text, 'Fixed.');
    assert.match(entries[4].content, /Current summary/);
    assert.ok(entries[4].content.includes(newest));
    assert.doesNotMatch(entries[4].content, /Fix it\.|Fixed\.|Rolled.back|Stale summary|Abandoned|Do not replay|Raw retained text/);
    assert.deepEqual(archivedExternalTurns(entries), transcript.turns);
    assert.equal(await saveExternalSession(directory, row, cwd, { turns: [{ role: 'user', text: 'New source text' }] }), path);
    assert.equal(readFileSync(path, 'utf8').includes('New source text'), false);
    assert.equal(readFileSync(index === 0 ? codex : claude, 'utf8'), index === 0 ? codexSource : claudeSource);
  }
  rmSync(codex);
  await assert.rejects(readExternalTranscript(records[0]), /ENOENT/);
});

test('Antigravity discovers transcripts with or without a catalog and seeds the latest checkpoint only', async (t: TestContext): Promise<void> => {
  const root = mkdtempSync(join(tmpdir(), 'pi-agy-local-test-'));
  t.after(() => rmSync(root, { recursive: true, force: true }));
  const id = 'afd468ab-f932-4bf5-9f47-3812a18dcac5';
  const transcript = join(root, 'brain', id, '.system_generated', 'logs', 'transcript_full.jsonl');
  mkdirSync(join(transcript, '..'), { recursive: true });
  writeFileSync(transcript, [
    { type: 'USER_INPUT', content: '<USER_REQUEST>First request</USER_REQUEST>' },
    { type: 'CHECKPOINT', content: 'Old checkpoint' },
    { type: 'USER_INPUT', content: 'Superseded prompt' },
    { type: 'CHECKPOINT', content: 'Latest checkpoint' },
    { type: 'ERROR_MESSAGE', content: 'Quota exhausted' },
    { type: 'USER_INPUT', content: '<USER_REQUEST>Latest prompt</USER_REQUEST>Platform metadata' },
    { type: 'PLANNER_RESPONSE', content: 'Do not include this response' },
  ].map((record) => JSON.stringify(record)).join('\n'));
  const [row] = await antigravityStore(root, 'work');
  assert.equal(row.id, id);
  assert.equal(row.title, 'First request');
  assert.equal(row.profile, 'work');
  const path = await saveExternalSession(root, row, root, await readExternalTranscript(row));
  const content = readFileSync(path, 'utf8').split('\n').map((line) => line && JSON.parse(line)).find((entry) => entry.type === 'custom_message').content;
  assert.match(content, /Latest checkpoint[\s\S]*Latest prompt/);
  assert.doesNotMatch(content, /Old checkpoint|First request|Superseded prompt|metadata|Quota exhausted|Do not include/);
});

test('Antigravity uses the local catalog for titles and workspaces and skips detached metadata', async (t: TestContext): Promise<void> => {
  const root = mkdtempSync(join(tmpdir(), 'pi-agy-index-test-'));
  t.after(() => rmSync(root, { recursive: true, force: true }));
  const id = '11111111-1111-4111-8111-111111111111';
  const child = '22222222-2222-4222-8222-222222222222';
  const detached = '33333333-3333-4333-8333-333333333333';
  const db = new DatabaseSync(join(root, 'conversation_summaries.db'));
  try {
    db.exec(`CREATE TABLE conversation_summaries (conversation_id TEXT, title TEXT, workspace_uris TEXT,
      last_modified_time TEXT, non_top_level INTEGER, last_user_input_step_index INTEGER)`);
    const insert = db.prepare('INSERT INTO conversation_summaries VALUES (?, ?, ?, ?, ?, 1)');
    for (const [entry, nested] of [[id, 0], [child, 1], [detached, 0]] as const) {
      insert.run(entry, 'Saved conversation', JSON.stringify([pathToFileURL(root).href]), '2026-01-01T00:00:00Z', nested);
    }
  } finally { db.close(); }
  mkdirSync(join(root, 'conversations'));
  for (const backed of [id, child]) writeFileSync(join(root, 'conversations', `${backed}.db`), 'fixture');
  const rows = await antigravityStore(root);
  assert.deepEqual(rows.map(({ id: entry, title, cwd, transcript }) => [entry, title, cwd, transcript]), [[id, 'Saved conversation', root, undefined]]);
  await assert.rejects(readExternalTranscript(rows[0]), /transcript is unavailable/);
});

test('continuation keeps the newest prompt under its cap with and without a summary', (): void => {
  const turns = [
    { role: 'user' as const, text: 'BEFORE-CHECKPOINT' },
    ...Array.from({ length: 10 }, (): { role: 'user'; text: string } => ({ role: 'user', text: '中'.repeat(5000) })),
    { role: 'user' as const, text: `NEWEST-START ${'\u{1f600}'.repeat(10_000)} NEWEST-END` },
    { role: 'assistant' as const, text: 'LAST-ASSISTANT-REPLY' },
  ];
  for (const summary of [undefined, `SUMMARY-START ${'z'.repeat(100_000)} SUMMARY-END`]) {
    const packet = continuationContext({ turns, summary, afterSummary: 1 });
    assert.ok(packet.length <= 12_000);
    assert.match(packet, /NEWEST-START[\s\S]*NEWEST-END/);
    assert.doesNotMatch(packet, /BEFORE-CHECKPOINT/);
    if (summary) {
      assert.match(packet, /SUMMARY-START[\s\S]*SUMMARY-END/);
      assert.doesNotMatch(packet, /LAST-ASSISTANT-REPLY/);
    } else {
      assert.match(packet, /LAST-ASSISTANT-REPLY/);
    }
  }
});

const acpFixture = `
function send(data: object): void { process.stdout.write(JSON.stringify({ jsonrpc: '2.0', ...data }) + '\\n'); }
async function* lines(): AsyncGenerator<string> {
  let partial = '';
  for await (const chunk of process.stdin.setEncoding('utf8')) {
    const parts = (partial + chunk).split('\\n');
    partial = parts.pop() ?? '';
    yield* parts;
  }
}
const savedId = process.argv[2];
for await (const line of lines()) {
  const { id, method, params } = JSON.parse(line);
  if (method === 'initialize') send({ id, result: { protocolVersion: 1 } });
  else if (method === 'session/list') {
    if (!params.cursor) send({ id, result: { sessions: [], nextCursor: 'page2' } });
    else if (params.cursor === 'page2') send({ id, result: { sessions: [{
      sessionId: savedId, title: 'Resume from Antigravity', cwd: process.cwd(), updatedAt: '2026-01-01T00:00:00Z',
    }] } });
  } else if (method === 'session/load' && params.sessionId === savedId) {
    for (const [sessionId, sessionUpdate, text] of [
      ['other', 'agent_message_chunk', 'skip'], [savedId, 'user_message_chunk', 'Fix it.'],
      [savedId, 'agent_message_chunk', 'Fi'], [savedId, 'agent_thought_chunk', 'skip'],
      [savedId, 'agent_message_chunk', 'xed.'],
    ]) send({ method: 'session/update', params: { sessionId, update: { sessionUpdate, content: { type: 'text', text } } } });
    send({ id, result: {} });
  } else send({ id, error: { code: -32602, message: 'Conversation not found' } });
}
`;

test('Antigravity paginates saved sessions and imports only text chunks from the selected replay', async (t: TestContext): Promise<void> => {
  const directory = mkdtempSync(join(tmpdir(), 'pi-acp-test-'));
  t.after(() => rmSync(directory, { recursive: true, force: true }));
  const id = 'afd468ab-f932-4bf5-9f47-3812a18dcac5';
  const worker = join(directory, 'acp.mts');
  writeFileSync(worker, acpFixture);
  const args = [process.execPath, [worker, id], process.env] as const;
  const [row] = await antigravityHistory(...args, 'work');
  assert.equal(row.id, id);
  assert.equal(row.title, 'Resume from Antigravity');
  assert.equal(row.profile, 'work');
  assert.equal(row.cwd, process.cwd());
  const replay = await readAntigravityTranscript(...args, row, directory);
  assert.deepEqual(replay, { turns: [{ role: 'user', text: 'Fix it.' }, { role: 'assistant', text: 'Fixed.' }] });
  const path = await saveExternalSession(directory, row, directory, replay);
  const entries = readFileSync(path, 'utf8').trim().split('\n').map((line) => JSON.parse(line));
  assert.deepEqual(entries.map((entry) => entry.type), ['session', 'custom', 'custom', 'custom_message', 'session_info']);
  assert.match(entries[3].content, /Fix it\.[\s\S]*Fixed\./);
  assert.deepEqual(archivedExternalTurns(entries), replay.turns);
  await assert.rejects(readAntigravityTranscript(...args, { ...row, id: '00000000-0000-0000-0000-000000000000' }, directory), /Conversation not found/);
});

test('explicit history excerpts include only the requested turn range and enforce a size limit', (): void => {
  const turns = [{ role: 'user' as const, text: 'first' }, { role: 'assistant' as const, text: 'second' }, { role: 'user' as const, text: 'third' }];
  assert.match(historyExcerpt(turns, '2-3'), /second[\s\S]*third/);
  assert.doesNotMatch(historyExcerpt(turns, '2-3'), /first/);
  for (const value of ['', '0', '2-1', '1-4', '1.5', 'all']) assert.throws(() => historyExcerpt(turns, value), /message number/);
  assert.throws(() => historyExcerpt([{ role: 'user', text: 'a'.repeat(20_000) }], '1'), /too large/);
});

test('separates account quotas, ambiguous 429s, and context limits', () => {
  const now = Date.parse('2026-12-25T18:00:00Z');
  assert.deepEqual(classifyQuotaError('You have hit your ChatGPT usage limit. Try again in ~5 min.', now), {
    kind: 'quota', resetAt: now + 300_000,
  });
  assert.equal(classifyQuotaError('Antigravity quota exceeded: 429 RESOURCE_EXHAUSTED (rate limit or entitlement)')?.kind, 'check');
  assert.equal(classifyQuotaError('input token count exceeds the maximum number of tokens allowed'), undefined);
  assert.equal(classifyQuotaError('HTTP 500, disconnected'), undefined);
});

test('sharing imports existing sessions without overwriting the main history', () => {
  const home = mkdtempSync(join(tmpdir(), 'pi-sharing-test-'));
  const agent = join(home, 'agent');
  const account = join(home, 'account');
  const primary = join(agent, 'sessions', 'project');
  const legacy = join(account, 'sessions', 'project');
  try {
    mkdirSync(primary, { recursive: true });
    mkdirSync(legacy, { recursive: true });
    writeFileSync(join(primary, 'existing.jsonl'), 'current');
    writeFileSync(join(legacy, 'existing.jsonl'), 'old');
    writeFileSync(join(legacy, 'legacy.jsonl'), 'legacy');
    sharePiSessions(agent, account);
    sharePiSessions(agent, account);
    assert.equal(realpathSync(legacy), realpathSync(primary));
    assert.equal(readFileSync(join(primary, 'existing.jsonl'), 'utf8'), 'current');
    assert.equal(readFileSync(join(primary, 'legacy.jsonl'), 'utf8'), 'legacy');
  } finally {
    rmSync(home, { recursive: true, force: true });
  }
});

const cutoff: Recovery = {
  kind: 'quota', sessionFile: 'work.jsonl', task: 'unanswered-user-entry', provider: 'openai-codex', model: 'test-model',
};

test('auto rotates to accounts with quota, then waits and resumes the same file', async () => {
  const accounts = ['first', 'second', 'third'];
  const launches: string[] = [];
  const sleeps: number[] = [];
  let now = 1000;
  const result = await recoverPi('auto', accounts, 'first', {
    launch: async (account, interrupted) => {
      launches.push(account);
      if (interrupted) assert.equal(interrupted.sessionFile, cutoff.sessionFile);
      return launches.length < 3 ? { code: 1, recovery: cutoff } : { code: 0 };
    },
    available: async (account) => account === 'second' || (account === 'first' && now > 1000),
    choose: async () => assert.fail('auto must not prompt'),
    windows: async () => ({ fiveHour: now > 1000 ? 0 : 100, fiveHourResetAt: 2000, weekly: 30 }),
    wait: async (delay) => { sleeps.push(delay); now += delay; },
    now: () => now,
    status: () => {},
  });
  assert.equal(result, 0);
  assert.deepEqual(launches, ['first', 'second', 'second']);
  assert.equal(sleeps.length, 1);
});

test('ask can stop and an unconfirmed entitlement error does not rotate automatically', async () => {
  for (const mode of ['ask', 'auto'] as const) {
    let launches = 0;
    let prompts = 0;
    const result = await recoverPi(mode, ['first', 'second'], 'first', {
      launch: async () => { launches++; return { code: 1, recovery: { ...cutoff, kind: 'check' } }; },
      available: async () => true,
      choose: async () => { prompts++; return undefined; },
      windows: async () => ({ fiveHour: 15, weekly: 30 }),
      wait: async () => assert.fail('must not wait'),
      now: () => 1000,
      status: () => {},
    });
    assert.equal(result, 1);
    assert.equal(launches, 1);
    assert.equal(prompts, Number(mode === 'ask'));
  }
});

test('wait-weekly stays on account for five-hour cutoff and switches after weekly exhaustion', async () => {
  const launches: string[] = [];
  const code = await recoverPi('wait-weekly', ['first', 'second'], 'first', {
    launch: async (account) => {
      launches.push(account);
      return launches.length === 1 ? { code: 1, recovery: cutoff } : { code: 0 };
    },
    available: async () => true,
    choose: async (account, candidates) => {
      assert.equal(account, 'first');
      assert.deepEqual(candidates, ['second']);
      return { action: 'switch', account: candidates[0] };
    },
    windows: async (account) => account === 'first' ? { fiveHour: 100, weekly: 100 } : { fiveHour: 10, weekly: 10 },
    wait: async () => assert.fail('weekly exhaustion should switch'),
    now: () => 1000,
    status: () => {},
  });
  assert.equal(code, 0);
  assert.deepEqual(launches, ['first', 'second']);
});

test('wait respects both exhausted windows and confirms reset before reopening', async () => {
  const sleep: number[] = [];
  let now = 1_000;
  let launches = 0;
  const code = await recoverPi('wait', ['current', 'alternative'], 'current', {
    launch: async (account, saved) => {
      assert.equal(account, 'current');
      return ++launches === 1 ? { code: 1, recovery: cutoff } : { code: saved?.sessionFile === cutoff.sessionFile ? 0 : 1 };
    },
    available: async () => assert.fail('wait must not check other accounts'),
    choose: async () => assert.fail('wait must not prompt'),
    windows: async () => now < 4_000 ? { fiveHour: 100, fiveHourResetAt: 2_000, weekly: 100, weeklyResetAt: 4_000 }
      : now < 6_001 ? undefined : { fiveHour: 10, weekly: 1 },
    wait: async (delay) => { sleep.push(delay); now += delay; },
    now: () => now,
    status: () => {},
  });
  assert.equal(code, 0);
  assert.deepEqual(sleep, [5_000, 60_000]);
});

test('quota recovery uses the current preference after each cutoff', async () => {
  const launches: string[] = [];
  let mode: 'off' | 'switch' = 'off';
  const code = await recoverPi(() => mode, ['first', 'second'], 'first', {
    launch: async (account) => {
      launches.push(account);
      mode = account === 'first' ? 'switch' : 'off';
      return { code: 1, recovery: cutoff };
    },
    available: async () => true,
    choose: async (_account, [account]) => ({ action: 'switch', account }),
    windows: async () => ({ fiveHour: 100 }),
    wait: async () => assert.fail('off must not wait'),
    now: Date.now,
    status: () => {},
  });
  assert.equal(code, 1);
  assert.deepEqual(launches, ['first', 'second']);
});
