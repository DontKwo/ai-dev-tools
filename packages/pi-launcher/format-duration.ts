/** Format a future epoch timestamp as a compact reset countdown (e.g. `2h33m`, `3d5h`, `now`). */
export function formatResetCountdown(resetAt?: number, now: number = Date.now()): string {
  if (resetAt === undefined || !Number.isFinite(resetAt)) return '';
  const diffMs = resetAt - now;
  if (diffMs <= 0) return 'now';
  const totalMinutes = Math.floor(diffMs / 60_000);
  if (totalMinutes < 1) return '<1m';
  const totalHours = Math.floor(totalMinutes / 60);
  if (totalHours < 1) return `${totalMinutes}m`;
  const days = Math.floor(totalHours / 24);
  if (days < 1) {
    const minutes = totalMinutes % 60;
    return minutes > 0 ? `${totalHours}h${minutes}m` : `${totalHours}h`;
  }
  const hours = totalHours % 24;
  return hours > 0 ? `${days}d${hours}h` : `${days}d`;
}
