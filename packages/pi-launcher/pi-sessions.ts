import { cpSync, existsSync, lstatSync, mkdirSync, mkdtempSync, realpathSync, renameSync, symlinkSync } from 'node:fs';
import { join } from 'node:path';

export function sharePiSessions(agentHome: string, profileHome: string): void {
  if (agentHome === profileHome) return;
  const shared = join(agentHome, 'sessions');
  const local = join(profileHome, 'sessions');
  mkdirSync(shared, { recursive: true });
  if (!existsSync(local)) {
    symlinkSync(shared, local, 'junction');
    return;
  }
  if (realpathSync(local) === realpathSync(shared)) return;
  if (lstatSync(local).isSymbolicLink()) throw new Error(`Pi session directory already links to a different location: ${local}`);

  // Import the existing history without overwriting a session already in the shared store.
  cpSync(local, shared, { recursive: true, force: false });
  const backup = join(mkdtempSync(join(profileHome, 'sessions-before-sharing-')), 'sessions');
  renameSync(local, backup);
  try {
    symlinkSync(shared, local, 'junction');
  } catch (error) {
    if (!existsSync(local)) renameSync(backup, local);
    if (!existsSync(local) || realpathSync(local) !== realpathSync(shared)) throw error;
  }
}
