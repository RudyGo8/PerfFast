import { assertSession, test } from "./fixtures";
import { signIn } from "./login";

test("持久化登录态直接加载工作台", async ({ page, account }) => {
  await assertSession(page, account);
});

test("新浏览器上下文复用同一登录态", async ({ page, account }) => {
  await assertSession(page, account);
});

test("回环实例关闭验证码时可用账号密码自动登录", async ({
  browser,
  account,
  baseURL,
  captchaEnabled,
}) => {
  test.skip(captchaEnabled, "当前实例开启验证码，自动登录只在关闭验证码的回环实例运行");
  // 不复用登录态，从独立上下文走完整账号密码登录（验证码校验保持开启）。
  const context = await browser.newContext({ baseURL, serviceWorkers: "block" });
  try {
    await signIn(await context.newPage(), account, baseURL!);
  } finally {
    await context.close();
  }
});
