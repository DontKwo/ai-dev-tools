import assert from 'node:assert/strict';
import { test } from 'node:test';
import { bareSkillCommands, expandSkillAlias, parseCompact, promptAutocomplete, runAfterCompaction } from './prompt-commands.ts';

test('the active autocomplete provider includes described launcher commands and retains native argument completion', (): void => {
  const levels = (): { value: string }[] => [{ value: 'low' }];
  const { visible, aliases } = promptAutocomplete([
    { name: 'settings', description: 'Open settings menu' }, { name: 'mcp' },
    { name: 'accounts', description: 'A colliding prompt' },
    { name: 'thinking', getArgumentCompletions: levels },
    { name: 'skill:accounts', description: 'Account skill' },
  ]);
  for (const name of ['account', 'accounts', 'doctor', 'effort', 'compact', 'debug', 'arminsayshi', 'dementedelves', 'settings', 'thinking', 'mcp', 'accounts-skill']) {
    const matches = visible.filter((command) => command.name === name);
    assert.equal(matches.length, 1, name);
    assert.ok(matches[0].description);
  }
  assert.match(visible.find(({ name }) => name === 'accounts')?.description ?? '', /Manage linked accounts/);
  assert.equal(visible.some(({ name }) => name.startsWith('skill:')), false);
  assert.equal(expandSkillAlias('/accounts-skill', aliases), '/skill:accounts');
  assert.equal(visible.find(({ name }) => name === 'effort')?.getArgumentCompletions, levels);
});

test('bare skills retain descriptions, arguments and native command precedence', (): void => {
  const commands = [
    { name: 'continue', description: 'Managed continuation' }, { name: 'settings' },
    { name: 'skill:continue' }, { name: 'skill:settings', description: 'Read the skill' },
    { name: 'skill:settings-skill' }, { name: 'skill:sculta-3d' }, { name: 'skill:ui-redesign' },
  ];
  const { visible, aliases } = bareSkillCommands(commands);
  assert.deepEqual(visible.map(({ name }) => name), ['continue', 'settings', 'settings-skill-2', 'settings-skill', 'sculta-3d', 'ui-redesign']);
  assert.equal(visible[2].description, 'Read the skill');
  assert.equal(expandSkillAlias('/settings', aliases), '/settings');
  assert.equal(expandSkillAlias('/continue check tests', aliases), '/continue check tests');
  assert.equal(expandSkillAlias('/settings-skill-2', aliases), '/skill:settings');
  assert.equal(expandSkillAlias('/ui-redesign\nfirst\nsecond', aliases), '/skill:ui-redesign first\nsecond');
  assert.equal(expandSkillAlias('/sculta-3d', aliases), '/skill:sculta-3d');
  assert.equal(expandSkillAlias('/unknown', aliases), '/unknown');
  const reloaded = bareSkillCommands([{ name: 'skill:later' }]);
  assert.equal(expandSkillAlias('/sculta-3d', reloaded.aliases), '/sculta-3d');
  assert.equal(expandSkillAlias('/later', reloaded.aliases), '/skill:later');
});

test('compact accepts a command or text as a follow-up and explicit summary instructions', (): void => {
  for (const [input, expected] of [
    ['/compaction foo', undefined], ['/compact', { summary: undefined }],
    ['/compact /continue run tests', { followUp: '/continue run tests' }],
    ['/compact\n/continue\nkeep going', { followUp: '/continue\nkeep going' }],
    ['/compact inspect the diff', { followUp: 'inspect the diff' }],
    ['/compact --summary keep decisions', { summary: 'keep decisions' }],
  ] as const) assert.deepEqual(parseCompact(input), expected);
});

test('follow-up waits for a saved compaction and is skipped on failure or cancellation', async (): Promise<void> => {
  const log: string[] = [];
  const ready = Promise.withResolvers<void>();
  const compact = async (): Promise<void> => { log.push('start'); await ready.promise; log.push('saved'); };
  const send = async (text: string): Promise<void> => { log.push(text); };
  const pending = runAfterCompaction('/continue', compact, send);
  assert.deepEqual(log, ['start']);
  ready.resolve();
  await pending;
  assert.deepEqual(log, ['start', 'saved', '/continue']);
  for (const reason of ['Nothing to compact', 'Compaction cancelled']) {
    await assert.rejects(runAfterCompaction('do not send', async (): Promise<never> => { throw new Error(reason); }, send), { message: reason });
    assert.equal(log.at(-1), '/continue');
  }
});
