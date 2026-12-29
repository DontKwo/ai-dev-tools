import { join } from 'node:path';

export function googleEnvironment(folder: string, base: NodeJS.ProcessEnv = process.env): NodeJS.ProcessEnv {
  const env = { ...base };
  for (const key of Object.keys(env)) {
    if (/^(gemini_api_key|google_api_key|google_application_credentials|google_cloud_project|google_cloud_location|agy_unified_login|agy_cli_force_file_token_storage|agy_acp_force_file_storage|gemini_home|home|userprofile)$/i.test(key)) delete env[key];
  }
  return {
    ...env, HOME: folder, USERPROFILE: folder, GEMINI_HOME: join(folder, '.gemini'),
    AGY_CLI_FORCE_FILE_TOKEN_STORAGE: '1', AGY_ACP_FORCE_FILE_STORAGE: '1',
    AGY_CLI_DISABLE_AUTO_UPDATE: 'true', SSH_CONNECTION: '127.0.0.1 0 127.0.0.1 0',
  };
}
