import { existsSync, readFileSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import type { ExtensionAPI, ExtensionContext } from '@earendil-works/pi-coding-agent';
import { classifyQuotaError, type Recovery, type Windows } from './quota-recovery.ts';
import { readRecoveryMode } from './launcher-preferences.ts';

export const recoveryInput = 'Resume the Pi session interrupted by its account quota.';
export const isThirdPartyGoogleModel = (model: string): boolean => /^(claude|gpt)[-_.]/i.test(model);
const family = (model: string): string => model.toLowerCase().split(/[-_.]/)[0];
const fastModel = (model: string): boolean => /flash|mini|lite|nano|low/i.test(model);
const PROACTIVE_COMPACT_PERCENT = 78;
const PREEMPTIVE_QUOTA_PERCENT = 92;
const QUOTA_POLL_COOLDOWN_MS = 90_000;

function activeWindowsFromCache(sharedDir: string | undefined, cacheKey: string | undefined, driver: string | undefined, modelId: string | undefined): Windows | undefined {
  if (!sharedDir || !cacheKey) return undefined;
  const cacheFile = join(sharedDir, 'launcher-usage', `${cacheKey}.json`);
  if (!existsSync(cacheFile)) return undefined;
  try {
    const parsed = JSON.parse(readFileSync(cacheFile, 'utf8')) as {
      checkedAt?: number;
      quota?: { primary?: Windows; extra?: Array<{ label: string; windows: Windows }> };
    };
    if (!parsed.checkedAt || Date.now() - parsed.checkedAt > 5 * 60_000) return undefined;
    if (driver === 'antigravity' && modelId && isThirdPartyGoogleModel(modelId)) {
      return parsed.quota?.extra?.find((entry) => /claude|gpt/i.test(entry.label))?.windows ?? parsed.quota?.primary;
    }
    return parsed.quota?.primary;
  } catch {
    return undefined;
  }
}

export function shouldPreemptQuota(windows: Windows | undefined, threshold: number = PREEMPTIVE_QUOTA_PERCENT): boolean {
  if (!windows) return false;
  return (typeof windows.fiveHour === 'number' && windows.fiveHour >= threshold)
    || (typeof windows.weekly === 'number' && windows.weekly >= threshold);
}

/** Pick the Gemini Hydrogen model, preferring the high-capable tier. */
export function findHydrogenModel<T extends { id: string; name?: string }>(models: readonly T[]): T | undefined {
  return models.find(({ id }) => id === 'gemini-4-hydrogen')
    ?? models.find(({ id }) => id === 'gemini-4-hydrogen-high')
    ?? models.find(({ id }) => /hydrogen/i.test(id) && /high/i.test(id) && !/xhigh/i.test(id))
    ?? models.find(({ id, name }) => /hydrogen/i.test(id) || /hydrogen/i.test(name ?? ''));
}

/** Pick the Codex GPT-6.2 Sol model. */
export function findCodexSolModel<T extends { id: string; name?: string }>(models: readonly T[]): T | undefined {
  return models.find(({ id }) => id === 'gpt-6.2-sol')
    ?? models.find(({ id, name }) => /^gpt-6\.2-sol/i.test(id) || /sol\s*6\.2/i.test(name ?? ''));
}

export default function piQuota(pi: ExtensionAPI): void {
  const file = process.env.AGENT_LAUNCHER_PI_HANDOFF;
  const provider = process.env.AGENT_LAUNCHER_PI_PROVIDER;
  const useCodexDefault = process.env.AGENT_LAUNCHER_PI_CODEX_DEFAULT === '1';
  const useAntigravityDefault = process.env.AGENT_LAUNCHER_PI_ANTIGRAVITY_DEFAULT === '1';
  const preferredModel = process.env.AGENT_LAUNCHER_PI_MODEL;
  const googleGroup = process.env.AGENT_LAUNCHER_PI_GOOGLE_GROUP;
  const directory = process.env.AGENT_LAUNCHER_SHARED_DIR;
  const overrideMode = process.env.AGENT_LAUNCHER_PI_ON_LIMIT;
  const accountDriver = process.env.AGENT_LAUNCHER_ACCOUNT_DRIVER;
  const accountCacheKey = process.env.AGENT_LAUNCHER_ACCOUNT_CACHE_KEY;
  let interruptedTask = process.env.AGENT_LAUNCHER_PI_TASK;
  let shouldResume = Boolean(interruptedTask);
  let failure: ReturnType<typeof classifyQuotaError>;
  let lastProactiveCompactAt = 0;
  let lastQuotaCheckAt = 0;

  pi.on('session_start', async (event, ctx) => {
    if (!provider) return;
    const group = interruptedTask ? googleGroup : undefined;
    const models = ctx.modelRegistry.getAvailable().filter((model) => model.provider === provider && (
      !group || isThirdPartyGoogleModel(model.id) === (group === 'third-party')
    ));
    const comparable = interruptedTask && preferredModel ? models.find(({ id }) =>
      family(id) === family(preferredModel) && fastModel(id) === fastModel(preferredModel))
      ?? models.find(({ id }) => fastModel(id) === fastModel(preferredModel)) : undefined;
    const isFreshSession = event.reason === 'startup' || event.reason === 'new';
    const enforceAccountDefault = !interruptedTask && isFreshSession && (
      (provider === 'openai-codex' && useCodexDefault)
      || (provider !== 'openai-codex' && useAntigravityDefault)
    );
    const defaultModel = enforceAccountDefault
      ? (provider === 'openai-codex' ? findCodexSolModel(models) : findHydrogenModel(models))
      : undefined;
    const fallbackModel = provider === 'openai-codex' ? findCodexSolModel(models) : findHydrogenModel(models);
    const candidate = models.find(({ id }) => interruptedTask && id === preferredModel)
      ?? comparable
      ?? defaultModel
      ?? models.find(({ id }) => ctx.model?.provider === provider && id === ctx.model.id)
      ?? fallbackModel
      ?? models[0];
    const switchedProvider = !ctx.model || ctx.model.provider !== provider;
    if (candidate && (ctx.model?.provider !== provider || ctx.model.id !== candidate.id)) {
      if (await pi.setModel(candidate) && interruptedTask && ctx.hasUI) ctx.ui.notify(`Resuming with ${candidate.name}.`, 'info');
    }
    if ((enforceAccountDefault || switchedProvider) && pi.getThinkingLevel() !== 'high') {
      pi.setThinkingLevel('high');
    }
  });

  function handoff(ctx: ExtensionContext, limit: NonNullable<typeof failure>): boolean {
    if (directory && readRecoveryMode(directory, overrideMode) === 'off') return false;
    const sessionFile = ctx.sessionManager.getSessionFile();
    const task = interruptedTask ?? ctx.sessionManager.getBranch().findLast((entry) =>
      entry.type === 'message' && entry.message.role === 'user')?.id;
    if (!file || !sessionFile || !ctx.model || !task) return false;
    const recovery: Recovery = { ...limit, sessionFile, task, provider: ctx.model.provider, model: ctx.model.id };
    writeFileSync(file, JSON.stringify(recovery), { flag: 'wx' });
    ctx.shutdown();
    return true;
  }

  if (!file) return;
  pi.on('agent_end', (event) => {
    const reply = event.messages.findLast((message) => message.role === 'assistant');
    failure = reply?.role === 'assistant' && reply.stopReason === 'error' && reply.errorMessage
      ? classifyQuotaError(reply.errorMessage) : undefined;
  });

  pi.on('agent_settled', async (event, ctx) => {
    if (!event.aborted && failure) {
      handoff(ctx, failure);
    } else if (!event.aborted) {
      const now = Date.now();
      const ctxUsage = typeof ctx.getContextUsage === 'function' ? ctx.getContextUsage() : undefined;
      if (ctxUsage && typeof ctxUsage.percent === 'number' && ctxUsage.percent >= PROACTIVE_COMPACT_PERCENT && now - lastProactiveCompactAt > QUOTA_POLL_COOLDOWN_MS) {
        lastProactiveCompactAt = now;
        if (ctx.hasUI) ctx.ui.notify(`Context at ${Math.round(ctxUsage.percent)}%. Compacting proactively.`, 'info');
        await new Promise<void>((done) => ctx.compact({
          customInstructions: 'Preserve current objective, modified files, test results, and exact next steps.',
          onComplete: () => done(),
          onError: () => done(),
        }));
      }
      if (directory && readRecoveryMode(directory, overrideMode) === 'auto' && process.env.AGENT_LAUNCHER_PREEMPTIVE_QUOTA !== '0' && now - lastQuotaCheckAt >= QUOTA_POLL_COOLDOWN_MS) {
        lastQuotaCheckAt = now;
        const windows = activeWindowsFromCache(directory, accountCacheKey, accountDriver, ctx.model?.id);
        if (shouldPreemptQuota(windows)) {
          if (ctx.hasUI) ctx.ui.notify('Quota threshold reached (>=92%). Switching to next account cleanly.', 'warning');
          handoff(ctx, { kind: 'quota' });
        }
      }
    }
    interruptedTask = undefined;
    failure = undefined;
  });

  pi.on('input', async (event, ctx) => {
    if (!shouldResume || event.text !== recoveryInput) return { action: 'continue' };
    shouldResume = false;
    if (provider && ctx.model?.provider !== provider) throw new Error(`No available ${provider} model for the saved Pi session.`);
    if (ctx.hasUI) ctx.ui.notify('Compacting the saved session before continuing.', 'info');
    const error = await new Promise<Error | undefined>((done) => ctx.compact({
      customInstructions: 'Preserve the interrupted task, user requirements, completed changes, relevant files, and the exact next steps.',
      onComplete: () => done(undefined),
      onError: done,
    }));
    if (error && !/^(?:Nothing to compact|Already compacted)/i.test(error.message)) {
      const limit = classifyQuotaError(error.message);
      if (limit && handoff(ctx, limit)) return { action: 'handled' };
      throw new Error(`Saved session could not be compacted: ${error.message}`);
    }
    return { action: 'transform', text: '/skill:continue Resume the unfinished task in this session. Check the live workspace, preserve completed work, and finish the remaining verification.' };
  });
}
