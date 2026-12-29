import assert from 'node:assert/strict';
import { test } from 'node:test';
import { compactTranscript, toolPhase, type Activity } from './transcript-view.ts';

type Row = { text: string; activity?: Activity | 'detail' | 'reply' };
const display = (rows: readonly Row[]): string[] => compactTranscript(rows, ({ activity }) => activity, (_row, text) => ({ text })).map(({ text }) => text);

test('recovered tool failures stay out of the collapsed transcript', (): void => {
  const rows: Row[] = [
    { text: 'User prompt' },
    { text: 'Long narration', activity: 'detail' },
    ...Array.from({ length: 30 }, (_, index): Row => ({ text: `Raw read ${index}`, activity: { phase: toolPhase('read'), outcome: 'done' } })),
    { text: 'Code patch', activity: { phase: toolPhase('edit'), outcome: 'done' } },
    { text: 'Underlying command', activity: { phase: toolPhase('bash'), outcome: 'done' } },
    { text: 'Native cache notice', activity: 'detail' },
    ...Array.from({ length: 14 }, (_, index): Row => ({ text: `Failed probe ${index}`, activity: { phase: toolPhase('bash'), outcome: 'failed' } })),
    { text: 'Successful verification', activity: { phase: toolPhase('bash'), outcome: 'done' } },
    { text: 'Final reply', activity: 'reply' },
    { text: 'Second prompt' }, { text: 'Direct answer with no work' },
  ];
  const snapshot = JSON.stringify(rows);
  assert.deepEqual(display(rows), ['User prompt', 'Final reply', 'Second prompt', 'Direct answer with no work']);
  assert.equal(JSON.stringify(rows), snapshot);
});

test('progress updates in one place and failure or cancellation never passes as success', (): void => {
  const changing: Activity = { phase: 'change', outcome: 'running' };
  const rows: Row[] = [{ text: 'File path', activity: changing }, { text: 'Separate user command', activity: { phase: 'local', outcome: 'failed', exitCode: 7 } }];
  assert.deepEqual(display(rows), ['Working...', 'Local tasks: 1 failed (exit 7)']);
  changing.outcome = 'cancelled';
  assert.deepEqual(display(rows), ['Local tasks: 1 failed (exit 7)']);
  changing.phase = 'respond';
  assert.deepEqual(display(rows), ['Reply cancelled', 'Local tasks: 1 failed (exit 7)']);
  changing.outcome = 'truncated';
  assert.deepEqual(display(rows), ['Reply truncated', 'Local tasks: 1 failed (exit 7)']);
  changing.outcome = 'failed';
  assert.deepEqual(display(rows), ['Reply interrupted', 'Local tasks: 1 failed (exit 7)']);
  assert.deepEqual(display([{ text: 'Failed response', activity: changing }, { text: 'Recovered reply', activity: 'reply' }]), ['Recovered reply']);
});
