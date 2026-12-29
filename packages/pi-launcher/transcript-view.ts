type Phase = 'inspect' | 'change' | 'execute' | 'respond' | 'local';
type Outcome = 'running' | 'done' | 'failed' | 'cancelled' | 'truncated';
export type Activity = { phase: Phase; outcome: Outcome; exitCode?: number };

export function toolPhase(toolName: string): Phase {
  if (/^(read|ls|find|grep)$/.test(toolName)) return 'inspect';
  if (/^(edit|write|apply_patch)$/.test(toolName)) return 'change';
  return 'execute';
}

function activitySummary(activities: readonly Activity[]): string {
  const local = activities[0]?.phase === 'local';
  if (activities.some(({ outcome }) => outcome === 'running')) return local ? 'Local tasks: running' : 'Working...';
  if (!local) {
    const response = activities.findLast(({ phase }) => phase === 'respond');
    if (response?.outcome === 'cancelled') return 'Reply cancelled';
    if (response?.outcome === 'truncated') return 'Reply truncated';
    if (response?.outcome === 'failed') return 'Reply interrupted';
    return '';
  }
  const failures = activities.filter(({ outcome }) => outcome === 'failed');
  const cancelled = activities.filter(({ outcome }) => outcome === 'cancelled').length;
  const statuses: string[] = [];
  if (failures.length) {
    const exit = failures.length === 1 ? failures[0].exitCode : undefined;
    statuses.push(`${failures.length} failed${typeof exit === 'number' ? ` (exit ${exit})` : ''}`);
  }
  if (cancelled) statuses.push(`${cancelled} cancelled`);
  return `Local tasks: ${statuses.length ? statuses.join(', ') : 'completed'}`;
}

export function compactTranscript<T extends object>(
  children: readonly T[],
  activityFor: (child: T) => Activity | 'detail' | 'reply' | undefined,
  summaryRow: (anchor: T, text: string) => T,
): T[] {
  const rows: T[] = [];
  let group: T | undefined;
  let activities: Activity[] = [];
  const flush = (finishedReply: boolean = false): void => {
    if (!group) return;
    const summary = finishedReply && activities[0].phase !== 'local' ? '' : activitySummary(activities);
    if (summary) rows.push(summaryRow(group, summary));
    group = undefined;
    activities = [];
  };
  for (const child of children) {
    const activity = activityFor(child);
    if (activity === 'detail') continue;
    if (!activity || activity === 'reply') {
      flush(activity === 'reply');
      rows.push(child);
      continue;
    }
    if (activities.length && (activities[0].phase === 'local') !== (activity.phase === 'local')) flush();
    group ??= child;
    activities.push(activity);
  }
  flush();
  return rows;
}
