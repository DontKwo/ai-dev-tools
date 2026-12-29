import { registerAntigravityAcp } from 'pi-antigravity-acp-provider/extensions/index.ts';
import { AntigravityAcpConnection } from 'pi-antigravity-acp-provider/src/acp/connection.ts';
import { QUESTION_TOOL_NAME } from 'pi-antigravity-acp-provider/src/constants.ts';
import { projectModels } from 'pi-antigravity-acp-provider/src/models.ts';
import { acquireSharedRuntime, releaseSharedRuntime } from 'pi-antigravity-acp-provider/src/shared-runtime.ts';
import { googleEnvironment } from './google-environment.ts';
import { answerQuestionForm } from './question-form.ts';

export default async function registerProfile(pi: Parameters<typeof registerAntigravityAcp>[0]): Promise<void> {
  const folder = process.env.AGENT_LAUNCHER_AGY_HOME;
  const roster = process.env.AGENT_LAUNCHER_AGY_MODELS;
  if (!folder || !roster || !process.env.AGY_ACP_CLI) throw new Error('Select an Antigravity account with pi -b.');
  // Pi keeps the real home for global resources. Only agy gets the selected account's home.
  const shared = acquireSharedRuntime((options) => new AntigravityAcpConnection({
    ...options, env: googleEnvironment(folder, options.env),
  }));
  try {
    const entries = JSON.parse(roster) as Parameters<typeof projectModels>[0];
    // Preserve the exact model and effort IDs exposed by the selected agy profile.
    const models = entries.flatMap((entry) => projectModels([entry]))
      .map((model) => ({ ...model, provider: shared.provider.id }));
    shared.provider.getModels = () => models;
    shared.provider.refreshModels = undefined;
    const rawRegisterTool = pi.registerTool.bind(pi);
    type ToolDef = Parameters<typeof rawRegisterTool>[0];
    type ExecuteArgs = Parameters<ToolDef['execute']>;
    const wrappedPi = new Proxy(pi, {
      get(target: typeof pi, prop: string | symbol): unknown {
        if (prop === 'registerTool') {
          return (tool: ToolDef): ReturnType<typeof rawRegisterTool> => {
            if (tool.name !== QUESTION_TOOL_NAME) return rawRegisterTool(tool);
            return rawRegisterTool({
              ...tool,
              async execute(
                _toolCallId: ExecuteArgs[0],
                params: ExecuteArgs[1],
                signal: ExecuteArgs[2],
                _onUpdate: ExecuteArgs[3],
                ctx: ExecuteArgs[4],
              ): ReturnType<ToolDef['execute']> {
                const requestId = (params as { requestId: string }).requestId;
                const form = shared.runtime.getQuestion(requestId);
                if (!form) throw new Error('This Antigravity question is missing, expired, or already answered');
                const response = ctx.hasUI ? await answerQuestionForm(form, ctx.ui, signal) : { action: 'cancel' as const };
                return { content: [{ type: 'text', text: JSON.stringify(response) }], details: response };
              },
            });
          };
        }
        const value = Reflect.get(target, prop, target);
        return typeof value === 'function' ? value.bind(target) : value;
      },
    });
    registerAntigravityAcp(wrappedPi);
  } finally {
    await releaseSharedRuntime(shared, 'quit');
  }
}
