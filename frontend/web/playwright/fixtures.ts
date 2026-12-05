import { chmod, mkdtemp, mkdir, rm, writeFile } from "node:fs/promises";
import { join } from "node:path";
import { test as base, expect } from "@playwright/test";
import type { Page, Response } from "@playwright/test";
import { authDirectory, readAccounts } from "./accounts";
import type { Account } from "./accounts";

const API = "/api/v1";
const LOGIN = `${API}/system/auth/login`;
const CAPTCHA = `${API}/system/auth/captcha/get`;
const CURRENT_USER = `${API}/system/user/current/info`;
const IDENTITY = `${API}/perf/user/identity`;

export function matches(response: Response, url: string, method: string) {
  return response.request().method() === method && new URL(response.url()).pathname === url;
}

export function accountForm(page: Page) {
  const form = page.locator(".login-page-form");
  return {
    username: form.locator('input[type="text"]'),
    password: form.locator('input[type="password"]'),
    remember: form.getByRole("checkbox"),
    submit: form.getByRole("button", { name: /^(登录|Sign in|Login)$/i }),
    puzzle: form.locator(".fa-puzzle"),
  };
}

export async function signIn(page: Page, account: Account, baseURL: string) {
  const captchaResponse = page.waitForResponse(
    (response) => new URL(response.url()).origin === baseURL && matches(response, CAPTCHA, "GET")
  );
  await page.goto("/#/login");
  const captcha = await (await captchaResponse).json();
  expect(captcha.data?.enable === false, "后端必须在本地 E2E 实例关闭验证码").toBe(true);

  // 登录凭证只提交给配置的同源本地应用。
  await page.route(/\/system\/auth\/login(?:\?|$)/, (route) =>
    new URL(route.request().url()).origin === baseURL ? route.continue() : route.abort()
  );
  const form = accountForm(page);
  await expect(form.puzzle).toHaveCount(0);
  await form.username.fill(account.username);
  try {
    await form.password.fill(account.password);
  } catch {
    throw new Error("浏览器无法填写登录密码。");
  }
  await form.remember.check();
  const loginResponse = page.waitForResponse((response) => matches(response, LOGIN, "POST"));
  await form.submit.click();
  const login = await (await loginResponse).json();
  expect(login.success === true, "现有账号未通过登录认证").toBe(true);
  await page.waitForURL((url) => url.origin === baseURL && !url.hash.startsWith("#/login"));

  // 通过现有 API 选择真实授权的业务身份，只改变本次 Redis 会话。
  const token = await page.evaluate(() => localStorage.getItem("access_token"));
  expect(Boolean(token), "记住登录后应存在本地会话").toBe(true);
  const headers = { Authorization: `Bearer ${token}` };
  const options = await page.request.get(`${IDENTITY}/options`, { headers, maxRedirects: 0 });
  const body = await options.json();
  expect(
    body.data?.items?.some((item: { key: string }) => item.key === account.identityKey) === true,
    "配置的业务身份不在该账号的当前有效授权中"
  ).toBe(true);
  if (body.data.active !== account.identityKey) {
    const switched = await page.request.post(`${IDENTITY}/switch`, {
      headers,
      maxRedirects: 0,
      data: { key: account.identityKey },
    });
    expect((await switched.json()).data?.active === account.identityKey, "业务身份切换失败").toBe(
      true
    );
  }
}

export const test = base.extend<
  Record<never, never>,
  { account: Account; workerStorageState: string }
>({
  account: [
    // Playwright 要求用解构签名声明 fixture 依赖。
    // eslint-disable-next-line no-empty-pattern
    async ({}, use, workerInfo) => {
      const account = readAccounts()[workerInfo.project.name];
      if (!account) throw new Error("缺少当前 Playwright 项目的账号配置。");
      await use(account);
    },
    { scope: "worker" },
  ],
  workerStorageState: [
    async ({ browser, account }, use, workerInfo) => {
      const baseURL = workerInfo.project.use.baseURL!;
      await mkdir(authDirectory, { recursive: true, mode: 0o700 });
      // mkdir 的 mode 只对新建目录生效，已存在的目录也要收紧。
      await chmod(authDirectory, 0o700);
      const directory = await mkdtemp(join(authDirectory, `${workerInfo.project.name}-`));
      const statePath = join(directory, "state.json");
      try {
        const context = await browser.newContext({ baseURL, serviceWorkers: "block" });
        try {
          await signIn(await context.newPage(), account, baseURL);
          await writeFile(statePath, JSON.stringify(await context.storageState()), {
            flag: "wx",
            mode: 0o600,
          });
        } finally {
          await context.close();
        }
        await use(statePath);
      } finally {
        await rm(directory, { recursive: true, force: true });
      }
    },
    { scope: "worker" },
  ],
  storageState: ({ workerStorageState }, use) => use(workerStorageState),
});

export async function assertSession(page: Page, account: Account) {
  let loginRequests = 0;
  await page.route(/\/system\/auth\/login(?:\?|$)/, (route) => {
    loginRequests++;
    return route.abort();
  });
  const currentUser = page.waitForResponse((response) => matches(response, CURRENT_USER, "GET"));
  await page.goto("/");
  const profile = await (await currentUser).json();
  expect(profile.data?.username === account.username, "恢复后的会话应属于配置账号").toBe(true);
  await page.waitForURL((url) => Boolean(url.hash) && !url.hash.startsWith("#/login"));
  const active = await page.evaluate(async (url) => {
    const response = await fetch(url, {
      headers: { Authorization: `Bearer ${localStorage.getItem("access_token")}` },
      redirect: "error",
    });
    return (await response.json()).data?.active;
  }, `${IDENTITY}/options`);
  expect(active === account.identityKey, "恢复后的会话应保持选定的有效身份").toBe(true);
  expect(loginRequests, "恢复状态无需再次提交登录").toBe(0);
}
