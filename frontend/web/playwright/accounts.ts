import { chmodSync, mkdirSync, readFileSync, statSync, writeFileSync } from "node:fs";
import { homedir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

export interface Account {
  username: string;
  password: string;
  identityKey: string;
}

/** Playwright storageState 中我们关心的部分：本地存储里的访问令牌。 */
export interface AuthState {
  cookies: unknown[];
  origins: Array<{ origin: string; localStorage: Array<{ name: string; value: string }> }>;
}

/** 认证状态按 worktree 与账号隔离，只留在当前仓库的忽略目录。 */
export const authDirectory = fileURLToPath(new URL("./.auth/", import.meta.url));

/** 所有 worktree 共用的只读账号配置；不得在仓库内另存一份。 */
export const sharedAccountsFile = join(homedir(), ".config", "perffast", "e2e", "accounts.json");

/** 验收统一走本地开发前端（默认 5180），只允许回环 origin。 */
export function resolveBaseURL(): URL {
  const baseURL = new URL(process.env.E2E_BASE_URL ?? "http://127.0.0.1:5180");
  if (
    !["http:", "https:"].includes(baseURL.protocol) ||
    !["127.0.0.1", "localhost", "[::1]"].includes(baseURL.hostname) ||
    baseURL.username ||
    baseURL.password ||
    baseURL.href !== `${baseURL.origin}/`
  ) {
    throw new Error("E2E_BASE_URL 必须是本地回环地址的 origin。");
  }
  return baseURL;
}

export function readAccounts(): Record<string, Account> {
  const path = process.env.E2E_ACCOUNTS_FILE ?? sharedAccountsFile;
  let mode: number;
  try {
    mode = statSync(path).mode;
  } catch {
    throw new Error(
      `无法读取 E2E 账号配置。请设置 E2E_ACCOUNTS_FILE 或创建 ${sharedAccountsFile}（目录 700、文件 600）。`
    );
  }
  if (mode & 0o077) {
    throw new Error(`E2E 账号配置权限必须是 600，当前为 ${(mode & 0o777).toString(8)}。`);
  }

  let data: unknown;
  try {
    data = JSON.parse(readFileSync(path, "utf8"));
  } catch {
    // 某些 Node 版本的 JSON 解析错误包含原文，避免把凭证带进错误信息。
    throw new Error("E2E 账号配置不是合法的 JSON。");
  }
  if (!data || typeof data !== "object" || Array.isArray(data) || !Object.keys(data).length) {
    throw new Error("E2E 账号配置必须包含至少一个角色。");
  }

  for (const [name, account] of Object.entries(data)) {
    if (
      !/^[a-z][a-z0-9_-]*$/.test(name) ||
      !account ||
      ![account.username, account.password, account.identityKey].every(
        (value) => typeof value === "string" && value.trim()
      )
    ) {
      throw new Error(
        "E2E 角色名仅使用小写字母、数字、连字符或下划线，且需要用户名、密码和身份键。"
      );
    }
  }
  return data as Record<string, Account>;
}

/** 账号的持久化登录态文件，位于 Git 忽略的 playwright/.auth/。 */
export function storageStatePath(name: string): string {
  return join(authDirectory, `${name}.json`);
}

export function readAuthState(name: string): { path: string; token: string } {
  const path = storageStatePath(name);
  const hint = `先运行 pnpm test:e2e:auth --account=${name} 完成一次浏览器登录。`;
  let raw: string;
  try {
    raw = readFileSync(path, "utf8");
  } catch {
    throw new Error(`缺少登录态文件 ${path}。${hint}`);
  }

  let state: AuthState;
  try {
    state = JSON.parse(raw) as AuthState;
  } catch {
    throw new Error(`登录态文件不是合法 JSON：${path}。${hint}`);
  }
  const origin = resolveBaseURL().origin;
  const token = state.origins
    ?.find((item) => item.origin === origin)
    ?.localStorage.find((item) => item.name === "access_token")?.value;
  if (!token) {
    throw new Error(`登录态文件缺少 ${origin} 的 access_token（登录时需勾选「记住我」）。${hint}`);
  }
  return { path, token };
}

/** 写入登录态：目录 700、文件 600，只在本地忽略目录保存。 */
export function writeAuthState(name: string, state: AuthState): string {
  mkdirSync(authDirectory, { recursive: true, mode: 0o700 });
  chmodSync(authDirectory, 0o700);
  const path = storageStatePath(name);
  writeFileSync(path, JSON.stringify(state, null, 2), { mode: 0o600 });
  // mode 只对新建文件生效，覆盖已有文件后要再收紧一次。
  chmodSync(path, 0o600);
  return path;
}
