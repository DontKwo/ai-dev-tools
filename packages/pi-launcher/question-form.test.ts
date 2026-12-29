import assert from 'node:assert/strict';
import { test } from 'node:test';
import { answerQuestionForm, OTHER_ANSWER_OPTION, type QuestionForm, type QuestionUi } from './question-form.ts';

function sampleForm(): QuestionForm {
  return {
    message: 'The agent has 2 questions.',
    schema: {
      type: 'object',
      properties: {
        q1: {
          title: 'How should I handle flight-app?',
          oneOf: [
            { const: '1', title: 'Private repo' },
            { const: '2', title: 'Public repo' },
          ],
        },
        q1_other: {
          type: 'string',
          title: 'Other',
          description: 'Optional free-form answer to: How should I handle flight-app?',
        },
        q2: {
          title: 'How should I handle issaquah-move?',
          oneOf: [
            { const: '1', title: 'Skip' },
            { const: '2', title: 'Private repo' },
          ],
        },
        q2_other: {
          type: 'string',
          title: 'Other',
          description: 'Optional free-form answer to: How should I handle issaquah-move?',
        },
      },
    },
  };
}

test('selecting a listed choice includes Other option and skips open-ended prompt', async (): Promise<void> => {
  const selectCalls: { title: string; labels: string[] }[] = [];
  let inputCalls = 0;
  const ui: QuestionUi = {
    async select(title: string, labels: string[]): Promise<string | undefined> {
      selectCalls.push({ title, labels });
      if (labels.includes('Submit answers')) return 'Submit answers';
      if (title.includes('flight-app')) return '2. Public repo';
      if (title.includes('issaquah-move')) return '1. Skip';
      return 'Submit answers';
    },
    async input(): Promise<string | undefined> {
      inputCalls += 1;
      return 'unexpected';
    },
    notify(): void {},
  };

  const result = await answerQuestionForm(sampleForm(), ui);
  assert.equal(inputCalls, 0);
  assert.equal(selectCalls.length, 3);
  assert.ok(selectCalls[0].labels.includes(OTHER_ANSWER_OPTION));
  assert.ok(selectCalls[1].labels.includes(OTHER_ANSWER_OPTION));
  assert.deepEqual(result, { action: 'accept', content: { q1: '2', q2: '1' } });
});

test('selecting Other opens free-form input for that question only', async (): Promise<void> => {
  const inputCalls: string[] = [];
  const ui: QuestionUi = {
    async select(title: string, labels: string[]): Promise<string | undefined> {
      if (labels.includes('Submit answers')) return 'Submit answers';
      if (title.includes('flight-app')) return OTHER_ANSWER_OPTION;
      if (title.includes('issaquah-move')) return '1. Skip';
      return 'Submit answers';
    },
    async input(title: string): Promise<string | undefined> {
      inputCalls.push(title);
      return 'Custom public repo with branch dev';
    },
    notify(): void {},
  };

  const result = await answerQuestionForm(sampleForm(), ui);
  assert.equal(inputCalls.length, 1);
  assert.match(inputCalls[0], /flight-app/);
  assert.deepEqual(result, {
    action: 'accept',
    content: { q1_other: 'Custom public repo with branch dev', q2: '1' },
  });
});
