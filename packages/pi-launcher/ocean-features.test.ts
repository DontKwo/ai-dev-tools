import assert from 'node:assert/strict';
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { addStoredAccount, readStoredAccounts, renameStoredAccount, restoreAccountSettings } from './account-store.ts';
import { buildCompactHandoff, formatHandoffPrompt, loadLatestHandoff, saveCompactHandoff, saveHandoffSession } from './handoff.ts';
import { formatDoctorReport, probeMcpServerSchema, runPiDoctor } from './mcp-audit.ts';
import type { AccountProfile } from './quota-client.ts';

test('Pi prepares a persisted handoff from the latest compaction without calling the source model', (): void => {
  const directory = mkdtempSync(join(tmpdir(), 'pi-transfer-test-'));
  try {
    const meta = { sourceAccount: 'Codex in Pi', sourceProvider: 'openai-codex', cwd: directory };
    const handoff = buildCompactHandoff([
      { type: 'compaction', summary: 'Stale summary' },
      { message: { role: 'user', content: 'Superseded request' } },
      { type: 'compaction', summary: 'Latest decision: cache the index.' },
      { message: { role: 'user', content: 'Add a regression test.' } },
      { message: { role: 'assistant', content: 'Usage limit reached', stopReason: 'error' } },
    ], meta);
    const path = saveHandoffSession(directory, handoff);
    const entries = readFileSync(path, 'utf8').trim().split('\n').map((line) => JSON.parse(line));
    assert.equal(entries[0].cwd, directory);
    const [context] = entries.filter((entry) => entry.type === 'custom_message');
    assert.match(context.content, /Latest decision: cache the index\.[\s\S]*Add a regression test/);
    assert.doesNotMatch(context.content, /Stale summary|Superseded request|Usage limit reached/);
    assert.ok(context.content.length <= 12_288);
    const next = buildCompactHandoff(entries, meta);
    assert.equal(next.nextAction, handoff.nextAction);
    assert.equal(next.context, handoff.context);
  } finally { rmSync(directory, { recursive: true, force: true }); }
});

test('compact handoff redacts secrets, infers verification status, and stays bounded', () => {
  const shared = mkdtempSync(join(tmpdir(), 'pi-handoff-test-'));
  const fakeOpenAiToken = ['sk', 'secret1234567890abcdef'].join('-');
  const fakeBearerToken = ['Bearer', 'abcdef1234567890abcdef'].join(' ');
  try {
    const entries = [
      { message: { role: 'user', content: `Fix login retry with token ${fakeOpenAiToken}` } },
      {
        message: {
          role: 'assistant',
          content: [
            { type: 'toolCall', name: 'edit', arguments: { path: 'src/auth.ts' } },
            { type: 'toolCall', name: 'bash', arguments: { command: 'npm test -- auth.test.ts' } },
          ],
        },
      },
      { message: { role: 'toolResult', toolName: 'bash', isError: false } },
    ];
    const handoff = buildCompactHandoff(entries, {
      sourceAccount: 'Work Codex',
      sourceProvider: 'openai-codex',
      cwd: shared,
      nextAction: `Open PR after ${fakeBearerToken}`,
    });
    assert.equal(handoff.verification, 'proven');
    assert.deepEqual(handoff.changedFiles, ['src/auth.ts']);
    assert.equal(handoff.objective.includes(fakeOpenAiToken.slice(0, 9)), false);
    assert.equal(handoff.nextAction.includes(fakeBearerToken.slice(0, 13)), false);

    const saved = saveCompactHandoff(shared, handoff);
    assert.equal(existsSync(saved.markdownPath), true);
    assert.ok(Buffer.byteLength(formatHandoffPrompt(handoff), 'utf8') <= 12_288);
    assert.equal(loadLatestHandoff(shared)?.handoffId, handoff.handoffId);

    const failed = buildCompactHandoff([
      entries[0],
      entries[1],
      { message: { role: 'toolResult', toolName: 'bash', isError: true } },
    ], { sourceAccount: 'Work', sourceProvider: 'codex', cwd: shared });
    assert.equal(failed.verification, 'blocked');
  } finally {
    rmSync(shared, { recursive: true, force: true });
  }
});

test('probeMcpServerSchema and runPiDoctor measure exact schema bytes, tokens, and auth status', async () => {
  const root = mkdtempSync(join(tmpdir(), 'pi-doctor-test-'));
  const piHome = join(root, 'agent');
  const codexHome = join(root, 'codex');
  mkdirSync(piHome, { recursive: true });
  mkdirSync(codexHome, { recursive: true });
  const sampleTools = [
    { name: 'alpha', description: 'Alpha tool', inputSchema: { type: 'object', properties: { q: { type: 'string' } } } },
    { name: 'beta', description: 'Beta tool', inputSchema: { type: 'object', properties: {} } },
  ];
  const fakeServerSource = [
    "import { createInterface } from 'node:readline';",
    'const rl = createInterface({ input: process.stdin });',
    `const tools = ${JSON.stringify(sampleTools)};`,
    'rl.on(\'line\', (line) => {',
    '  const msg = JSON.parse(line);',
    '  if (msg.id === 1) process.stdout.write(JSON.stringify({ jsonrpc: \'2.0\', id: 1, result: { protocolVersion: \'2025-06-18\', capabilities: {} } }) + \'\\n\');',
    '  if (msg.id === 2) process.stdout.write(JSON.stringify({ jsonrpc: \'2.0\', id: 2, result: { tools } }) + \'\\n\');',
    '});',
  ].join('\n');
  try {
    const serverScript = join(root, 'fake-mcp.mjs');
    writeFileSync(serverScript, fakeServerSource);

    const probe = await probeMcpServerSchema('demo-mcp', { command: process.execPath, args: [serverScript] }, 5_000);
    assert.equal(probe.status, 'ok');
    assert.equal(probe.tools, 2);
    const expectedBytes = sampleTools.reduce((sum, item) => sum + Buffer.byteLength(JSON.stringify(item), 'utf8'), 0);
    assert.equal(probe.bytes, expectedBytes);
    assert.equal(probe.estimatedTokens, Math.ceil(expectedBytes / 4));

    const header = Buffer.from(JSON.stringify({ alg: 'RS256' })).toString('base64url');
    const payload = Buffer.from(JSON.stringify({ exp: Math.floor(Date.now() / 1000) + 3600 })).toString('base64url');
    writeFileSync(join(codexHome, 'auth.json'), JSON.stringify({
      tokens: { access_token: `${header}.${payload}.sig`, account_id: 'acct_ok' },
    }));
    writeFileSync(join(piHome, 'mcp.json'), JSON.stringify({
      mcpServers: { demo: { command: process.execPath, args: [serverScript] } },
    }));

    const accounts: AccountProfile[] = [{ id: 'codex', driver: 'codex', name: 'Test Codex', home: codexHome, binary: 'codex', args: [] }];
    const report = await runPiDoctor(accounts, piHome, 5_000);
    assert.equal(report.accounts[0].status, 'ok');
    assert.equal(report.totalMcpBytes, expectedBytes);
    const formatted = formatDoctorReport(report);
    assert.match(formatted, /Test Codex.*OAuth token valid/);
    assert.match(formatted, /demo: 2 tools/);
  } finally {
    rmSync(root, { recursive: true, force: true });
  }
});

test('account store keeps reversible settings.json.bak snapshot before mutations', () => {
  const root = mkdtempSync(join(tmpdir(), 'pi-backup-test-'));
  const env = { ...process.env, T3CODE_HOME: root };
  try {
    mkdirSync(join(root, 'userdata'), { recursive: true });
    writeFileSync(join(root, 'userdata', 'settings.json'), JSON.stringify({ providerInstances: {} }));

    addStoredAccount(root, 'codex', 'Original Name', env);
    renameStoredAccount(root, 'codex', 'Changed Name', env);
    assert.equal(readStoredAccounts(root, env)[0].name, 'Changed Name');
    assert.equal(existsSync(join(root, 'userdata', 'settings.json.bak')), true);

    assert.equal(restoreAccountSettings(root, env), true);
    assert.equal(readStoredAccounts(root, env)[0].name, 'Original Name');
    assert.equal(readFileSync(join(root, 'userdata', 'settings.json'), 'utf8').includes('Original Name'), true);
  } finally {
    rmSync(root, { recursive: true, force: true });
  }
});
