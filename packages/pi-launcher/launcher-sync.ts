import { existsSync, readdirSync, readFileSync, statSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';

const DEFAULT_SKEW_MS = 5_000;

/** Locate the local `packages/pi-launcher` repo directory if present on disk. */
export function findRepoLauncherDir(cwd: string, home: string, env: NodeJS.ProcessEnv = process.env): string | undefined {
  const candidates = [
    env.ADT_PI_LAUNCHER_SOURCE,
    join(cwd, 'packages', 'pi-launcher'),
    join(dirname(cwd), 'ai-dev-tools', 'packages', 'pi-launcher'),
    join(home, 'projects', 'ai-dev-tools', 'packages', 'pi-launcher'),
  ].filter((value): value is string => Boolean(value));

  for (const dir of candidates) {
    if (existsSync(join(dir, 'launcher.ts')) && existsSync(join(dir, 'pi-workspace.ts'))) {
      return resolve(dir);
    }
  }
  return undefined;
}

/** Return source filenames in `sourceDir` that are newer and differ in content from `deployedDir`. */
export function detectStaleLauncherFiles(
  deployedDir: string,
  sourceDir: string,
  skewMs: number = DEFAULT_SKEW_MS,
): string[] {
  if (resolve(deployedDir) === resolve(sourceDir)) return [];
  let entries: string[];
  try {
    entries = readdirSync(sourceDir);
  } catch {
    return [];
  }
  const stale: string[] = [];
  for (const name of entries) {
    if (!name.endsWith('.ts') || name.endsWith('.test.ts') || name === 'continue-command.ts') continue;
    const sourcePath = join(sourceDir, name);
    const deployedPath = join(deployedDir, name);
    if (!existsSync(deployedPath)) {
      stale.push(name);
      continue;
    }
    try {
      const sourceStat = statSync(sourcePath);
      const deployedStat = statSync(deployedPath);
      if (sourceStat.mtimeMs - deployedStat.mtimeMs <= skewMs) continue;
      if (readFileSync(sourcePath, 'utf8') !== readFileSync(deployedPath, 'utf8')) {
        stale.push(name);
      }
    } catch {
      continue;
    }
  }
  return stale.sort();
}

/** Build a non-blocking startup warning if deployed launcher files lag behind the local repo. */
export function checkStaleLauncherWarning(
  deployedDir: string,
  cwd: string,
  home: string,
  env: NodeJS.ProcessEnv = process.env,
): string | undefined {
  const sourceDir = findRepoLauncherDir(cwd, home, env);
  if (!sourceDir) return undefined;
  const stale = detectStaleLauncherFiles(deployedDir, sourceDir);
  if (!stale.length) return undefined;
  const sample = stale.slice(0, 3).join(', ');
  const extra = stale.length > 3 ? ` (+${stale.length - 3} more)` : '';
  return `Deployed Pi launcher is behind repo (${sample}${extra}). Run "adt pi setup" to sync.`;
}
