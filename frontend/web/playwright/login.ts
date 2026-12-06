import { expect } from "@playwright/test";
import type { APIRequestContext, Page, Response } from "@playwright/test";
import type { Account } from "./accounts";

const API = "/api/v1";
export const CAPTCHA = `${API}/system/auth/captcha/get`;
const LOGIN = `${API}/system/auth/login`;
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

/**
 * 校验令牌仍有效，并把会话切到配置的业务身份。
 *
 * 登录态文件被复用后只剩一个令牌，身份错位时在这里纠正；令牌失效直接抛错，
 * 由调用方提示重新采集，不做静默登录。
 */
export async function ensureIdentity(
  request: APIRequestContext,
  account: Account,
  headers: Record<string, string>
): Promise<void> {
  const hint = "请运行 pnpm test:e2e:auth --account=<角色> 重新登录。";
  const profile = await request.get(CURRENT_USER, { headers });
  const profileBody = profile.ok() ? await profile.json() : null;
  if (profileBody?.data?.username !== account.username) {
    throw new Error(`登录态已失效或不属于账号 ${account.username}。${hint}`);
  }

  const optionsResponse = await request.get(`${IDENTITY}/options`, { headers });
  const options = (await optionsResponse.json()).data;
  if (!options?.items?.some((item: { key: string }) => item.key === account.identityKey)) {
    throw new Error(`业务身份 ${account.identityKey} 不在账号 ${account.username} 的当前授权中。`);
  }
  if (options.active === account.identityKey) return;

  const switched = await request.post(`${IDENTITY}/switch`, {
    headers,
    data: { key: account.identityKey },
  });
  if ((await switched.json()).data?.active !== account.identityKey) {
    throw new Error(`业务身份切换失败：${account.identityKey}。`);
  }
}

/** 账号密码自动登录。仅用于关闭验证码的回环实例，验证码校验必须保持开启。 */
export async function signIn(page: Page, account: Account, baseURL: string) {
  const captchaResponse = page.waitForResponse(
    (response) => new URL(response.url()).origin === baseURL && matches(response, CAPTCHA, "GET")
  );
  await page.goto("/#/login");
  const captcha = await (await captchaResponse).json();
  expect(captcha.data?.enable === false, "自动登录只允许在关闭验证码的回环实例运行").toBe(true);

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

  const token = await page.evaluate(() => localStorage.getItem("access_token"));
  expect(Boolean(token), "记住登录后应存在本地会话").toBe(true);
  await ensureIdentity(page.request, account, { Authorization: `Bearer ${token}` });
}
