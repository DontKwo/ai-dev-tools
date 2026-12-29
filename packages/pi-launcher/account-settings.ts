import { spawn } from 'node:child_process';
import { mkdirSync, mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createInterface } from 'node:readline';
import type { SelectItem, SelectListTheme } from '@earendil-works/pi-tui';
import {
  completeAccountSignIn,
  prepareAccountDraft,
  readStoredAccounts,
  removeStoredAccount,
  renameStoredAccount,
  type ProviderInstance,
} from './account-store.ts';
import { formatInUseLabel, readActiveSessionsByAccount } from './active-sessions.ts';
import { googleEnvironment } from './google-environment.ts';
import { accountCacheKey, accountIdentity, resolveGoogleTokenFile, sharedSignIns, type AccountProfile } from './quota-client.ts';
import { cell } from './usage-menu.ts';

export type TuiTextLike = { render(width: number): string[]; handleInput?(data: string): void; invalidate(): void };
export type SelectListLike = TuiTextLike & {
  onSelect?: (item: SelectItem) => void;
  onCancel?: () => void;
  setSelectedIndex?(index: number): void;
};
export type InputLike = TuiTextLike & {
  focused: boolean;
  getValue(): string;
  setValue(value: string): void;
  onSubmit?: (value: string) => void;
  onEscape?: () => void;
};

export type AccountUiKit = {
  SelectList: new (items: SelectItem[], maxVisible: number, theme: SelectListTheme, layout?: object) => SelectListLike;
  Input: new (options?: { prompt?: string; placeholder?: string }) => InputLike;
  Text: new (text: string, paddingX?: number, paddingY?: number) => TuiTextLike;
  Spacer: new (lines?: number) => TuiTextLike;
  matchesKey(data: string, key: string): boolean;
  truncateToWidth(text: string, width: number): string;
  getSelectListTheme(): SelectListTheme;
  theme: { fg(role: string, text: string): string; bold?(text: string): string };
};

export type SelectSubmenuOptions = {
  title: string;
  description?: string;
  items: SelectItem[];
  currentValue?: string;
  onSelect: (value: string) => void;
  onCancel: () => void;
  layout?: object;
};

/** Lightweight settings submenu built directly on `@earendil-works/pi-tui` to avoid slow unbundled imports. */
export function createSelectMenu(kit: AccountUiKit, options: SelectSubmenuOptions): TuiTextLike {
  const list = new kit.SelectList(options.items, 10, kit.getSelectListTheme(), options.layout);
  const selectedIndex = options.items.findIndex((item) => item.value === options.currentValue);
  if (selectedIndex >= 0) list.setSelectedIndex?.(selectedIndex);
  list.onSelect = (item) => options.onSelect(item.value);
  list.onCancel = () => options.onCancel();

  return {
    invalidate(): void {
      list.invalidate();
    },
    render(width: number): string[] {
      const lines = [kit.truncateToWidth(kit.theme.fg('accent', options.title), width)];
      if (options.description) {
        lines.push(kit.truncateToWidth(kit.theme.fg('muted', options.description), width));
      }
      lines.push('');
      lines.push(...list.render(width));
      return lines;
    },
    handleInput(data: string): void {
      list.handleInput?.(data);
    },
  };
}

export type AccountsSubmenuHooks = {
  home: string;
  sharedDir?: string;
  activeAccountId?: string;
  onDone: (summary?: string) => void;
  onActiveRenamed: (newName: string) => void;
  onSuspendTui: () => void;
  onResumeTui: () => void;
  onRequestRender: () => void;
  onInvalidateUsageCache?: (cacheKey: string) => void;
};

type ViewState =
  | { kind: 'list' }
  | { kind: 'actions'; account: AccountProfile }
  | { kind: 'confirm-remove' | 'confirm-reconnect' | 'rename'; account: AccountProfile }
  | { kind: 'add-name'; driver: 'codex' | 'antigravity' }
  | { kind: 'codex-login'; account: AccountProfile; abort: AbortController; url?: string };

function loginExitCode(binary: string, args: string[], env: NodeJS.ProcessEnv, cwd?: string): Promise<number | null> {
  return new Promise((resolve, reject): void => {
    const child = spawn(binary, args, { env, cwd, stdio: 'inherit' });
    child.once('error', reject);
    child.once('close', resolve);
  });
}

async function runGoogleLogin(profile: AccountProfile, hooks: AccountsSubmenuHooks, instance: ProviderInstance): Promise<boolean> {
  const staged = mkdtempSync(join(tmpdir(), 'pi-agy-login-'));
  hooks.onSuspendTui();
  try {
    const cli = join(staged, '.gemini', 'antigravity-cli');
    mkdirSync(cli, { recursive: true });
    if (await loginExitCode(profile.binary, ['login'], googleEnvironment(staged), staged) !== 0) return false;
    completeAccountSignIn(hooks.home, profile, resolveGoogleTokenFile(cli) ? cli : staged, instance);
    return true;
  } finally {
    hooks.onResumeTui();
    rmSync(staged, { recursive: true, force: true });
  }
}

/** Interactive `/settings` submenu for renaming, adding, and removing launcher accounts. */
export class AccountsSubmenu implements TuiTextLike {
  private readonly kit: AccountUiKit;
  private readonly hooks: AccountsSubmenuHooks;
  private state: ViewState = { kind: 'list' };
  private statusMessage = '';
  private list?: SelectListLike;
  private input?: InputLike;

  constructor(kit: AccountUiKit, hooks: AccountsSubmenuHooks) {
    this.kit = kit;
    this.hooks = hooks;
    this.openList();
  }

  private openList(): void {
    this.state = { kind: 'list' };
    this.input = undefined;
    const accounts = readStoredAccounts(this.hooks.home);
    const duplicates = sharedSignIns(accounts);
    const activeSessions = readActiveSessionsByAccount(this.hooks.sharedDir ?? join(this.hooks.home, '.pi', 'agent'));
    const items: SelectItem[] = [
      ...accounts.map((account) => {
        const providerLabel = account.driver === 'codex' ? 'Codex' : 'Antigravity';
        const activeTag = account.id === this.hooks.activeAccountId ? ' (current)' : '';
        const shared = duplicates.get(account.id);
        const status = shared ? `Duplicate: ${shared}; ` : !accountIdentity(account) ? 'Sign-in required; ' : '';
        const sessions = activeSessions.get(account.id) ?? [];
        const inUseText = formatInUseLabel(sessions.map((session) => session.title));
        const label = sessions.length ? `${account.name} [in use]` : account.name;
        const details = [status + providerLabel + activeTag, inUseText].filter(Boolean).join(' · ');
        return {
          value: `acct:${account.id}`,
          label: cell(label, 100).trimEnd(),
          description: cell(details, 140).trimEnd(),
        };
      }),
      { value: 'add:codex', label: '+ Add Codex account', description: 'Sign in with a new isolated OpenAI Codex profile' },
      { value: 'add:antigravity', label: '+ Add Antigravity account', description: 'Sign in with a new isolated Google Antigravity profile' },
    ];
    const list = new this.kit.SelectList(items, 10, this.kit.getSelectListTheme(), {
      minPrimaryColumnWidth: 16,
      maxPrimaryColumnWidth: 42,
    });
    list.onSelect = (item) => {
      if (item.value === 'add:codex') {
        this.openAddName('codex');
        return;
      }
      if (item.value === 'add:antigravity') {
        this.openAddName('antigravity');
        return;
      }
      const id = item.value.slice('acct:'.length);
      const account = readStoredAccounts(this.hooks.home).find((entry) => entry.id === id);
      if (account) this.openActions(account);
    };
    list.onCancel = () => {
      const active = readStoredAccounts(this.hooks.home).find((entry) => entry.id === this.hooks.activeAccountId);
      this.hooks.onDone(active?.name);
    };
    this.list = list;
  }

  private openActions(account: AccountProfile): void {
    this.state = { kind: 'actions', account };
    this.input = undefined;
    const items: SelectItem[] = [
      { value: 'rename', label: 'Rename account', description: `Current: ${account.name}` },
      ...(account.driver === 'codex' ? [{ value: 'reconnect', label: 'Reconnect Codex sign-in', description: 'Use a different ChatGPT account' }] : []),
      { value: 'remove', label: 'Remove account', description: 'Remove from the launcher list; preserve sessions' },
      { value: 'back', label: 'Back', description: 'Return to account list' },
    ];
    const list = new this.kit.SelectList(items, 6, this.kit.getSelectListTheme());
    list.onSelect = (item) => {
      if (item.value === 'rename') this.openRename(account);
      else if (item.value === 'reconnect') this.openReconnect(account);
      else if (item.value === 'remove') this.openConfirmRemove(account);
      else this.openList();
    };
    list.onCancel = () => this.openList();
    this.list = list;
    this.hooks.onRequestRender();
  }

  private openRename(account: AccountProfile): void {
    this.state = { kind: 'rename', account };
    this.list = undefined;
    const input = new this.kit.Input({ prompt: 'Name: ', placeholder: account.name });
    input.setValue(account.name);
    input.focused = true;
    input.onSubmit = (raw) => {
      try {
        const updated = renameStoredAccount(this.hooks.home, account.id, raw);
        if (updated.id === this.hooks.activeAccountId) this.hooks.onActiveRenamed(updated.name);
        this.statusMessage = `Renamed to "${updated.name}".`;
        this.openList();
      } catch (error) {
        this.statusMessage = error instanceof Error ? error.message : String(error);
      }
      this.hooks.onRequestRender();
    };
    input.onEscape = () => {
      this.openActions(account);
    };
    this.input = input;
    this.hooks.onRequestRender();
  }

  private openConfirmRemove(account: AccountProfile): void {
    this.state = { kind: 'confirm-remove', account };
    this.input = undefined;
    const list = new this.kit.SelectList([
      { value: 'cancel', label: 'Cancel', description: 'Keep this account' },
      { value: 'confirm', label: `Remove "${account.name}"`, description: 'Removes entry from T3/Pi settings; files remain on disk' },
    ], 4, this.kit.getSelectListTheme());
    list.onSelect = (item) => {
      if (item.value === 'confirm') {
        removeStoredAccount(this.hooks.home, account.id);
        this.hooks.onInvalidateUsageCache?.(accountCacheKey(account));
        this.statusMessage = `Removed "${account.name}".`;
      }
      this.openList();
      this.hooks.onRequestRender();
    };
    list.onCancel = () => this.openActions(account);
    this.list = list;
    this.hooks.onRequestRender();
  }

  private async signInCodex(account: AccountProfile, instance?: ProviderInstance): Promise<boolean> {
    const staged = mkdtempSync(join(tmpdir(), 'pi-codex-login-'));
    const abort = new AbortController();
    const view = { kind: 'codex-login', account, abort } as Extract<ViewState, { kind: 'codex-login' }>;
    this.state = view;
    this.input = undefined;
    this.list = undefined;
    this.hooks.onRequestRender();
    try {
      const exit = await new Promise<number | null>((resolve, reject): void => {
        const child = spawn(account.binary, ['-c', 'cli_auth_credentials_store="file"', 'login'], {
          env: { ...process.env, CODEX_HOME: staged }, stdio: ['ignore', 'pipe', 'pipe'], windowsHide: true, signal: abort.signal,
        });
        let failure: Error | undefined;
        child.on('error', (error: Error): void => { failure = error; });
        for (const input of [child.stdout, child.stderr]) {
          const lines = createInterface({ input });
          lines.on('line', (line: string): void => {
            const url = /https:\/\/auth\.openai\.com\/[^\s\p{Cc}]+/u.exec(line)?.[0];
            if (!url || abort.signal.aborted) return;
            view.url = url;
            this.hooks.onRequestRender();
          });
        }
        child.once('close', (code: number | null): void => {
          if (failure && !abort.signal.aborted) reject(failure);
          else resolve(code);
        });
      });
      if (exit !== 0 || abort.signal.aborted) return false;
      completeAccountSignIn(this.hooks.home, account, staged, instance);
      return true;
    } finally {
      rmSync(staged, { recursive: true, force: true });
    }
  }

  private openReconnect(account: AccountProfile): void {
    this.state = { kind: 'confirm-reconnect', account };
    const list = new this.kit.SelectList([
      { value: 'cancel', label: 'Cancel' },
      { value: 'confirm', label: 'Open browser sign-in', description: 'Choose a different ChatGPT account' },
    ], 4, this.kit.getSelectListTheme());
    list.onSelect = async (item): Promise<void> => {
      if (item.value !== 'confirm') { this.openActions(account); return; }
      const key = accountCacheKey(account);
      try {
        if (await this.signInCodex(account)) {
          this.hooks.onInvalidateUsageCache?.(key);
          this.statusMessage = 'Codex sign-in updated. Reopen the account with pi -b.';
        } else this.statusMessage = 'Sign-in cancelled or failed. The existing sign-in was kept.';
      } catch (error) {
        this.statusMessage = error instanceof Error ? error.message : String(error);
      }
      this.openList();
      this.hooks.onRequestRender();
    };
    list.onCancel = () => this.openActions(account);
    this.list = list;
    this.hooks.onRequestRender();
  }

  private openAddName(driver: 'codex' | 'antigravity'): void {
    this.state = { kind: 'add-name', driver };
    this.list = undefined;
    const existingCount = readStoredAccounts(this.hooks.home).filter((item) => item.driver === driver).length;
    const defaultName = driver === 'codex' ? `Codex ${existingCount + 1}` : `Agy ${existingCount + 1}`;
    const input = new this.kit.Input({ prompt: 'Account name: ', placeholder: defaultName });
    input.setValue(defaultName);
    input.focused = true;
    input.onSubmit = async (raw): Promise<void> => {
      try {
        const draft = prepareAccountDraft(this.hooks.home, driver, raw || defaultName);
        const signedIn = driver === 'codex' ? await this.signInCodex(draft.profile, draft.instance)
          : await runGoogleLogin(draft.profile, this.hooks, draft.instance);
        if (!signedIn) {
          this.statusMessage = `Sign-in did not complete for "${draft.profile.name}".`;
          this.openList();
          this.hooks.onRequestRender();
          return;
        }
        this.statusMessage = `Added "${draft.profile.name}".`;
        this.openList();
      } catch (error) {
        this.statusMessage = error instanceof Error ? error.message : String(error);
        this.openList();
      }
      this.hooks.onRequestRender();
    };
    input.onEscape = () => {
      this.openList();
      this.hooks.onRequestRender();
    };
    this.input = input;
    this.hooks.onRequestRender();
  }

  invalidate(): void {
    this.list?.invalidate();
    this.input?.invalidate();
  }

  render(width: number): string[] {
    if (this.state.kind === 'codex-login') {
      const text = [`Signing in: ${this.state.account.name}`, 'Complete sign-in in your browser. Esc cancels.', this.state.url ?? 'Waiting for Codex...'];
      return new this.kit.Text(text.join('\n')).render(width);
    }
    const heading = this.state.kind === 'list'
      ? 'Accounts'
      : this.state.kind === 'actions'
        ? `Account: ${this.state.account.name}`
        : this.state.kind === 'rename'
          ? `Rename "${this.state.account.name}"`
          : this.state.kind === 'confirm-remove'
            ? `Remove "${this.state.account.name}"?`
            : this.state.kind === 'confirm-reconnect'
              ? `Reconnect "${this.state.account.name}"?`
              : this.state.kind === 'add-name' ? `Add ${this.state.driver === 'codex' ? 'Codex' : 'Antigravity'} account` : 'Accounts';
    const lines = [this.kit.truncateToWidth(this.kit.theme.fg('accent', heading), width)];
    if (this.statusMessage) {
      const message = cell(this.statusMessage, Math.max(240, width)).trimEnd();
      lines.push(...new this.kit.Text(this.kit.theme.fg('muted', message)).render(width));
    }
    lines.push('');
    if (this.input) {
      lines.push(...this.input.render(width));
      lines.push('');
      lines.push(this.kit.truncateToWidth(this.kit.theme.fg('muted', 'Enter to save   Esc to cancel'), width));
    } else if (this.list) {
      lines.push(...this.list.render(width));
    }
    return lines;
  }

  handleInput(data: string): void {
    if (this.state.kind === 'codex-login') {
      if (this.kit.matchesKey(data, 'escape') || this.kit.matchesKey(data, 'ctrl+c')) this.state.abort.abort();
      return;
    }
    this.statusMessage = '';
    if (this.input) {
      this.input.handleInput?.(data);
      return;
    }
    this.list?.handleInput?.(data);
  }
}
