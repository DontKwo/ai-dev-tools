import assert from 'node:assert/strict';
import { test } from 'node:test';
import { stripVTControlCharacters } from 'node:util';
import stringWidth from 'string-width';
import {
  allStepsFinished,
  ansiChecklistPalette,
  extractAssistantThinking,
  normalizeStepStatus,
  normalizeSteps,
  parseAntigravityPlanText,
  registerStepChecklist,
  renderStepChecklist,
  restoreStepsFromBranch,
  type StepItem,
} from './step-checklist.ts';

test('normalizes step statuses and parses the latest Antigravity ACP plan block', (): void => {
  assert.equal(normalizeStepStatus('completed'), 'done');
  assert.equal(normalizeStepStatus('in-progress'), 'in_progress');
  assert.equal(normalizeStepStatus('WORKING'), 'in_progress');
  assert.equal(normalizeStepStatus('skipped'), 'skipped');
  assert.equal(normalizeStepStatus('error'), 'failed');
  assert.equal(normalizeStepStatus('unknown'), 'pending');

  const steps = normalizeSteps([
    { title: '  Inspect   files  ', status: 'completed' },
    { title: '', status: 'pending' },
    { title: 'Implement change', status: 'in_progress' },
  ]);
  assert.deepEqual(steps, [
    { title: 'Inspect files', status: 'done' },
    { title: 'Implement change', status: 'in_progress' },
  ]);

  const thinking = extractAssistantThinking([
    { type: 'text', text: 'Ignored' },
    { type: 'thinking', thinking: 'Reasoning...\n[Antigravity plan]\n- [in_progress] Old step\n- [pending] Two\n' },
    { type: 'thinking', thinking: 'Updated:\n[Antigravity plan]\n- [completed] Old step\n- [in_progress] Two\n- [pending] Three\n\nMore thought' },
  ]);
  assert.deepEqual(parseAntigravityPlanText(thinking), [
    { title: 'Old step', status: 'done' },
    { title: 'Two', status: 'in_progress' },
    { title: 'Three', status: 'pending' },
  ]);
});

test('renders active step in yellow, finished steps crossed out in white, and pending in white', (): void => {
  const palette = ansiChecklistPalette(true);
  const steps: StepItem[] = Array.from({ length: 10 }, (_, index) => ({
    title: `Step task ${index + 1}`,
    status: index < 3 ? 'done' : index === 3 ? 'in_progress' : 'pending',
  }));
  assert.equal(allStepsFinished(steps), false);
  for (const width of [30, 60, 100]) {
    const lines = renderStepChecklist(steps, width, palette);
    assert.equal(lines.length, 11);
    assert.ok(lines.every((line) => stringWidth(stripVTControlCharacters(line)) <= width));
    assert.match(stripVTControlCharacters(lines[0]), /Steps \(3\/10\)/);
    // Completed steps 1..3: white + strikethrough
    assert.ok(lines[1].includes('\x1b[37m') && lines[1].includes('\x1b[9m'));
    assert.ok(lines[3].includes('\x1b[37m') && lines[3].includes('\x1b[9m'));
    // Active step 4: yellow + bold
    assert.ok(lines[4].includes('\x1b[33m') && lines[4].includes('\x1b[1m'));
    // Pending step 5: white without strikethrough
    assert.ok(lines[5].includes('\x1b[37m') && !lines[5].includes('\x1b[9m'));
  }

  const finished = steps.map((step) => ({ ...step, status: 'done' as const }));
  assert.equal(allStepsFinished(finished), true);
  assert.match(stripVTControlCharacters(renderStepChecklist(finished, 80, palette)[0]), /Steps \(10\/10 done\)/);
});

test('restores step checklist state from session branch entries', (): void => {
  const branch = [
    { type: 'custom', customType: 'launcher-steps', data: [{ title: 'First', status: 'in_progress' }] },
    { type: 'message', message: { role: 'toolResult', toolName: 'update_steps', details: { steps: [{ title: 'First', status: 'done' }, { title: 'Second', status: 'in_progress' }] } } },
  ];
  assert.deepEqual(restoreStepsFromBranch(branch), [
    { title: 'First', status: 'done' },
    { title: 'Second', status: 'in_progress' },
  ]);
});

test('registerStepChecklist registers update_steps tool, parses ACP plan updates, and refreshes widget', async (): Promise<void> => {
  const handlers = new Map<string, ((event: unknown, ctx: unknown) => unknown)[]>();
  let registeredTool: {
    name: string;
    execute: (id: string, params: { steps: StepItem[] }, signal: unknown, onUpdate: unknown, ctx: unknown) => Promise<{ content: { text: string }[]; details: { steps: StepItem[] } }>;
  } | undefined;
  const appended: { type: string; data: unknown }[] = [];
  const widgetCalls: (string[] | undefined)[] = [];
  const fakePi = {
    registerTool(tool: typeof registeredTool): void { registeredTool = tool; },
    on(event: string, handler: (event: unknown, ctx: unknown) => unknown): void {
      const list = handlers.get(event) ?? [];
      list.push(handler);
      handlers.set(event, list);
    },
    appendEntry(type: string, data: unknown): void { appended.push({ type, data }); },
  };
  const fakeTheme = {
    fg: (color: string, text: string): string => `[${color}:${text}]`,
    bold: (text: string): string => `*${text}*`,
    strikethrough: (text: string): string => `~~${text}~~`,
  };
  const fakeCtx = {
    hasUI: true,
    sessionManager: { getBranch: (): unknown[] => [] },
    ui: {
      setWidget(_key: string, factory: ((tui: unknown, theme: typeof fakeTheme) => { render(w: number): string[] }) | undefined): void {
        widgetCalls.push(factory ? factory({}, fakeTheme).render(80) : undefined);
      },
    },
  };

  registerStepChecklist(fakePi as unknown as Parameters<typeof registerStepChecklist>[0]);
  assert.equal(registeredTool?.name, 'update_steps');

  const promptGuidelines: string[] = [];
  for (const h of handlers.get('before_agent_start') ?? []) {
    h({ messageType: 'user', systemPromptOptions: { promptGuidelines } }, fakeCtx);
  }
  assert.ok(promptGuidelines.some((line) => line.includes('update_steps')));

  const result = await registeredTool!.execute('call-1', {
    steps: [
      { title: 'Read code', status: 'done' },
      { title: 'Edit handler', status: 'in_progress' },
      { title: 'Run tests', status: 'pending' },
    ],
  }, undefined, undefined, fakeCtx);
  assert.match(result.content[0].text, /Step 2\/3: Edit handler/);
  assert.equal(appended.at(-1)?.type, 'launcher-steps');
  const rendered = widgetCalls.at(-1)!.join('\n');
  assert.ok(rendered.includes('[text:[x] ~~1. Read code~~]'));
  assert.ok(rendered.includes('[warning:*> 2. Edit handler*]'));
  assert.ok(rendered.includes('[text:[ ] 3. Run tests]'));

  // ACP streaming update overrides via message_update
  for (const h of handlers.get('message_update') ?? []) {
    h({
      assistantMessageEvent: { type: 'thinking_delta' },
      message: { role: 'assistant', content: [{ type: 'thinking', thinking: '[Antigravity plan]\n- [completed] Read code\n- [completed] Edit handler\n- [completed] Run tests\n' }] },
    }, fakeCtx);
  }
  assert.match(widgetCalls.at(-1)!.join('\n'), /Steps \(3\/3 done\)/);

  // Next user prompt clears completed checklist
  for (const h of handlers.get('before_agent_start') ?? []) {
    h({ messageType: 'user', systemPromptOptions: { promptGuidelines: [] } }, fakeCtx);
  }
  assert.equal(widgetCalls.at(-1), undefined);
});
