import { expect } from "@playwright/test";
import type { APIRequestContext } from "@playwright/test";
import type { Account } from "./accounts";
import { test } from "./fixtures";

/**
 * 同一真实账号被多个 worktree/worker 并发登录时，服务端按每次登录生成的 session_id
 * 分别保存令牌与业务身份。两个独立的请求上下文等价于两个进程的登录会话。
 */
const API = "/api/v1";

test.beforeEach(({ captchaEnabled }) => {
  test.skip(captchaEnabled, "并发登录用例需要关闭验证码的回环实例");
});

interface Session {
  token: string;
  headers: { Authorization: string };
}

async function openSession(request: APIRequestContext, account: Account): Promise<Session> {
  const login = await request.post(`${API}/system/auth/login`, {
    maxRedirects: 0,
    form: { username: account.username, password: account.password },
  });
  const body = await login.json();
  expect(body.success, "同一账号并发登录失败").toBe(true);
  return {
    token: body.data.access_token,
    headers: { Authorization: `Bearer ${body.data.access_token}` },
  };
}

async function identityOptions(request: APIRequestContext, session: Session) {
  const response = await request.get(`${API}/perf/user/identity/options`, {
    headers: session.headers,
    maxRedirects: 0,
  });
  expect(response.status()).toBe(200);
  return (await response.json()).data as { items: Array<{ key: string }>; active: string | null };
}

async function switchTo(request: APIRequestContext, session: Session, key: string) {
  const response = await request.post(`${API}/perf/user/identity/switch`, {
    headers: session.headers,
    maxRedirects: 0,
    data: { key },
  });
  expect((await response.json()).data?.active).toBe(key);
}

test("同一账号的独立会话互不覆盖令牌与业务身份", async ({ playwright, baseURL, account }) => {
  const first = await playwright.request.newContext({ baseURL });
  const second = await playwright.request.newContext({ baseURL });
  try {
    const [a, b] = await Promise.all([openSession(first, account), openSession(second, account)]);
    expect(a.token !== b.token, "每次登录都应生成独立令牌").toBe(true);

    const options = await identityOptions(first, a);
    const keys = options.items.map((item) => item.key);
    const [keyA, keyB] = keys;
    if (!keyA || !keyB) {
      test.skip(true, "当前账号只有一个业务身份，无法验证身份互不覆盖");
      return;
    }

    await Promise.all([switchTo(first, a, keyA), switchTo(second, b, keyB)]);
    expect((await identityOptions(first, a)).active, "会话 A 的身份被覆盖").toBe(keyA);
    expect((await identityOptions(second, b)).active, "会话 B 的身份被覆盖").toBe(keyB);

    // 第三处并发登录不能让前两个会话失效或改选身份。
    const third = await playwright.request.newContext({ baseURL });
    try {
      const c = await openSession(third, account);
      expect(c.token !== a.token && c.token !== b.token, "第三次登录应生成独立令牌").toBe(true);
      expect((await identityOptions(first, a)).active).toBe(keyA);
      expect((await identityOptions(second, b)).active).toBe(keyB);
    } finally {
      await third.dispose();
    }
  } finally {
    await first.dispose();
    await second.dispose();
  }
});
