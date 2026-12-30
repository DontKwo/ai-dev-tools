import { existsSync } from 'node:fs';
import { basename, join } from 'node:path';

function realProfileFromBase(base: NodeJS.ProcessEnv): string | undefined {
  const candidates = [
    base.ADT_USER_HOME,
    base.USERPROFILE,
    base.HOME,
    base.HOMEDRIVE && base.HOMEPATH ? `${base.HOMEDRIVE}${base.HOMEPATH}` : undefined,
  ];
  for (const candidate of candidates) {
    if (candidate && !basename(candidate).startsWith('agent-launcher-agy-')) {
      return candidate;
    }
  }
  return undefined;
}

export function googleEnvironment(folder: string, base: NodeJS.ProcessEnv = process.env): NodeJS.ProcessEnv {
  const realHome = realProfileFromBase(base);
  const env = { ...base };
  for (const key of Object.keys(env)) {
    if (/^(gemini_api_key|google_api_key|google_application_credentials|google_cloud_project|google_cloud_location|agy_unified_login|agy_cli_force_file_token_storage|agy_acp_force_file_storage|gemini_home|home|userprofile)$/i.test(key)) delete env[key];
  }
  if (realHome) {
    env.ADT_USER_HOME ??= realHome;
    const cargoDir = join(realHome, '.cargo');
    const rustupDir = join(realHome, '.rustup');
    if (!env.CARGO_HOME && existsSync(cargoDir)) env.CARGO_HOME = cargoDir;
    if (!env.RUSTUP_HOME && existsSync(rustupDir)) env.RUSTUP_HOME = rustupDir;
  }
  if (process.platform === 'win32' && base.LOCALAPPDATA && !env.UV_CACHE_DIR) {
    env.UV_CACHE_DIR = join(base.LOCALAPPDATA, 'uv', 'cache');
  }
  return {
    ...env, HOME: folder, USERPROFILE: folder, GEMINI_HOME: join(folder, '.gemini'),
    AGY_CLI_FORCE_FILE_TOKEN_STORAGE: '1', AGY_ACP_FORCE_FILE_STORAGE: '1',
    AGY_CLI_DISABLE_AUTO_UPDATE: 'true', SSH_CONNECTION: '127.0.0.1 0 127.0.0.1 0',
  };
}
