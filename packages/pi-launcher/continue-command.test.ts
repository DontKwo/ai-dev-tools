import assert from 'node:assert/strict';
import { test } from 'node:test';
import type { ExtensionAPI, ExtensionCommandContext, SlashCommandInfo } from '@earendil-works/pi-coding-agent';
import continueCommand from './continue-command.ts';

type Handler = (args: string, ctx: ExtensionCommandContext) => Promise<void>;
type Command = { handler: Handler };
type CommandInfo = Pick<SlashCommandInfo, 'name' | 'source'>;
type Harness = { invoke: (args: string) => Promise<void>; sent: string[]; alerts: string[] };

function harness(commands: CommandInfo[]): Harness {
  let handler: Handler | undefined;
  const sent: string[] = [];
  const alerts: string[] = [];
  const ctx = { ui: { notify: (text: string): void => { alerts.push(text); } } } as ExtensionCommandContext;
  continueCommand({
    registerCommand(name: string, options: Command): void {
      assert.equal(name, 'continue');
      handler = options.handler;
    },
    getCommands: (): CommandInfo[] => commands,
    sendUserMessage(text: string, options: object): void {
      assert.deepEqual(options, { expandPromptTemplates: true, deliverAs: 'followUp' });
      sent.push(text);
    },
  } as ExtensionAPI);
  return {
    invoke: async (args: string): Promise<void> => {
      assert.ok(handler);
      await handler(args, ctx);
    },
    sent,
    alerts,
  };
}

test('continue dispatches the native skill with a request', async (): Promise<void> => {
  const probe = harness([{ name: 'skill:continue', source: 'skill' }]);
  await probe.invoke('');
  await probe.invoke('  Check outstanding tests.  ');
  assert.deepEqual(probe.sent, [
    '/skill:continue Resume the unfinished task in this session.',
    '/skill:continue Check outstanding tests.',
  ]);
  assert.deepEqual(probe.alerts, []);
});

test('continue reports a missing skill without starting an agent turn', async (): Promise<void> => {
  const probe = harness([]);
  await probe.invoke('');
  assert.deepEqual(probe.sent, []);
  assert.match(probe.alerts[0], /Continue skill not loaded/);
});
