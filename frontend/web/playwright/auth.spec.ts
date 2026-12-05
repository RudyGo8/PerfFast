import { assertSession, test } from "./fixtures";

test("使用已有账号的业务身份加载工作台", async ({ page, account }) => {
  await assertSession(page, account);
});

test("新浏览器上下文复用已验证的身份", async ({ page, account }) => {
  await assertSession(page, account);
});
