import { spawn } from 'node:child_process';
import { existsSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import type { AccountProfile } from './quota-client.ts';
import { resolveGoogleTokenFile } from './quota-client.ts';

export type McpServerEntry = {
  command?: string;
  args?: string[];
  env?: Record<string, string>;
};

export type McpSchemaProbe = {
  name: string;
  status: 'ok' | 'timeout' | 'error';
  tools: number;
  bytes: number;
  estimatedTokens: number;
  detail?: string;
};

export type AccountHealthEntry = {
  id: string;
  name: string;
  driver: 'codex' | 'antigravity';
  status: 'ok' | 'warn' | 'fail';
  detail: string;
};

export type DoctorReport = {
  accounts: AccountHealthEntry[];
  mcp: McpSchemaProbe[];
  totalMcpBytes: number;
  totalMcpTokens: number;
};

function resolveSpawnInvocation(command: string, args: string[]): { file: string; argv: string[] } {
  if (process.platform === 'win32' && /\.(cmd|bat)$/i.test(command)) {
    const comspec = process.env.ComSpec || 'cmd.exe';
    return { file: comspec, argv: ['/c', command, ...args] };
  }
  return { file: command, argv: args };
}

/** Measure exact tool count and JSON schema byte cost exposed by a stdio MCP server (Ocean `mcp-schema-cost`). */
export function probeMcpServerSchema(
  name: string,
  entry: McpServerEntry,
  timeoutMs: number = 8_000,
): Promise<McpSchemaProbe> {
  if (!entry.command) {
    return Promise.resolve({ name, status: 'error', tools: 0, bytes: 0, estimatedTokens: 0, detail: 'Missing command' });
  }
  const { file, argv } = resolveSpawnInvocation(entry.command, entry.args ?? []);
  return new Promise((resolve) => {
    let child: ReturnType<typeof spawn>;
    try {
      child = spawn(file, argv, {
        env: { ...process.env, ...(entry.env ?? {}) },
        stdio: ['pipe', 'pipe', 'ignore'],
        windowsHide: true,
      });
    } catch (error) {
      resolve({
        name,
        status: 'error',
        tools: 0,
        bytes: 0,
        estimatedTokens: 0,
        detail: error instanceof Error ? error.message : String(error),
      });
      return;
    }

    let settled = false;
    let buffer = '';
    const finish = (probe: McpSchemaProbe): void => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      child.kill();
      resolve(probe);
    };

    const timer = setTimeout(() => {
      finish({ name, status: 'timeout', tools: 0, bytes: 0, estimatedTokens: 0, detail: `Timed out after ${timeoutMs}ms` });
    }, timeoutMs);

    child.once('error', (error) => {
      finish({ name, status: 'error', tools: 0, bytes: 0, estimatedTokens: 0, detail: error.message });
    });
    child.once('exit', (code) => {
      finish({ name, status: 'error', tools: 0, bytes: 0, estimatedTokens: 0, detail: `Exited with code ${code ?? 'unknown'}` });
    });

    child.stdout?.setEncoding('utf8').on('data', (chunk: string) => {
      buffer += chunk;
      let nl = buffer.indexOf('\n');
      while (nl >= 0) {
        const line = buffer.slice(0, nl).trim();
        buffer = buffer.slice(nl + 1);
        nl = buffer.indexOf('\n');
        if (!line) continue;
        let msg: { id?: unknown; result?: { tools?: unknown }; error?: { message?: string } };
        try { msg = JSON.parse(line) as typeof msg; } catch { continue; }
        if (msg.id !== 2) continue;
        if (msg.error) {
          finish({ name, status: 'error', tools: 0, bytes: 0, estimatedTokens: 0, detail: msg.error.message ?? 'tools/list error' });
          return;
        }
        const tools = Array.isArray(msg.result?.tools) ? msg.result.tools : [];
        const bytes = tools.reduce((total: number, tool: unknown) => total + Buffer.byteLength(JSON.stringify(tool), 'utf8'), 0);
        finish({
          name,
          status: 'ok',
          tools: tools.length,
          bytes,
          estimatedTokens: Math.ceil(bytes / 4),
        });
        return;
      }
    });

    const writeFrame = (payload: object): void => {
      child.stdin?.write(`${JSON.stringify(payload)}\n`);
    };
    child.stdin?.on('error', () => {
      finish({ name, status: 'error', tools: 0, bytes: 0, estimatedTokens: 0, detail: 'stdin closed' });
    });
    writeFrame({
      jsonrpc: '2.0',
      id: 1,
      method: 'initialize',
      params: { protocolVersion: '2025-06-18', capabilities: {}, clientInfo: { name: 'pi-doctor', version: '1.0' } },
    });
    writeFrame({ jsonrpc: '2.0', method: 'notifications/initialized' });
    writeFrame({ jsonrpc: '2.0', id: 2, method: 'tools/list', params: {} });
  });
}

function checkAccountHealth(profile: AccountProfile): AccountHealthEntry {
  if (profile.driver === 'codex') {
    const authPath = join(profile.home, 'auth.json');
    if (!existsSync(authPath)) {
      return { id: profile.id, name: profile.name, driver: profile.driver, status: 'fail', detail: 'Missing auth.json (run codex login)' };
    }
    try {
      const auth = JSON.parse(readFileSync(authPath, 'utf8').replace(/^\uFEFF/, '')) as {
        tokens?: { access_token?: string; refresh_token?: string; account_id?: string };
      };
      if (!auth.tokens?.access_token || !auth.tokens.account_id) {
        return { id: profile.id, name: profile.name, driver: profile.driver, status: 'fail', detail: 'Incomplete tokens in auth.json' };
      }
      const parts = auth.tokens.access_token.split('.');
      const payload = parts.length >= 2 ? JSON.parse(Buffer.from(parts[1], 'base64url').toString('utf8')) as { exp?: number } : {};
      const expired = typeof payload.exp === 'number' && Date.now() >= payload.exp * 1000;
      if (expired && !auth.tokens.refresh_token) {
        return { id: profile.id, name: profile.name, driver: profile.driver, status: 'fail', detail: 'Access token expired with no refresh_token' };
      }
      return {
        id: profile.id,
        name: profile.name,
        driver: profile.driver,
        status: 'ok',
        detail: expired ? 'Token expired; refresh_token ready' : 'OAuth token valid',
      };
    } catch {
      return { id: profile.id, name: profile.name, driver: profile.driver, status: 'fail', detail: 'Unreadable auth.json' };
    }
  }

  const tokenFile = resolveGoogleTokenFile(join(profile.home, 'antigravity-acp'));
  if (!tokenFile) {
    return { id: profile.id, name: profile.name, driver: profile.driver, status: 'fail', detail: 'Missing Google OAuth token file' };
  }
  try {
    const raw = JSON.parse(readFileSync(tokenFile, 'utf8').replace(/^\uFEFF/, '')) as {
      token?: { expiry?: string; refresh_token?: string };
      id_token_email?: string;
    };
    const expired = Date.now() >= Date.parse(raw.token?.expiry ?? '0');
    if (expired && !raw.token?.refresh_token) {
      return { id: profile.id, name: profile.name, driver: profile.driver, status: 'fail', detail: 'Google token expired with no refresh_token' };
    }
    const email = raw.id_token_email ? ` (${raw.id_token_email})` : '';
    return {
      id: profile.id,
      name: profile.name,
      driver: profile.driver,
      status: 'ok',
      detail: `${expired ? 'Token expired; auto-refresh ready' : 'OAuth token valid'}${email}`,
    };
  } catch {
    return { id: profile.id, name: profile.name, driver: profile.driver, status: 'fail', detail: 'Unreadable Google token file' };
  }
}

/** Run account auth checks and live MCP tool-schema byte/token audit across configured servers. */
export async function runPiDoctor(
  accounts: readonly AccountProfile[],
  piHome: string,
  timeoutMs: number = 8_000,
): Promise<DoctorReport> {
  const accountHealth = accounts.map(checkAccountHealth);
  const mcpPath = join(piHome, 'mcp.json');
  let servers: Record<string, McpServerEntry> = {};
  if (existsSync(mcpPath)) {
    try {
      const parsed = JSON.parse(readFileSync(mcpPath, 'utf8').replace(/^\uFEFF/, '')) as { mcpServers?: Record<string, McpServerEntry> };
      servers = parsed.mcpServers ?? {};
    } catch {
      servers = {};
    }
  }
  const mcp = await Promise.all(
    Object.entries(servers).map(([name, entry]) => probeMcpServerSchema(name, entry, timeoutMs)),
  );
  const totalMcpBytes = mcp.reduce((sum, item) => sum + item.bytes, 0);
  const totalMcpTokens = mcp.reduce((sum, item) => sum + item.estimatedTokens, 0);
  return { accounts: accountHealth, mcp, totalMcpBytes, totalMcpTokens };
}

/** Render a concise, actionable report for `pi -b --doctor` and `/doctor`. */
export function formatDoctorReport(report: DoctorReport): string {
  const lines = ['Pi Launcher Doctor', '', 'Accounts:'];
  if (!report.accounts.length) {
    lines.push('  (none configured)');
  } else {
    for (const account of report.accounts) {
      const tag = account.status.toUpperCase().padEnd(4);
      lines.push(`  [${tag}] ${account.name} (${account.driver}): ${account.detail}`);
    }
  }
  lines.push('', 'MCP Schema Cost (per prompt baseline):');
  if (!report.mcp.length) {
    lines.push('  (no MCP servers configured in ~/.pi/agent/mcp.json)');
  } else {
    for (const item of report.mcp) {
      if (item.status !== 'ok') {
        lines.push(`  [FAIL] ${item.name}: ${item.detail ?? item.status}`);
        continue;
      }
      const warn = item.bytes > 8_192 ? ' (heavy schema; consider lazy loading)' : '';
      lines.push(`  [OK]   ${item.name}: ${item.tools} tools, ${item.bytes.toLocaleString()} bytes (~${item.estimatedTokens.toLocaleString()} tokens)${warn}`);
    }
    lines.push(`  Total: ${report.totalMcpBytes.toLocaleString()} bytes (~${report.totalMcpTokens.toLocaleString()} tokens)`);
  }
  return lines.join('\n');
}
