import type { ExtensionAPI, ExtensionContext } from '@earendil-works/pi-coding-agent';
import { Type } from 'typebox';
import { cell } from './usage-menu.ts';

export type StepStatus = 'pending' | 'in_progress' | 'done' | 'skipped' | 'failed';

export type StepItem = {
  title: string;
  status: StepStatus;
};

export type ChecklistPalette = {
  yellow: (text: string) => string;
  white: (text: string) => string;
  bold: (text: string) => string;
  strikethrough: (text: string) => string;
  red: (text: string) => string;
  accent: (text: string) => string;
};

export type ThemeLike = {
  fg: (color: 'warning' | 'text' | 'error' | 'accent', text: string) => string;
  bold: (text: string) => string;
  strikethrough: (text: string) => string;
};

/** Normalize tool or ACP plan status strings into canonical step states. */
export function normalizeStepStatus(raw: string): StepStatus {
  const value = raw.trim().toLowerCase();
  if (value === 'in_progress' || value === 'in-progress' || value === 'active' || value === 'working') return 'in_progress';
  if (value === 'done' || value === 'completed' || value === 'complete' || value === 'finished') return 'done';
  if (value === 'skipped' || value === 'skip') return 'skipped';
  if (value === 'failed' || value === 'fail' || value === 'error') return 'failed';
  return 'pending';
}

/** Clean and normalize an arbitrary step list payload. */
export function normalizeSteps(raw: readonly { title?: unknown; status?: unknown }[]): StepItem[] {
  const steps: StepItem[] = [];
  for (const item of raw) {
    const title = typeof item?.title === 'string' ? item.title.replace(/\s+/g, ' ').trim() : '';
    if (!title) continue;
    const status = typeof item.status === 'string' ? normalizeStepStatus(item.status) : 'pending';
    steps.push({ title, status });
  }
  return steps;
}

/** Extract concatenated thinking block text from an assistant message content field. */
export function extractAssistantThinking(content: unknown): string {
  if (!Array.isArray(content)) return '';
  const parts: string[] = [];
  for (const block of content) {
    if (!block || typeof block !== 'object') continue;
    const record = block as { type?: unknown; thinking?: unknown };
    if (record.type === 'thinking' && typeof record.thinking === 'string') parts.push(record.thinking);
  }
  return parts.join('\n');
}

/** Parse the latest `[Antigravity plan]` block emitted in ACP thinking updates. */
export function parseAntigravityPlanText(text: string): StepItem[] | undefined {
  const marker = '[Antigravity plan]';
  const index = text.lastIndexOf(marker);
  if (index === -1) return undefined;
  const tail = text.slice(index + marker.length).split(/\r?\n/);
  const items: StepItem[] = [];
  let started = false;
  for (const line of tail) {
    const trimmed = line.trim();
    if (!trimmed) {
      if (started) break;
      continue;
    }
    const match = /^-\s*\[([^\]]+)\]\s+(.+)$/.exec(trimmed);
    if (!match) {
      if (started) break;
      continue;
    }
    started = true;
    items.push({ title: match[2].replace(/\s+/g, ' ').trim(), status: normalizeStepStatus(match[1]) });
  }
  return items.length ? items : undefined;
}

/** Return true when every step in the checklist has finished or been skipped. */
export function allStepsFinished(steps: readonly StepItem[]): boolean {
  return steps.length > 0 && steps.every((step) => step.status === 'done' || step.status === 'skipped');
}

/** Build a palette adapter backed by Pi's active TUI theme. */
export function themeChecklistPalette(theme: ThemeLike): ChecklistPalette {
  return {
    yellow: (text: string): string => theme.fg('warning', text),
    white: (text: string): string => theme.fg('text', text),
    bold: (text: string): string => theme.bold(text),
    strikethrough: (text: string): string => theme.strikethrough(text),
    red: (text: string): string => theme.fg('error', text),
    accent: (text: string): string => theme.fg('accent', text),
  };
}

/** Build a standalone ANSI or plain-text palette for non-theme rendering and tests. */
export function ansiChecklistPalette(color: boolean = true): ChecklistPalette {
  if (!color) {
    const id = (text: string): string => text;
    return { yellow: id, white: id, bold: id, strikethrough: id, red: id, accent: id };
  }
  return {
    yellow: (text: string): string => `\x1b[33m${text}\x1b[39m`,
    white: (text: string): string => `\x1b[37m${text}\x1b[39m`,
    bold: (text: string): string => `\x1b[1m${text}\x1b[22m`,
    strikethrough: (text: string): string => `\x1b[9m${text}\x1b[29m`,
    red: (text: string): string => `\x1b[31m${text}\x1b[39m`,
    accent: (text: string): string => `\x1b[36m${text}\x1b[39m`,
  };
}

/** Render Antigravity-CLI-style steps: yellow active, crossed-out white done, white pending. */
export function renderStepChecklist(steps: readonly StepItem[], width: number, palette: ChecklistPalette): string[] {
  if (!steps.length || width <= 0) return [];
  const doneCount = steps.filter((step) => step.status === 'done').length;
  const headerText = allStepsFinished(steps)
    ? `Steps (${doneCount}/${steps.length} done)`
    : `Steps (${doneCount}/${steps.length})`;
  const fit = (text: string, maxWidth: number): string => cell(text, Math.max(1, maxWidth)).trimEnd();
  const header = palette.bold(allStepsFinished(steps) ? palette.white(fit(headerText, width)) : palette.accent(fit(headerText, width)));
  const lines = [header];
  for (let index = 0; index < steps.length; index += 1) {
    const step = steps[index];
    const body = fit(`${index + 1}. ${step.title}`, Math.max(1, width - 4));
    if (step.status === 'in_progress') {
      lines.push(palette.yellow(palette.bold(fit(`> ${body}`, width))));
    } else if (step.status === 'done') {
      lines.push(palette.white(`[x] ${palette.strikethrough(body)}`));
    } else if (step.status === 'skipped') {
      lines.push(palette.white(`[-] ${palette.strikethrough(body)}`));
    } else if (step.status === 'failed') {
      lines.push(palette.red(fit(`[!] ${body}`, width)));
    } else {
      lines.push(palette.white(fit(`[ ] ${body}`, width)));
    }
  }
  return lines;
}

/** Reconstruct the latest step checklist state along a Pi session branch. */
export function restoreStepsFromBranch(entries: readonly unknown[]): StepItem[] {
  let restored: StepItem[] = [];
  for (const raw of entries) {
    if (!raw || typeof raw !== 'object') continue;
    const entry = raw as {
      type?: unknown;
      customType?: unknown;
      data?: unknown;
      message?: { role?: unknown; toolName?: unknown; content?: unknown; details?: { steps?: unknown } };
    };
    if (entry.type === 'custom' && entry.customType === 'launcher-steps' && Array.isArray(entry.data)) {
      restored = normalizeSteps(entry.data as { title?: unknown; status?: unknown }[]);
      continue;
    }
    if (entry.type === 'message' && entry.message?.role === 'toolResult' && entry.message.toolName === 'update_steps') {
      const steps = entry.message.details?.steps;
      if (Array.isArray(steps)) restored = normalizeSteps(steps as { title?: unknown; status?: unknown }[]);
      continue;
    }
    if (entry.type === 'message' && entry.message?.role === 'assistant') {
      const parsed = parseAntigravityPlanText(extractAssistantThinking(entry.message.content));
      if (parsed) restored = parsed;
    }
  }
  return restored;
}

/** Register the `update_steps` tool, ACP plan listener, and live checklist widget. */
export function registerStepChecklist(pi: ExtensionAPI): void {
  let steps: StepItem[] = [];
  let serialized = '';

  function applySteps(next: StepItem[], ctx: ExtensionContext, persist: boolean): void {
    const nextSerialized = JSON.stringify(next);
    if (nextSerialized === serialized) return;
    steps = next;
    serialized = nextSerialized;
    if (ctx.hasUI) {
      ctx.ui.setWidget('launcher-steps', steps.length ? (_tui, theme) => ({
        invalidate(): void {},
        render(width: number): string[] {
          return renderStepChecklist(steps, width, themeChecklistPalette(theme as unknown as ThemeLike));
        },
      }) : undefined);
    }
    if (persist) pi.appendEntry('launcher-steps', steps);
  }

  pi.registerTool({
    name: 'update_steps',
    label: 'Update Steps',
    description: 'List and update numbered steps for multi-step work. Mark the active step in_progress, finished steps done, and remaining steps pending.',
    parameters: Type.Object({
      steps: Type.Array(Type.Object({
        title: Type.String({ description: 'Short imperative step title' }),
        status: Type.Union([
          Type.Literal('pending'),
          Type.Literal('in_progress'),
          Type.Literal('done'),
          Type.Literal('skipped'),
          Type.Literal('failed'),
        ]),
      }), { minItems: 1, maxItems: 20 }),
    }),
    async execute(
      _toolCallId: string,
      params: { steps: { title: string; status: StepStatus }[] },
      _signal: AbortSignal | undefined,
      _onUpdate: unknown,
      ctx: ExtensionContext,
    ): Promise<{ content: { type: string; text: string }[]; details: { steps: StepItem[] } }> {
      const next = normalizeSteps(params.steps);
      applySteps(next, ctx, true);
      const activeIndex = next.findIndex((step) => step.status === 'in_progress');
      const doneCount = next.filter((step) => step.status === 'done').length;
      const summary = activeIndex >= 0
        ? `Step ${activeIndex + 1}/${next.length}: ${next[activeIndex].title}`
        : `Steps updated (${doneCount}/${next.length} done).`;
      return { content: [{ type: 'text', text: summary }], details: { steps: next } };
    },
    renderCall(
      args: { steps?: unknown[] },
      theme: { fg(color: string, text: string): string; bold(text: string): string },
    ): { invalidate(): void; render(width: number): string[] } {
      const count = Array.isArray(args.steps) ? args.steps.length : 0;
      const label = `${theme.fg('toolTitle', theme.bold('update_steps'))} ${theme.fg('muted', `${count} steps`)}`;
      return { invalidate(): void {}, render: (width: number): string[] => [cell(label, width).trimEnd()] };
    },
    renderResult(
      result: { details?: unknown },
      _options: unknown,
      theme: unknown,
    ): { invalidate(): void; render(width: number): string[] } {
      const details = result.details as { steps?: StepItem[] } | undefined;
      if (!details?.steps?.length) return { invalidate(): void {}, render: (): string[] => [] };
      return {
        invalidate(): void {},
        render: (width: number): string[] => renderStepChecklist(details.steps!, width, themeChecklistPalette(theme as ThemeLike)),
      };
    },
  });

  pi.on('before_agent_start', (event, ctx) => {
    if (event.messageType !== 'user') return;
    if (allStepsFinished(steps)) applySteps([], ctx, false);
    event.systemPromptOptions.promptGuidelines.push(
      'For multi-step tasks, call update_steps before starting work to list all steps (typically 3-10 concise steps) with the active step in_progress and the rest pending, then update it as each step finishes (done) and the next begins (in_progress) until all are done.',
    );
  });

  pi.on('message_update', (event, ctx) => {
    if (event.message.role !== 'assistant') return;
    const type = event.assistantMessageEvent.type;
    if (type !== 'thinking_delta' && type !== 'thinking_end') return;
    const parsed = parseAntigravityPlanText(extractAssistantThinking(event.message.content));
    if (parsed) applySteps(parsed, ctx, false);
  });

  pi.on('message_end', (event, ctx) => {
    if (event.message.role !== 'assistant') return;
    const parsed = parseAntigravityPlanText(extractAssistantThinking(event.message.content));
    if (parsed) applySteps(parsed, ctx, true);
  });

  pi.on('session_start', (_event, ctx) => {
    steps = [];
    serialized = '';
    const restored = restoreStepsFromBranch(ctx.sessionManager.getBranch());
    if (restored.length) applySteps(restored, ctx, false);
    else if (ctx.hasUI) ctx.ui.setWidget('launcher-steps', undefined);
  });

  pi.on('session_tree', (_event, ctx) => {
    steps = [];
    serialized = '';
    const restored = restoreStepsFromBranch(ctx.sessionManager.getBranch());
    if (restored.length) applySteps(restored, ctx, false);
    else if (ctx.hasUI) ctx.ui.setWidget('launcher-steps', undefined);
  });
}
