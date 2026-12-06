/**
 * 采集本地登录态：用正常浏览器登录一次（验证码照旧），把 storageState 存到 Git 忽略目录。
 *
 *   pnpm test:e2e:auth --account=operations[,head]
 *   pnpm test:e2e:auth --all
 *
 * 登录态仍有效时直接跳过，只有失效才要求重新认证。
 * 脚本只打印角色与文件路径，不输出密码、令牌或 Cookie。
 */
import { chromium, request as apiRequest } from "@playwright/test";
import {
  readAccounts,
  readAuthState,
  resolveBaseURL,
  storageStatePath,
  writeAuthState,
} from "./accounts";
import type { Account, AuthState } from "./accounts";
import { accountForm, CAPTCHA, ensureIdentity } from "./login";

const baseURL = resolveBaseURL();
const accounts = readAccounts();
/** 登录窗口的浏览器通道，与 playwright.config.ts 保持一致：默认内置 Chromium。 */
const browserChannel = process.env.E2E_BROWSER_CHANNEL || undefined;

function selectedNames(): string[] {
  const args = process.argv.slice(2);
  if (args.includes("--all")) return Object.keys(accounts);
  return args
    .filter((arg) => arg.startsWith("--account="))
    .flatMap((arg) => arg.slice("--account=".length).split(","))
    .map((name) => name.trim())
    .filter(Boolean);
}

async function stillValid(name: string, account: Account): Promise<boolean> {
  try {
    const { token } = readAuthState(name);
    const request = await apiRequest.newContext({ baseURL: baseURL.origin });
    try {
      await ensureIdentity(request, account, { Authorization: `Bearer ${token}` });
      return true;
    } finally {
      await request.dispose();
    }
  } catch {
    return false;
  }
}

async function capture(name: string, account: Account): Promise<void> {
  const request = await apiRequest.newContext({ baseURL: baseURL.origin });
  const browser = await chromium.launch({ headless: false, channel: browserChannel });
  try {
    const captchaEnabled = (await (await request.get(CAPTCHA)).json()).data?.enable === true;
    const context = await browser.newContext({ baseURL: baseURL.origin, serviceWorkers: "block" });
    try {
      const page = await context.newPage();
      await page.goto("/#/login");
      const form = accountForm(page);
      await form.username.fill(account.username);
      await form.password.fill(account.password);
      await form.remember.check();

      if (captchaEnabled) {
        console.log(`[${name}] 请在浏览器窗口完成滑块验证并点击登录（账号 ${account.username}）…`);
      } else {
        console.log(`[${name}] 验证码已关闭，自动提交登录（账号 ${account.username}）…`);
        await form.submit.click();
      }
      await page.waitForURL(
        (url) => url.origin === baseURL.origin && !url.hash.startsWith("#/login"),
        { timeout: 600_000 }
      );

      const token = await page.evaluate(() => localStorage.getItem("access_token"));
      if (!token) throw new Error("登录后本地存储没有令牌，请勾选「记住我」后重试。");
      await ensureIdentity(request, account, { Authorization: `Bearer ${token}` });
      writeAuthState(name, (await context.storageState()) as AuthState);
      console.log(
        `[${name}] 登录态已保存：${storageStatePath(name)}（身份 ${account.identityKey}）`
      );
    } finally {
      await context.close();
    }
  } finally {
    await browser.close();
    await request.dispose();
  }
}

const names = selectedNames();
if (!names.length) {
  console.error(
    `用法：pnpm test:e2e:auth --account=<角色>[,<角色>] | --all\n已配置角色：${Object.keys(accounts).join(", ")}`
  );
  process.exit(1);
}
const unknown = names.filter((name) => !accounts[name]);
if (unknown.length) {
  console.error(`未配置的角色：${unknown.join(", ")}`);
  process.exit(1);
}

try {
  for (const name of names) {
    if (await stillValid(name, accounts[name])) {
      console.log(`[${name}] 登录态仍有效，跳过`);
      continue;
    }
    await capture(name, accounts[name]);
  }
} catch (error) {
  console.error(error instanceof Error ? error.message : error);
  process.exit(1);
}
