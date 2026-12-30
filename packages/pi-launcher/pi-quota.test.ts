import assert from 'node:assert/strict';
import { test } from 'node:test';
import piQuota, { findCodexSolModel, findHydrogenModel, shouldPreemptQuota } from './pi-quota.ts';

type TestModel = { provider: string; id: string; name: string };

async function runSessionStart(env: Record<string, string | undefined>, options: {
  reason: 'startup' | 'new' | 'resume';
  available: TestModel[];
  initialModel?: TestModel;
  initialThinking: string;
}): Promise<{ selectedModel?: TestModel; thinkingLevel: string }> {
  const saved = new Map<string, string | undefined>();
  for (const [key, value] of Object.entries(env)) {
    saved.set(key, process.env[key]);
    if (value === undefined) delete process.env[key];
    else process.env[key] = value;
  }
  try {
    let currentModel = options.initialModel;
    let thinkingLevel = options.initialThinking;
    const handlers = new Map<string, ((event: unknown, ctx: unknown) => Promise<void> | void)[]>();
    const fakePi = {
      on(event: string, handler: (event: unknown, ctx: unknown) => Promise<void> | void): void {
        const list = handlers.get(event) ?? [];
        list.push(handler);
        handlers.set(event, list);
      },
      async setModel(model: TestModel): Promise<boolean> {
        currentModel = model;
        return true;
      },
      getThinkingLevel(): string { return thinkingLevel; },
      setThinkingLevel(level: string): void { thinkingLevel = level; },
    };
    piQuota(fakePi as unknown as Parameters<typeof piQuota>[0]);
    const ctx = {
      get model(): TestModel | undefined { return currentModel; },
      hasUI: false,
      modelRegistry: { getAvailable: (): TestModel[] => options.available },
      ui: { notify(): void {} },
    };
    for (const handler of handlers.get('session_start') ?? []) {
      await handler({ reason: options.reason }, ctx);
    }
    return { selectedModel: currentModel, thinkingLevel };
  } finally {
    for (const [key, prev] of saved) {
      if (prev === undefined) delete process.env[key];
      else process.env[key] = prev;
    }
  }
}

test('model matchers resolve Hydrogen and GPT-6.2 Sol accurately', (): void => {
  const agyModels: TestModel[] = [
    { provider: 'antigravity-acp-cli', id: 'gemini-4-neon', name: 'Gemini Neon' },
    { provider: 'antigravity-acp-cli', id: 'gemini-helium', name: 'Gemini Helium' },
    { provider: 'antigravity-acp-cli', id: 'gemini-4-hydrogen', name: 'Gemini Hydrogen' },
  ];
  assert.equal(findHydrogenModel(agyModels)?.id, 'gemini-4-hydrogen');
  assert.equal(findHydrogenModel([{ id: 'gemini-4-hydrogen-high', name: 'Gemini Hydrogen (High)' }])?.id, 'gemini-4-hydrogen-high');

  const codexModels: TestModel[] = [
    { provider: 'openai-codex', id: 'gpt-6-luna', name: 'GPT-6 Luna' },
    { provider: 'openai-codex', id: 'gpt-6.2-sol', name: 'GPT-6.2 Sol' },
  ];
  assert.equal(findCodexSolModel(codexModels)?.id, 'gpt-6.2-sol');
});

test('always selects Hydrogen High for Antigravity and Sol 6.2 High for Codex on startup and /new', async (): Promise<void> => {
  const agyModels: TestModel[] = [
    { provider: 'antigravity-acp-cli', id: 'gemini-4-neon', name: 'Gemini Neon' },
    { provider: 'antigravity-acp-cli', id: 'gemini-helium-high', name: 'Gemini Helium (High)' },
    { provider: 'antigravity-acp-cli', id: 'gemini-4-hydrogen', name: 'Gemini Hydrogen' },
  ];
  for (const reason of ['startup', 'new'] as const) {
    const res = await runSessionStart({
      AGENT_LAUNCHER_PI_PROVIDER: 'antigravity-acp-cli',
      AGENT_LAUNCHER_PI_ANTIGRAVITY_DEFAULT: '1',
      AGENT_LAUNCHER_PI_CODEX_DEFAULT: undefined,
      AGENT_LAUNCHER_PI_TASK: undefined,
      AGENT_LAUNCHER_PI_MODEL: undefined,
      AGENT_LAUNCHER_PI_HANDOFF: undefined,
    }, { reason, available: agyModels, initialModel: agyModels[0], initialThinking: 'medium' });
    assert.equal(res.selectedModel?.id, 'gemini-4-hydrogen');
    assert.equal(res.thinkingLevel, 'high');
  }

  // Even when Hydrogen is already selected with xhigh/low, effort is forced to high
  const agyAlready = await runSessionStart({
    AGENT_LAUNCHER_PI_PROVIDER: 'antigravity-acp-cli',
    AGENT_LAUNCHER_PI_ANTIGRAVITY_DEFAULT: '1',
    AGENT_LAUNCHER_PI_TASK: undefined,
    AGENT_LAUNCHER_PI_HANDOFF: undefined,
  }, { reason: 'startup', available: agyModels, initialModel: agyModels[2], initialThinking: 'xhigh' });
  assert.equal(agyAlready.selectedModel?.id, 'gemini-4-hydrogen');
  assert.equal(agyAlready.thinkingLevel, 'high');

  const codexModels: TestModel[] = [
    { provider: 'openai-codex', id: 'gpt-6-luna', name: 'GPT-6 Luna' },
    { provider: 'openai-codex', id: 'gpt-6.2-sol', name: 'GPT-6.2 Sol' },
  ];
  for (const reason of ['startup', 'new'] as const) {
    const res = await runSessionStart({
      AGENT_LAUNCHER_PI_PROVIDER: 'openai-codex',
      AGENT_LAUNCHER_PI_CODEX_DEFAULT: '1',
      AGENT_LAUNCHER_PI_ANTIGRAVITY_DEFAULT: undefined,
      AGENT_LAUNCHER_PI_TASK: undefined,
      AGENT_LAUNCHER_PI_HANDOFF: undefined,
    }, { reason, available: codexModels, initialModel: codexModels[0], initialThinking: 'low' });
    assert.equal(res.selectedModel?.id, 'gpt-6.2-sol');
    assert.equal(res.thinkingLevel, 'high');
  }

  // Cross-agent resume/handoff where previous session had no model in the target provider still enforces high effort
  const crossResume = await runSessionStart({
    AGENT_LAUNCHER_PI_PROVIDER: 'openai-codex',
    AGENT_LAUNCHER_PI_CODEX_DEFAULT: undefined,
    AGENT_LAUNCHER_PI_ANTIGRAVITY_DEFAULT: undefined,
    AGENT_LAUNCHER_PI_TASK: undefined,
    AGENT_LAUNCHER_PI_HANDOFF: undefined,
  }, { reason: 'startup', available: codexModels, initialModel: undefined, initialThinking: 'low' });
  assert.equal(crossResume.selectedModel?.id, 'gpt-6.2-sol');
  assert.equal(crossResume.thinkingLevel, 'high');

  assert.equal(shouldPreemptQuota({ fiveHour: 85, weekly: 40 }), false);
  assert.equal(shouldPreemptQuota({ fiveHour: 92, weekly: 40 }), true);
  assert.equal(shouldPreemptQuota({ fiveHour: 10, weekly: 95 }), true);
});
