import assert from 'node:assert/strict';
import { mkdirSync, mkdtempSync, rmSync, utimesSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import test from 'node:test';
import { checkStaleLauncherWarning, detectStaleLauncherFiles } from './launcher-sync.ts';

test('detectStaleLauncherFiles flags modified newer source files and ignores identical or test files', () => {
  const root = mkdtempSync(join(tmpdir(), 'pi-sync-test-'));
  try {
    const source = join(root, 'packages', 'pi-launcher');
    const deployed = join(root, 'deployed');
    mkdirSync(source, { recursive: true });
    mkdirSync(deployed, { recursive: true });

    const nowSec = Math.floor(Date.now() / 1000);
    writeFileSync(join(source, 'launcher.ts'), 'export const v = 2;\n');
    writeFileSync(join(deployed, 'launcher.ts'), 'export const v = 1;\n');
    utimesSync(join(deployed, 'launcher.ts'), nowSec - 120, nowSec - 120);
    utimesSync(join(source, 'launcher.ts'), nowSec, nowSec);

    // Same contents with newer mtime should NOT warn
    writeFileSync(join(source, 'pi-workspace.ts'), 'export const same = true;\n');
    writeFileSync(join(deployed, 'pi-workspace.ts'), 'export const same = true;\n');
    utimesSync(join(deployed, 'pi-workspace.ts'), nowSec - 120, nowSec - 120);
    utimesSync(join(source, 'pi-workspace.ts'), nowSec, nowSec);

    // Missing non-test file should warn; test files should be ignored
    writeFileSync(join(source, 'footer-bar.ts'), 'export const f = 1;\n');
    writeFileSync(join(source, 'footer-bar.test.ts'), 'test\n');

    assert.deepEqual(detectStaleLauncherFiles(deployed, source), ['footer-bar.ts', 'launcher.ts']);
    assert.deepEqual(detectStaleLauncherFiles(source, source), []);

    const warning = checkStaleLauncherWarning(deployed, root, root);
    assert.match(warning ?? '', /footer-bar\.ts, launcher\.ts/);
    assert.match(warning ?? '', /adt pi setup/);
  } finally {
    rmSync(root, { recursive: true, force: true });
  }
});
