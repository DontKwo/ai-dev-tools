import type { SlashCommand as Command } from '@earendil-works/pi-tui';

const managedCommands: readonly Command[] = [
  { name: 'account', description: 'Show the active Pi account', argumentHint: '[manage]' },
  { name: 'accounts', description: 'Manage linked accounts: add, rename, remove or reconnect' },
  { name: 'doctor', description: 'Audit account health and MCP tool schema cost' },
  { name: 'effort', description: 'Set model reasoning effort', argumentHint: '<level>' },
  { name: 'compact', description: 'Compact, then run a prompt or slash command', argumentHint: '[prompt | /command | --summary instructions]' },
  { name: 'debug', description: 'Write a terminal debug snapshot' },
  { name: 'arminsayshi', description: 'Play the Armin greeting' },
  { name: 'dementedelves', description: 'Show the Demented Delves announcement' },
];
type Compact = { summary?: string; followUp?: string };

export function bareSkillCommands<T extends Command>(commands: readonly T[]): { visible: T[]; aliases: Map<string, string> } {
  const prefix = 'skill:';
  const native = new Set(commands.filter(({ name }) => !name.startsWith(prefix)).map(({ name }) => name));
  const reserved = new Set(commands.map(({ name }) => name.startsWith(prefix) ? name.slice(prefix.length) : name));
  const aliases = new Map<string, string>();
  const visible = commands.flatMap((command): T[] => {
    if (!command.name.startsWith(prefix)) return [command];
    const skill = command.name.slice(prefix.length);
    if (skill === 'continue' && native.has(skill)) return [];
    let name = skill;
    if (native.has(name)) {
      name = `${skill}-skill`;
      for (let i = 2; reserved.has(name); i += 1) name = `${skill}-skill-${i}`;
    }
    reserved.add(name);
    aliases.set(name, command.name);
    return [{ ...command, name }];
  });
  return { visible, aliases };
}

export function promptAutocomplete(commands: readonly Command[]): ReturnType<typeof bareSkillCommands<Command>> {
  const managedNames = new Set(managedCommands.map(({ name }) => name));
  const defaults = new Map(commands.map((command) => [command.name, command]));
  const entries = managedCommands.map((command) => ({
    ...defaults.get(command.name === 'effort' ? 'thinking' : command.name), ...command,
  }));
  const result = bareSkillCommands([...entries, ...commands.filter(({ name }) => !managedNames.has(name))]);
  return { ...result, visible: result.visible.map((command) => command.description ? command : { ...command, description: 'Run this command' }) };
}

export function expandSkillAlias(text: string, aliases: ReadonlyMap<string, string>): string {
  const match = /^\/(\S+)(?:\s+([\s\S]*))?$/.exec(text);
  const name = match && aliases.get(match[1]);
  return name ? `/${name}${match[2] ? ` ${match[2]}` : ''}` : text;
}

export function parseCompact(text: string): Compact | undefined {
  const command = /^\/compact(?:\s+([\s\S]*))?$/.exec(text.trim());
  if (!command) return undefined;
  const rest = command[1]?.trim();
  if (!rest) return { summary: undefined };
  const summary = /^--summary(?:\s+([\s\S]*))?$/.exec(rest);
  return summary ? { summary: summary[1] } : { followUp: rest };
}

export async function runAfterCompaction(followUp: string, compact: () => Promise<unknown>, submit: (text: string) => Promise<void>): Promise<void> {
  await compact();
  await submit(followUp);
}
