import { test as base, expect } from "@playwright/test";
import type { Page } from "@playwright/test";
import { readAccounts, readAuthState, storageStatePath } from "./accounts";
import type { Account } from "./accounts";
import { CAPTCHA, ensureIdentity, matches } from "./login";

export { matches, signIn } from "./login";

const CURRENT_USER = "/api/v1/system/user/current/info";
const IDENTITY = "/api/v1/perf/user/identity";

/**
 * 每个角色项目复用本地采集的登录态（playwright/.auth/<项目>.json），
 * 测试进程不再自行登录：验证码保持开启，失效时由 test:e2e:auth 重新采集。
 */
export const test = base.extend<
  Record<never, never>,
  { account: Account; captchaEnabled: boolean; workerStorageState: string }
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
  captchaEnabled: [
    async ({ playwright }, use, workerInfo) => {
      const request = await playwright.request.newContext({
        baseURL: workerInfo.project.use.baseURL!,
      });
      try {
        const response = await request.get(CAPTCHA);
        await use((await response.json()).data?.enable === true);
      } finally {
        await request.dispose();
      }
    },
    { scope: "worker" },
  ],
  workerStorageState: [
    async ({ playwright, account }, use, workerInfo) => {
      const name = workerInfo.project.name;
      // 登录态缺失或令牌失效直接报错，提示重新采集；测试进程不静默登录。
      const { token } = readAuthState(name);
      const request = await playwright.request.newContext({
        baseURL: workerInfo.project.use.baseURL!,
      });
      try {
        await ensureIdentity(request, account, { Authorization: `Bearer ${token}` });
      } finally {
        await request.dispose();
      }
      await use(storageStatePath(name));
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
  expect(profile.data?.username === account.username, "复用的登录态应属于配置账号").toBe(true);
  await page.waitForURL((url) => Boolean(url.hash) && !url.hash.startsWith("#/login"));
  const active = await page.evaluate(async (url) => {
    const response = await fetch(url, {
      headers: { Authorization: `Bearer ${localStorage.getItem("access_token")}` },
      redirect: "error",
    });
    return (await response.json()).data?.active;
  }, `${IDENTITY}/options`);
  expect(active === account.identityKey, "复用的登录态应保持选定的有效身份").toBe(true);
  expect(loginRequests, "复用登录态时不应再次提交登录").toBe(0);
}
