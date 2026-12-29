import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { setImmediate as settle } from 'node:timers/promises';
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';
import test, { type TestContext } from 'node:test';
import type { CustomEditor, KeybindingsManager } from '@earendil-works/pi-coding-agent';
import type { Editor as PiEditor, TuiMouseEvent } from '@earendil-works/pi-tui';
import { enablePromptSelection } from './prompt-selection.ts';

type Fixture = {
  editor: PiEditor;
  clipboard: string[];
  errors: string[];
  mouse(type: TuiMouseEvent['type'], x: number, y: number): void;
};

const piRoot = process.env.AGENT_LAUNCHER_PI_ROOT;

test('prompt selection in the Pi editor', { skip: !piRoot && 'Set AGENT_LAUNCHER_PI_ROOT to the installed Pi package' }, async (t: TestContext): Promise<void> => {
  const root = piRoot!;
  const requireFromPi = createRequire(join(root, 'package.json'));
  const { Editor, decodePrintableKey, getKeybindings, matchesKey } = await import(pathToFileURL(requireFromPi.resolve('@earendil-works/pi-tui')).href) as typeof import('@earendil-works/pi-tui');
  const width = 14;

  function setup(text: string, clipboardFails: boolean = false, pasted?: string): Fixture {
    const clipboard: string[] = [];
    const errors: string[] = [];
    const redraw = (): void => { editor.render(width); };
    const tui = { terminal: { rows: 24 }, requestRender: redraw };
    const editor = new Editor(tui as ConstructorParameters<typeof Editor>[0], {
      borderColor: (line: string): string => line,
      selectList: { selectedPrefix: String, selectedText: String, description: String, scrollInfo: String, noMatch: String },
    });
    editor.focused = true;
    const baseKeys = getKeybindings();
    const input = editor.handleInput.bind(editor);
    editor.handleInput = (key: string): void => {
      if (matchesKey(key, 'ctrl+shift+v')) {
        if (pasted !== undefined) editor.insertTextAtCursor(pasted);
      } else if (matchesKey(key, 'ctrl+shift+z')) input('\x1b[45;5u');
      else input(key);
    };
    const keys = { matches: (key: string, action: string): boolean => action === 'app.clipboard.pasteImage'
      ? matchesKey(key, 'ctrl+shift+v') : baseKeys.matches(key, action) } as KeybindingsManager;
    enablePromptSelection(editor as unknown as CustomEditor, {
      keys, matchesKey, decodePrintableKey,
      copy: async (value: string): Promise<void> => {
        if (clipboardFails) throw new Error('clipboard unavailable');
        clipboard.push(value);
      },
      copied: (): void => { assert.notEqual(clipboard.at(-1), undefined); },
      error: (message: string): void => { errors.push(message); },
      render: redraw,
    });
    editor.setText(text);
    editor.render(width);
    function mouse(type: TuiMouseEvent['type'], x: number, y: number): void {
      editor.handleMouse({ type, button: 'left', x, y, screenX: x, screenY: y, width, height: 8, shift: false, alt: false, ctrl: false });
    }
    return { clipboard, editor, errors, mouse };
  }

  await t.test('click and mouse selection across lines; copy, cut, and undo', async (): Promise<void> => {
    const { editor, clipboard, mouse } = setup('one two\nthree four');
    mouse('press', 4, 1);
    mouse('release', 4, 1);
    assert.deepEqual(editor.getCursor(), { line: 0, col: 4 });
    mouse('press', 4, 1);
    mouse('drag', 5, 2);
    mouse('release', 5, 2);
    assert.match(editor.render(width)[1], /\x1b\[7mtwo/);
    editor.handleInput('\x1b[99;6u');
    assert.deepEqual(clipboard, ['two\nthree']);
    assert.equal(editor.getText(), 'one two\nthree four');
    editor.handleInput('\x1b[120;6u');
    await settle();
    assert.deepEqual(clipboard, ['two\nthree', 'two\nthree']);
    assert.equal(editor.getText(), 'one  four');
    editor.handleInput('\x1b[122;6u');
    assert.equal(editor.getText(), 'one two\nthree four');
  });

  await t.test('keyboard selects whole graphemes and replaces or deletes the range', (): void => {
    for (const [key, expected] of [['\x7f', 'A'], ['\x1b[3~', 'A'], ['Z', 'AZ']]) {
      const { editor } = setup('Ae\u0301\u754c');
      editor.handleInput('\x1b[1;2D');
      editor.handleInput('\x1b[1;2D');
      editor.handleInput(key);
      assert.equal(editor.getText(), expected);
    }
  });

  await t.test('mouse selection maps wrapped rows to the same logical line', (): void => {
    const { editor, clipboard, mouse } = setup('abcdefghijklmnop');
    mouse('press', 10, 1);
    mouse('drag', 2, 2);
    mouse('release', 2, 2);
    editor.handleInput('\x1b[99;6u');
    assert.deepEqual(clipboard, ['klmno']);
    editor.handleInput('\x1b[3~');
    assert.equal(editor.getText(), 'abcdefghijp');
  });

  await t.test('paste replaces the selected range with multiple lines only on Ctrl+Shift+V', (): void => {
    const { editor } = setup('replace me', false, 'next\r\nline');
    editor.handleInput('\x1b[1;2H');
    editor.handleInput('\x16');
    assert.equal(editor.getText(), 'replace me');
    editor.handleInput('\x1b[118;6u');
    assert.equal(editor.getText(), 'next\nline');
  });

  await t.test('Insert and plain clipboard keys preserve the cursor selection; double click never copies', async (): Promise<void> => {
    const { editor, clipboard, mouse } = setup('abc def', false, 'clipboard');
    for (let i = 0; i < 2; i += 1) {
      mouse('press', 1, 1);
      mouse('release', 1, 1);
    }
    assert.deepEqual(clipboard, []);
    editor.handleInput('\x1b[1;2C');
    for (const key of ['\x1b[2~', '\x18', '\x16', '\x1a']) editor.handleInput(key);
    editor.handleInput('Q');
    assert.equal(editor.getText(), 'aQc def');
    editor.handleInput('\x1b[122;6u');
    assert.equal(editor.getText(), 'abc def');
    await settle();
    assert.deepEqual(clipboard, []);
  });

  await t.test('failed cut leaves the range available for deletion', async (): Promise<void> => {
    const { editor, errors } = setup('preserved', true);
    editor.handleInput('\x1b[1;2H');
    for (const key of ['\x03', '\x18', '\x16']) editor.handleInput(key);
    await settle();
    assert.deepEqual(errors, []);
    assert.equal(editor.getText(), 'preserved');
    editor.handleInput('\x1b[1;2F');
    editor.handleInput('\x1b[120;6u');
    await settle();
    assert.deepEqual(errors, ['clipboard unavailable']);
    assert.equal(editor.getText(), 'preserved');
    editor.handleInput('\x7f');
    assert.equal(editor.getText(), '');
  });
});
