// Times subprocess per-account usage queries for baseline comparison.
// Usage: node phases.mjs [runs]
import { execFile, spawn } from 'node:child_process';
import { copyFileSync, mkdirSync, mkdtempSync, readFileSync, rmSync } from 'node:fs';
import { homedir, tmpdir } from 'node:os';
import { join } from 'node:path';
import { createHash } from 'node:crypto';
import { createInterface } from 'node:readline';
import { performance } from 'node:perf_hooks';
import { promisify } from 'node:util';

const run = promisify(execFile);
const home = homedir();
const settings = JSON.parse(readFileSync(join(home, '.t3', 'userdata', 'settings.json'), 'utf8').replace(/^\uFEFF/, ''));
const runs = Number(process.argv[2] || 3);

function codexLegacy(binary, codexHome) {
  return new Promise((done) => {
    const t0 = performance.now();
    const child = spawn(binary, ['app-server', '--listen', 'stdio://'], { env: { ...process.env, CODEX_HOME: codexHome }, stdio: ['pipe', 'pipe', 'ignore'], windowsHide: true });
    const lines = createInterface({ input: child.stdout });
    const finish = (ok) => { clearTimeout(timer); lines.close(); child.kill(); done({ ms: performance.now() - t0, ok }); };
    const timer = setTimeout(() => finish(false), 10000);
    const send = (f) => child.stdin.write(JSON.stringify(f) + '\n');
    child.once('error', () => finish(false));
    lines.on('line', (line) => {
      let f; try { f = JSON.parse(line); } catch { return; }
      if (f.id === 1) { send({ method: 'initialized' }); send({ id: 2, method: 'account/rateLimits/read' }); }
      if (f.id === 2) finish(Boolean(f.result));
    });
    send({ id: 1, method: 'initialize', params: { clientInfo: { name: 'bench', version: '1' } } });
  });
}

async function agyLegacy(binary, accountHome) {
  const t0 = performance.now();
  const folder = mkdtempSync(join(tmpdir(), 'agent-launcher-agy-'));
  try {
    const source = join(accountHome, 'antigravity-acp');
    const cli = join(folder, '.gemini', 'antigravity-cli');
    mkdirSync(cli, { recursive: true });
    copyFileSync(join(source, 'antigravity-oauth-token'), join(cli, 'antigravity-oauth-token'));
    const env = { ...process.env, HOME: folder, USERPROFILE: folder, GEMINI_HOME: join(folder, '.gemini'), AGY_CLI_FORCE_FILE_TOKEN_STORAGE: '1', AGY_ACP_FORCE_FILE_STORAGE: '1', AGY_CLI_DISABLE_AUTO_UPDATE: 'true', SSH_CONNECTION: '127.0.0.1 0 127.0.0.1 0' };
    const { stdout } = await run(binary, ['--log-file', join(folder, 'usage.log'), 'usage', '--json'], { env, cwd: folder, timeout: 12000, windowsHide: true });
    return { ms: performance.now() - t0, ok: JSON.parse(stdout).status === 'SUCCESS' };
  } catch { return { ms: performance.now() - t0, ok: false }; } finally { rmSync(folder, { recursive: true, force: true }); }
}

const results = {};
for (let i = 0; i < runs; i++) {
  for (const [id, inst] of Object.entries(settings.providerInstances)) {
    if (!inst.enabled || !inst.config.binaryPath) continue;
    let r;
    if (inst.driver === 'codex') r = await codexLegacy(inst.config.binaryPath, inst.config.shadowHomePath || inst.config.homePath || join(home, '.codex'));
    else if (inst.driver === 'antigravity' && inst.config.authMethod === 'oauth-personal') {
      const key = createHash('sha256').update(id).digest('hex');
      r = await agyLegacy(inst.config.binaryPath, join(home, '.t3', 'userdata', 'providers', 'antigravity', key));
    } else continue;
    (results[id] ??= []).push(Math.round(r.ms) + (r.ok ? '' : '!'));
  }
}
console.log(JSON.stringify(results));
