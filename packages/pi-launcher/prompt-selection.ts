import type { CustomEditor, KeybindingsManager } from '@earendil-works/pi-coding-agent';
import type { KeyId, TuiMouseEvent, TuiMouseEventResult } from '@earendil-works/pi-tui';

type Point = ReturnType<CustomEditor['getCursor']>;
type Range = [Point, Point];
type Row = { logicalLine: number; startCol: number; text: string };
type VisualLayout = { rows: Row[] };
type EditorLayout = {
  state: { lines: string[]; cursorLine: number; cursorCol: number };
  lastWidth: number;
  scrollOffset: number;
  renderedVisibleLineCount: number;
  lastAction: string | null;
  getVisualLayout(width: number): VisualLayout;
  setCursorCol(col: number): void;
  moveCursor(line: number, col: number): void;
  exitHistoryBrowsing(): void;
  cancelAutocomplete(): void;
  pushUndoSnapshot(): void;
  expandPasteMarkers(text: string): string;
};

type Controls = {
  keys: KeybindingsManager;
  matchesKey(data: string, key: KeyId): boolean;
  decodePrintableKey(data: string): string | undefined;
  copy(text: string): Promise<void>;
  copied(): void;
  error(message: string): void;
  render(): void;
};

const mounted = new WeakSet<CustomEditor>();
const sgr = /\x1b(?:_[^\x07]*\x07|\[[0-?]*[ -/]*[@-~])/g;
const compare = (a: Point, b: Point): number => a.line - b.line || a.col - b.col;

function highlight(line: string, start: number, end: number): string {
  let result = '';
  let index = 0;
  let offset = 0;
  for (const token of [...line.matchAll(sgr), { index: line.length, 0: '' }]) {
    const chunk = line.slice(index, token.index);
    const from = Math.max(0, start - offset);
    const to = Math.min(chunk.length, end - offset);
    result += from < to ? `${chunk.slice(0, from)}\x1b[7m${chunk.slice(from, to)}\x1b[27m${chunk.slice(to)}` : chunk;
    result += token[0];
    offset += chunk.length;
    index = token.index + token[0].length;
  }
  return result;
}

export function enablePromptSelection(editor: CustomEditor, controls: Controls): void {
  if (mounted.has(editor)) return;
  mounted.add(editor);
  const layout = editor as unknown as EditorLayout;
  const nativeMouse = editor.handleMouse.bind(editor);
  const nativeInput = editor.handleInput.bind(editor);
  const nativeRender = editor.render.bind(editor);
  const nativeSetText = editor.setText.bind(editor);
  const nativeInsert = editor.insertTextAtCursor.bind(editor);
  let anchor: Point | undefined;
  let dragging = false;
  let revision = 0;
  let pasteRevision: number | undefined;

  function range(): Range | undefined {
    const cursor = editor.getCursor();
    if (!anchor || !compare(anchor, cursor)) return undefined;
    return compare(anchor, cursor) < 0 ? [anchor, cursor] : [cursor, anchor];
  }

  function clear(): void {
    anchor = undefined;
    dragging = false;
    revision += 1;
  }

  function replace(selection: Range, replacement: string = ''): void {
    const [start, end] = selection;
    const lines = layout.state.lines;
    layout.cancelAutocomplete();
    layout.pushUndoSnapshot();
    layout.exitHistoryBrowsing();
    layout.lastAction = null;
    const head = lines[start.line].slice(0, start.col);
    const tail = lines[end.line].slice(end.col);
    const inserted = replacement.replace(/\r\n?/g, '\n').split('\n');
    inserted[0] = head + inserted[0];
    const last = inserted.length - 1;
    const column = inserted[last].length;
    inserted[last] += tail;
    lines.splice(start.line, end.line - start.line + 1, ...inserted);
    layout.state.cursorLine = start.line + last;
    layout.setCursorCol(column);
    clear();
    editor.onChange?.(editor.getText());
  }

  async function copy(selection: Range, cut: boolean): Promise<void> {
    const [start, end] = selection;
    const selected = layout.state.lines.slice(start.line, end.line + 1);
    selected[selected.length - 1] = selected[selected.length - 1].slice(0, end.col);
    selected[0] = selected[0].slice(start.col);
    const stamp = revision;
    const original = cut ? editor.getText() : undefined;
    try {
      await controls.copy(layout.expandPasteMarkers(selected.join('\n')));
      if (cut && stamp === revision && editor.getText() === original) replace(selection);
      controls.copied();
    } catch (error) {
      controls.error(error instanceof Error ? error.message : String(error));
    }
    controls.render();
  }

  editor.setText = (text: string): void => {
    clear();
    nativeSetText(text);
  };

  editor.insertTextAtCursor = (text: string): void => {
    const selected = pasteRevision === revision ? range() : undefined;
    pasteRevision = undefined;
    if (selected) replace(selected, text);
    else nativeInsert(text);
  };

  editor.handleMouse = (event: TuiMouseEvent): TuiMouseEventResult | undefined => {
    const { type, y, button, shift } = event;
    const visible = layout.renderedVisibleLineCount;
    const move = (): TuiMouseEventResult | undefined => nativeMouse({
      ...event, type: 'click', button: 'left', y: Math.max(1, Math.min(y, visible)),
    });
    if (type === 'press' && button === 'left' && y > 0 && y <= visible) {
      const previous = shift ? anchor ?? editor.getCursor() : undefined;
      clear();
      move();
      anchor = previous ?? editor.getCursor();
      dragging = true;
      return { handled: true, focus: true, capture: true };
    }
    if (dragging && (type === 'drag' || type === 'release')) {
      move();
      dragging = type === 'drag';
      revision += 1;
      return { handled: true, render: true };
    }
    return nativeMouse(event);
  };

  editor.handleInput = (data: string): void => {
    const { matchesKey, keys } = controls;
    if (matchesKey(data, 'insert') || matchesKey(data, 'ctrl+x') || matchesKey(data, 'ctrl+v') || matchesKey(data, 'ctrl+z')) return;
    const selected = range();
    const left = matchesKey(data, 'shift+left');
    const right = matchesKey(data, 'shift+right');
    const up = matchesKey(data, 'shift+up');
    const down = matchesKey(data, 'shift+down');
    const home = matchesKey(data, 'shift+home');
    const end = matchesKey(data, 'shift+end');
    if (left || right || up || down || home || end) {
      anchor ??= editor.getCursor();
      dragging = false;
      revision += 1;
      layout.exitHistoryBrowsing();
      if (home || end) layout.setCursorCol(home ? 0 : layout.state.lines[layout.state.cursorLine].length);
      else layout.moveCursor(Number(down) - Number(up), Number(right) - Number(left));
      return;
    }
    if (selected) {
      if (matchesKey(data, 'ctrl+shift+x')) {
        void copy(selected, true);
        return;
      }
      if (matchesKey(data, 'ctrl+shift+c')) {
        void copy(selected, false);
        return;
      }
      if (keys.matches(data, 'app.clipboard.pasteImage')) {
        pasteRevision = revision;
        nativeInput(data);
        return;
      }
      if (keys.matches(data, 'tui.editor.deleteCharBackward') || keys.matches(data, 'tui.editor.deleteCharForward')) {
        replace(selected);
        return;
      }
      if (keys.matches(data, 'app.interrupt')) {
        clear();
        return;
      }
      if (keys.matches(data, 'tui.editor.cursorLeft') || keys.matches(data, 'tui.editor.cursorRight')) {
        const cursor = selected[keys.matches(data, 'tui.editor.cursorLeft') ? 0 : 1];
        layout.state.cursorLine = cursor.line;
        layout.setCursorCol(cursor.col);
        clear();
        return;
      }
      const printable = controls.decodePrintableKey(data) ?? (/^[^\p{Cc}]+$/u.test(data) ? data : undefined);
      if (printable !== undefined) {
        replace(selected, printable);
        return;
      }
      if (data.startsWith('\x1b[200~')) replace(selected);
    }
    clear();
    nativeInput(data);
  };

  editor.render = (width: number): string[] => {
    const rendered = nativeRender(width);
    const selected = range();
    if (!selected || !editor.focused) return rendered;
    const [start, end] = selected;
    const rows = layout.getVisualLayout(layout.lastWidth).rows;
    const padding = Math.min(editor.getPaddingX(), Math.max(0, Math.floor((width - 1) / 2)));
    for (let i = 0; i < layout.renderedVisibleLineCount; i += 1) {
      const row = rows[layout.scrollOffset + i];
      if (row.logicalLine < start.line || row.logicalLine > end.line) continue;
      const from = row.logicalLine === start.line ? Math.max(0, start.col - row.startCol) : 0;
      const to = row.logicalLine === end.line ? Math.min(row.text.length, end.col - row.startCol) : row.text.length;
      if (from < to) rendered[i + 1] = highlight(rendered[i + 1], padding + from, padding + to);
    }
    return rendered;
  };
}
