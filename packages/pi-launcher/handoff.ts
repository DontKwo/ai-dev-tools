import { randomUUID } from 'node:crypto';
import { existsSync, mkdirSync, readdirSync, readFileSync, renameSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { continuationContext, historyTitle, summaryType, type ExternalTurn } from './external-history.ts';

export type VerificationStatus = 'proven' | 'not_proven' | 'blocked';

export type CompactHandoff = {
  handoffId: string;
  createdAt: string;
  sourceAccount: string;
  sourceProvider: string;
  cwd: string;
  objective: string;
  changedFiles: string[];
  commandsRun: string[];
  verification: VerificationStatus;
  nextAction: string;
  context: string;
};

const MAX_HANDOFF_BYTES = 12_288;
const handoffType = 'launcher-compact-handoff';
const SECRET_PATTERN = /\b(?:sk-[A-Za-z0-9_-]{16,}|ya29\.[A-Za-z0-9_-]{16,}|gh[ps]_[A-Za-z0-9]{20,}|Bearer\s+[A-Za-z0-9._-]{16,})\b/g;

function redactSensitive(text: string): string {
  return text.replace(SECRET_PATTERN, '[REDACTED]');
}

function writeJsonAtomic(targetPath: string, data: unknown): void {
  mkdirSync(dirname(targetPath), { recursive: true });
  const stagedPath = `${targetPath}.${process.pid}.${Date.now()}.tmp`;
  writeFileSync(stagedPath, `${JSON.stringify(data, null, 2)}\n`);
  renameSync(stagedPath, targetPath);
}

export type SessionEntryInput = {
  type?: string;
  summary?: string;
  customType?: string;
  content?: unknown;
  details?: unknown;
  message?: {
    role?: string;
    content?: unknown;
    toolName?: string;
    isError?: boolean;
    stopReason?: string;
  };
};

function extractTextBlocks(content: unknown): string[] {
  if (typeof content === 'string') return [content];
  if (!Array.isArray(content)) return [];
  const parts: string[] = [];
  for (const item of content) {
    if (!item || typeof item !== 'object') continue;
    const block = item as { type?: string; text?: string };
    if (block.type === 'text' && typeof block.text === 'string') parts.push(block.text);
  }
  return parts;
}

function extractToolCalls(content: unknown): Array<{ name: string; args: Record<string, unknown> }> {
  if (!Array.isArray(content)) return [];
  const calls: Array<{ name: string; args: Record<string, unknown> }> = [];
  for (const item of content) {
    if (!item || typeof item !== 'object') continue;
    const block = item as { type?: string; name?: string; arguments?: Record<string, unknown>; input?: Record<string, unknown> };
    if (block.type === 'toolCall' || block.type === 'tool_use') {
      const name = typeof block.name === 'string' ? block.name : '';
      const args = block.arguments ?? block.input ?? {};
      if (name) calls.push({ name, args });
    }
  }
  return calls;
}

/** Build a compact, secret-redacted continuation packet from Pi session entries (Ocean handoff contract). */
export function buildCompactHandoff(
  entries: readonly SessionEntryInput[],
  meta: {
    sourceAccount: string;
    sourceProvider: string;
    cwd: string;
    nextAction?: string;
  },
): CompactHandoff {
  const turns: ExternalTurn[] = [];
  let summary: string | undefined;
  let summaryLabel: string | undefined;
  let previousAction: string | undefined;
  let afterSummary = 0;
  const changed = new Set<string>();
  const commands: string[] = [];
  let sawVerificationRun = false;
  let sawVerificationFail = false;

  for (const entry of entries) {
    const details = entry.type === 'custom_message' && entry.customType === handoffType
      ? entry.details as Partial<Pick<CompactHandoff, 'context' | 'nextAction'>> | undefined : undefined;
    const savedContext = entry.type === 'compaction' ? entry.summary
      : entry.type === 'custom_message' && entry.customType === summaryType ? entry.content : details?.context;
    if (typeof details?.nextAction === 'string') previousAction = details.nextAction;
    if (typeof savedContext === 'string' && savedContext.trim()) {
      summary = redactSensitive(savedContext.trim());
      summaryLabel = entry.type === 'compaction' ? undefined : '';
      afterSummary = turns.length;
    }
    const msg = entry.message;
    if (!msg) continue;
    if (msg.role === 'user' || (msg.role === 'assistant' && msg.stopReason !== 'error' && msg.stopReason !== 'aborted')) {
      const text = redactSensitive(extractTextBlocks(msg.content).join('\n').trim());
      if (text) turns.push({ role: msg.role, text });
    }
    if (msg.role === 'assistant') {
      for (const call of extractToolCalls(msg.content)) {
        const lower = call.name.toLowerCase();
        if ((lower === 'edit' || lower === 'write') && typeof call.args.path === 'string') {
          changed.add(call.args.path);
        }
        if ((lower === 'bash' || lower === 'powershell' || lower === 'run_command') && typeof call.args.command === 'string') {
          const cmd = redactSensitive(call.args.command.replace(/\s+/g, ' ').trim()).slice(0, 140);
          if (cmd) commands.push(cmd);
          if (/\b(test|pytest|vitest|lint|tsc|check|build)\b/i.test(cmd)) sawVerificationRun = true;
        }
      }
    }
    if (msg.role === 'toolResult') {
      const toolName = (msg.toolName ?? '').toLowerCase();
      if ((toolName === 'bash' || toolName === 'powershell' || toolName === 'run_command') && msg.isError) {
        if (sawVerificationRun) sawVerificationFail = true;
      }
    }
  }

  const userPrompts = turns.slice(afterSummary).filter((turn) => turn.role === 'user');
  const objective = (userPrompts[0]?.text ?? 'Continue the saved Pi work.').slice(0, 400);
  const latestPrompt = userPrompts.at(-1)?.text.slice(0, 300);
  const verification: VerificationStatus = !sawVerificationRun ? 'not_proven' : sawVerificationFail ? 'blocked' : 'proven';
  const defaultNext = meta.nextAction?.trim() || latestPrompt || previousAction || 'Review the state above and continue.';

  return {
    handoffId: `handoff-${randomUUID().slice(0, 12)}`,
    createdAt: new Date().toISOString(),
    sourceAccount: meta.sourceAccount,
    sourceProvider: meta.sourceProvider,
    cwd: meta.cwd,
    objective,
    changedFiles: [...changed].slice(-25),
    commandsRun: commands.slice(-10),
    verification,
    nextAction: redactSensitive(defaultNext).slice(0, 400),
    context: turns.length || summary ? continuationContext({ turns, summary, afterSummary }, summaryLabel) : '',
  };
}

/** Render a bounded Markdown prompt packet (capped under `MAX_HANDOFF_BYTES`) from a handoff record. */
export function formatHandoffPrompt(handoff: CompactHandoff): string {
  const lines = [
    `## Session Handoff (${handoff.handoffId})`,
    `- **From**: ${handoff.sourceAccount} (${handoff.sourceProvider})`,
    `- **Workspace**: ${handoff.cwd}`,
    `- **Verification**: ${handoff.verification}`,
    `- **Objective**: ${handoff.objective}`,
  ];
  if (handoff.changedFiles.length) {
    lines.push('', '### Changed files', ...handoff.changedFiles.map((file) => `- ${file}`));
  }
  if (handoff.commandsRun.length) {
    lines.push('', '### Recent commands', ...handoff.commandsRun.map((cmd) => `- \`${cmd}\``));
  }
  lines.push('', '### Next action', handoff.nextAction);
  if (handoff.context) lines.push('', handoff.context);
  const bytes = Buffer.from(lines.join('\n'));
  if (bytes.length <= MAX_HANDOFF_BYTES) return bytes.toString();
  const marker = '\n\n[Middle omitted to fit handoff]\n\n';
  const half = Math.floor((MAX_HANDOFF_BYTES - Buffer.byteLength(marker)) / 2) - 3;
  return `${bytes.toString('utf8', 0, half)}${marker}${bytes.toString('utf8', bytes.length - half)}`;
}

/** Persist a structured handoff packet and bounded Markdown file under `~/.pi/agent/launcher-handoffs/`. */
export function saveCompactHandoff(sharedDir: string, handoff: CompactHandoff): { jsonPath: string; markdownPath: string; prompt: string } {
  const dir = join(sharedDir, 'launcher-handoffs');
  mkdirSync(dir, { recursive: true });
  const jsonPath = join(dir, `${handoff.handoffId}.json`);
  const markdownPath = join(dir, `${handoff.handoffId}.md`);
  const prompt = formatHandoffPrompt(handoff);
  writeJsonAtomic(jsonPath, handoff);
  writeFileSync(markdownPath, `${prompt}\n`);
  return { jsonPath, markdownPath, prompt };
}

export function saveHandoffSession(directory: string, handoff: CompactHandoff): string {
  const id = randomUUID();
  const timestamp = new Date().toISOString();
  const contextId = randomUUID();
  const path = join(directory, `${timestamp.replace(/[:.]/g, '-')}_${id}.jsonl`);
  const entries = [
    { type: 'session', version: 3, id, timestamp, cwd: handoff.cwd },
    { type: 'custom_message', customType: handoffType, id: contextId, parentId: null,
      timestamp, content: formatHandoffPrompt(handoff), display: true, details: { context: handoff.context, nextAction: handoff.nextAction } },
    { type: 'session_info', id: randomUUID(), parentId: contextId, timestamp, name: `Handoff: ${historyTitle(handoff.objective)}` },
  ];
  mkdirSync(directory, { recursive: true });
  writeFileSync(path, `${entries.map((entry) => JSON.stringify(entry)).join('\n')}\n`, { flag: 'wx', mode: 0o600 });
  return path;
}

/** Load the latest saved handoff packet from `~/.pi/agent/launcher-handoffs/`, if any. */
export function loadLatestHandoff(sharedDir: string): CompactHandoff | undefined {
  const dir = join(sharedDir, 'launcher-handoffs');
  if (!existsSync(dir)) return undefined;
  const files = readdirSync(dir)
    .filter((name) => name.endsWith('.json'))
    .sort()
    .reverse();
  if (!files.length) return undefined;
  try {
    return JSON.parse(readFileSync(join(dir, files[0]), 'utf8')) as CompactHandoff;
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code === 'ENOENT') return undefined;
    return undefined;
  }
}
