import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { once } from 'node:events';
import { existsSync, mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { setTimeout as pause } from 'node:timers/promises';
import { test } from 'node:test';
import { stripVTControlCharacters } from 'node:util';
import stringWidth from 'string-width';
import { renderAccountMenu } from './account-menu.ts';

test('usage stays readable in narrow terminals and keeps the selected account in view', () => {
  const accounts = Array.from({ length: 12 }, (_, index) => ({
    name: `模型 ${index + 1} \u{1f469}\u200d\u{1f4bb}`, group: 'Gemini Models', state: 'live' as const,
    quota: { primary: { fiveHour: 15, weekly: 100 }, extra: [{ label: 'Claude and GPT models', windows: { weekly: 18 } }] },
  }));
  for (const width of [24, 36, 68, 80, 120]) {
    for (const height of [7, 12, 25]) {
      const page = renderAccountMenu(accounts, 11, width, height, true);
      assert.ok(page.length <= height, `${width}x${height}`);
      assert.ok(page.every((line) => stringWidth(line) < width), `${width}x${height}: ${page.join('\n')}`);
      assert.match(stripVTControlCharacters(page.join('\n')), />12.*模型 12/);
      if (height >= 12) assert.match(page.join('\n'), /15%.*100%/);
    }
  }
});

const provider = `
const {readFileSync, writeFileSync} = process.getBuiltinModule('node:fs');
const {join} = process.getBuiltinModule('node:path');
const lines = process.getBuiltinModule('node:readline').createInterface({input:process.stdin});
lines.on('line', (line) => {
  const {id, method} = JSON.parse(line);
  if (method === 'initialize') process.stdout.write(JSON.stringify({id,result:{}})+'\\n');
  if (method !== 'account/rateLimits/read') return;
  writeFileSync(join(process.env.CODEX_HOME, 'quota-requested'), '');
  const reader = setInterval(() => {
    let reply;
    try { reply = JSON.parse(readFileSync(join(process.env.CODEX_HOME,'reply.json'),'utf8')); }
    catch { return; }
    clearInterval(reader);
    process.stdout.write(JSON.stringify({id,...reply})+'\\n');
  }, 20);
});
`;

const tty = 'Object.assign(process.stdin, {isTTY:true, setRawMode(value) { this.isRaw=value; }});'
  + 'Object.assign(process.stdout, {isTTY:true, columns:100, rows:24});';

type PickerRun = { expect: (pattern: RegExp) => Promise<void>; leave: () => Promise<void>; press: (key: string) => boolean };

test('Pi account picker paints live usage during selection, refreshes and retains recent readings', async () => {
  const directory = mkdtempSync(join(tmpdir(), 'pi-picker-test-'));
  const children = new Set<ReturnType<typeof spawn>>();
  const homes = ['First Codex', 'Second Codex'].map((name) => join(directory, name));
  const userdata = join(directory, 'userdata');
  const preferences = join(directory, 'pi');
  mkdirSync(userdata);
  for (const [index, home] of homes.entries()) {
    mkdirSync(home);
    const claims = Buffer.from(JSON.stringify({ 'https://api.openai.com/auth': { chatgpt_user_id: `fixture-${index}`, chatgpt_account_id: 'fixture' } })).toString('base64url');
    writeFileSync(join(home, 'auth.json'), JSON.stringify({ tokens: { access_token: `test.${claims}.test` } }));
  }
  writeFileSync(join(directory, 'app-server'), provider);
  writeFileSync(join(userdata, 'settings.json'), JSON.stringify({ providerInstances: Object.fromEntries(homes.map((home, index) => [index, {
    enabled: true, displayName: index === 0 ? 'First Codex' : 'Second Codex', driver: 'codex',
    config: { binaryPath: process.execPath, homePath: home },
  }])) }));
  function start(): PickerRun {
    const child = spawn(process.execPath, ['--import', `data:text/javascript,${encodeURIComponent(tty)}`,
      join(import.meta.dirname, 'launcher.ts'), 'pi', '-b'], {
      cwd: directory, env: { ...process.env, TERM: 'xterm-256color', NO_COLOR: '1',
        T3CODE_HOME: directory, AGENT_LAUNCHER_SHARED_DIR: preferences }, windowsHide: true,
    });
    children.add(child);
    let screen = '';
    let errors = '';
    child.stdout.setEncoding('utf8').on('data', (text) => { screen += text; });
    child.stderr.setEncoding('utf8').on('data', (text) => { errors += text; });
    async function expect(pattern: RegExp): Promise<void> {
      const until = Date.now() + 8000;
      while (!pattern.test(stripVTControlCharacters(screen.split('\x1b[H').at(-1) ?? ''))) {
        if (child.exitCode !== null || Date.now() > until) assert.fail(`${pattern}\n${stripVTControlCharacters(screen)}\n${errors}`);
        await pause(15);
      }
    }
    async function leave(): Promise<void> {
      const exited = once(child, 'exit');
      child.stdin.write('\x1b');
      assert.deepEqual(await exited, [0, null]);
      assert.match(screen, /\x1b\[\?1049l\x1b\[\?25h/);
    }
    return { expect, leave, press: (key: string) => child.stdin.write(key) };
  }
  function reply(index: number, used: number | null): void {
    const limits = { primary: { windowDurationMins: 300, usedPercent: used }, secondary: { windowDurationMins: 10080, usedPercent: 16 } };
    writeFileSync(join(homes[index], 'reply.json'), JSON.stringify(used === null ? { error: { code: -1 } } : { result: { rateLimits: limits } }));
  }
  try {
    const first = start();
    await first.expect(/Choose an account.*First Codex/s);
    first.press('2');
    await first.expect(/> 2 Second Codex/);
    reply(0, 37);
    await first.expect(/First Codex[^\r\n]*37%[^\r\n]*16%.*> 2 Second Codex[^\r\n]*checking/s);
    reply(1, 63);
    await first.expect(/> 2 Second Codex[^\r\n]*63%/);
    reply(0, 4);
    reply(1, null);
    first.press('r');
    await first.expect(/First Codex[^\r\n]*4%.*> 2 Second Codex[^\r\n]*63%[^\r\n]*cached/s);
    await first.leave();
    rmSync(join(homes[0], 'reply.json'));
    rmSync(join(homes[1], 'reply.json'));
    const reopened = start();
    await reopened.expect(/First Codex[^\r\n]*4%[^\r\n]*cached.*Second Codex[^\r\n]*63%[^\r\n]*cached/s);
    await reopened.leave();
    for (const home of homes) rmSync(join(home, 'quota-requested'), { force: true });
    reply(0, 23);
    const scoped = spawn(process.execPath, [join(import.meta.dirname, 'launcher.ts'), 'pi', '-b', '--usage-json', 'live', '--usage-account', '0'], {
      cwd: directory, env: { ...process.env, T3CODE_HOME: directory, AGENT_LAUNCHER_SHARED_DIR: preferences }, windowsHide: true,
    });
    children.add(scoped);
    let json = '';
    scoped.stdout.setEncoding('utf8').on('data', (text: string): void => { json += text; });
    assert.deepEqual(await once(scoped, 'exit'), [0, null]);
    assert.deepEqual(JSON.parse(json).map(({ state, id }: { state: string; id: string }) => [id, state]), [['0', 'live']]);
    assert.equal(existsSync(join(homes[0], 'quota-requested')), true);
    assert.equal(existsSync(join(homes[1], 'quota-requested')), false);
  } finally {
    await Promise.all([...children].filter((child) => child.exitCode === null).map(async (child) => {
      const exited = once(child, 'exit');
      child.kill();
      await exited;
    }));
    rmSync(directory, { recursive: true, force: true });
  }
});
