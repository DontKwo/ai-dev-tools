import type { CreateElicitationResponse, ElicitationContentValue, ElicitationSchema } from '@agentclientprotocol/sdk/unstable';
import type { ExtensionContext } from '@earendil-works/pi-coding-agent';
import { Value } from 'typebox/value';

export interface QuestionForm {
  message: string;
  schema: ElicitationSchema;
}

type Field = Record<string, unknown>;
type Choice = { value: string | boolean; label: string };
export type QuestionUi = Pick<ExtensionContext['ui'], 'select' | 'input' | 'notify'>;

export const OTHER_ANSWER_OPTION = 'Other (type a custom answer)';

function questionChoices(field: Field): Choice[] | undefined {
  if (field.type === 'boolean') return [{ value: true, label: 'Yes' }, { value: false, label: 'No' }];
  if (Array.isArray(field.enum) && field.enum.every((value) => typeof value === 'string')) {
    return field.enum.map((value) => ({ value, label: value }));
  }
  const variants = field.oneOf ?? field.anyOf;
  if (!Array.isArray(variants) || !variants.every((item) => item && typeof (item as Field).const === 'string')) return undefined;
  return variants.map((item) => {
    const entry = item as Field;
    return { value: String(entry.const), label: String(entry.title ?? entry.const) };
  });
}

function fieldTitle(form: QuestionForm, name: string, field: Field): string {
  const description = typeof field.description === 'string' && field.description ? `\n${field.description}` : '';
  return `Antigravity: ${form.message}\n\n${String(field.title ?? name)}${description}`;
}

function optionalOtherPair(
  properties: Record<string, unknown>,
  requiredFields: string[],
  name: string,
): { otherName: string; otherField: Field } | undefined {
  const otherName = `${name}_other`;
  const candidate = properties[otherName];
  if (!candidate || typeof candidate !== 'object' || requiredFields.includes(otherName)) return undefined;
  const otherField = candidate as Field;
  if (String(otherField.type) !== 'string') return undefined;
  return { otherName, otherField };
}

function formatSummary(form: QuestionForm, properties: Record<string, unknown>, content: Record<string, ElicitationContentValue>): string {
  return Object.entries(content).map(([key, value]) => {
    const schema = properties[key];
    const title = schema && typeof schema === 'object' ? String((schema as Field).title ?? key) : key;
    return `${title}: ${JSON.stringify(value)}`;
  }).join('\n');
}

async function promptSingleChoice(
  form: QuestionForm,
  name: string,
  field: Field,
  choices: Choice[],
  required: boolean,
  hasOther: boolean,
  ui: QuestionUi,
  options?: { signal?: AbortSignal },
): Promise<{ kind: 'cancel' } | { kind: 'skip' } | { kind: 'other' } | { kind: 'value'; value: ElicitationContentValue }> {
  const labels = choices.map((choice, index) => `${index + 1}. ${choice.label}`);
  if (hasOther) labels.push(OTHER_ANSWER_OPTION);
  if (!required) labels.push('Skip');
  const selected = await ui.select(fieldTitle(form, name, field), labels, options);
  if (selected === undefined) return { kind: 'cancel' };
  if (hasOther && selected === OTHER_ANSWER_OPTION) return { kind: 'other' };
  if (!required && selected === 'Skip') return { kind: 'skip' };
  const value = choices[labels.indexOf(selected)]?.value;
  return value === undefined ? { kind: 'cancel' } : { kind: 'value', value };
}

async function promptMultiChoice(
  form: QuestionForm,
  name: string,
  field: Field,
  choices: Choice[],
  required: boolean,
  hasOther: boolean,
  ui: QuestionUi,
  options?: { signal?: AbortSignal },
): Promise<{ kind: 'cancel' } | { kind: 'skip' } | { kind: 'other' } | { kind: 'value'; value: string[] }> {
  const picked = new Set<number>();
  const title = fieldTitle(form, name, field);
  for (;;) {
    const labels = choices.map((choice, index) => `${picked.has(index) ? '[x]' : '[ ]'} ${index + 1}. ${choice.label}`);
    if (hasOther) labels.push(OTHER_ANSWER_OPTION);
    labels.push('Done');
    if (!required) labels.push('Skip');
    const selected = await ui.select(title, labels, options);
    if (selected === undefined) return { kind: 'cancel' };
    if (hasOther && selected === OTHER_ANSWER_OPTION) return { kind: 'other' };
    if (!required && selected === 'Skip') return { kind: 'skip' };
    if (selected === 'Done') {
      return { kind: 'value', value: [...picked].sort((a, b) => a - b).map((index) => String(choices[index]!.value)) };
    }
    const index = labels.indexOf(selected);
    if (index < 0 || index >= choices.length) return { kind: 'cancel' };
    if (picked.has(index)) picked.delete(index);
    else picked.add(index);
  }
}

export async function answerQuestionForm(
  form: QuestionForm,
  ui: QuestionUi,
  signal?: AbortSignal,
): Promise<CreateElicitationResponse> {
  const options = signal ? { signal } : undefined;
  const properties = (form.schema.properties ?? {}) as Record<string, unknown>;
  const requiredFields = form.schema.required ?? [];
  try {
    for (;;) {
      const content: Record<string, ElicitationContentValue> = Object.create(null);
      const skippedFields = new Set<string>();
      for (const [name, schema] of Object.entries(properties)) {
        if (signal?.aborted) return { action: 'cancel' };
        if (skippedFields.has(name)) continue;
        const field = schema as Field;
        const required = requiredFields.includes(name);
        const pair = optionalOtherPair(properties, requiredFields, name);
        const choices = questionChoices(field);
        const arrayItems = field.type === 'array' ? (field.items as Field | undefined) : undefined;
        const arrayChoices = arrayItems ? questionChoices(arrayItems) : undefined;

        if (choices || arrayChoices) {
          for (;;) {
            const outcome = choices
              ? await promptSingleChoice(form, name, field, choices, required, Boolean(pair), ui, options)
              : await promptMultiChoice(form, name, field, arrayChoices!, required, Boolean(pair), ui, options);
            if (signal?.aborted || outcome.kind === 'cancel') return { action: 'cancel' };
            if (pair) skippedFields.add(pair.otherName);
            if (outcome.kind === 'skip') break;
            if (outcome.kind === 'other' && pair) {
              const otherText = await ui.input(fieldTitle(form, pair.otherName, pair.otherField), 'Enter your answer', options);
              if (signal?.aborted || otherText === undefined) return { action: 'cancel' };
              if (otherText.trim() !== '') {
                content[pair.otherName] = otherText;
                if (required && choices?.length) {
                  const candidate = { ...content };
                  if (!Value.Check(form.schema, candidate) && choices[0]) content[name] = choices[0].value;
                }
                break;
              }
              if (!required) break;
              ui.notify('Please enter an answer or choose one of the listed options.', 'warning');
              continue;
            }
            if (outcome.kind === 'value' && Value.Check(field, outcome.value)) {
              content[name] = outcome.value;
              break;
            }
            ui.notify('The answer does not match the requested format. Please try again.', 'warning');
          }
          continue;
        }

        if (['string', 'number', 'integer'].includes(String(field.type))) {
          for (;;) {
            const placeholder = required ? 'Enter an answer' : 'Optional; leave empty to skip';
            const answer = await ui.input(fieldTitle(form, name, field), placeholder, options);
            if (signal?.aborted || answer === undefined) return { action: 'cancel' };
            const parsed = !required && answer === '' ? undefined
              : field.type === 'string' ? answer : answer.trim() === '' ? NaN : Number(answer);
            if (parsed === undefined && !required) break;
            if (parsed !== undefined && Value.Check(field, parsed)) {
              content[name] = parsed;
              break;
            }
            ui.notify('The answer does not match the requested format. Please try again.', 'warning');
          }
          continue;
        }
        return { action: 'cancel' };
      }

      const summary = formatSummary(form, properties, content);
      const decision = await ui.select(`Antigravity: ${form.message}\n\n${summary}`, ['Submit answers', 'Edit answers', 'Cancel'], options);
      if (signal?.aborted || decision === undefined || decision === 'Cancel') return { action: 'cancel' };
      if (decision === 'Submit answers') return { action: 'accept', content: { ...content } };
      if (decision !== 'Edit answers') return { action: 'cancel' };
    }
  } catch {
    return { action: 'cancel' };
  }
}
