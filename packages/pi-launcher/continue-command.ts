import type { ExtensionAPI } from '@earendil-works/pi-coding-agent';

export default function continueCommand(pi: ExtensionAPI): void {
  pi.registerCommand('continue', {
    description: 'Resume interrupted work using the continue skill',
    handler: async (args, ctx) => {
      if (!pi.getCommands().some(({ name, source }) => name === 'skill:continue' && source === 'skill')) {
        ctx.ui.notify('Continue skill not loaded. Enable skills or run adt pi setup --profile-only, then /reload.', 'error');
        return;
      }
      const request = args.trim() || 'Resume the unfinished task in this session.';
      pi.sendUserMessage(`/skill:continue ${request}`, { expandPromptTemplates: true, deliverAs: 'followUp' });
    },
  });
}
