/**
 * P3 AI 交互体系验收：智能问答、会话列表、后台任务、全局悬浮助手。
 *
 * 只跑一次（operations 项目），使用 super 的本地登录态；
 * SSE 与列表接口用路由 mock，避免依赖外部模型与真实任务执行。
 */
import { mkdirSync, readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { join } from "node:path";

import { expect, test } from "@playwright/test";
import type { Page } from "@playwright/test";

const ROOT = fileURLToPath(new URL("../../../", import.meta.url));
const SHOT_DIR = join(ROOT, "docs/ai/screenshots/p3");
const SUPER_STATE = fileURLToPath(new URL("./.auth/super.json", import.meta.url));

const SESSION = {
  id: 1,
  session_id: "ui-session-1",
  title: "接口验收会话",
  identity: { kind: "admin", role_code: "SUPER_ADMIN", dept_id: null },
  page_context: {},
  context: {},
  status: 0,
  message_count: 2,
  last_active_time: "2026-12-06T10:00:00+08:00",
  messages: [],
  created_time: "2026-12-06T10:00:00+08:00",
};

function sseBody() {
  const events = [
    { type: "intent", intent: { intent: "execute", entities: ["A1"] } },
    { type: "plan", steps: [{ step_id: "s1", tool: "search_knowledge", status: "pending" }] },
    { type: "tool", tool: "search_knowledge", step_id: "s1", status: "running" },
    {
      type: "step",
      step_id: "s1",
      tool: "search_knowledge",
      node: "知识库检索",
      status: "running",
    },
    {
      type: "tool",
      tool: "search_knowledge",
      step_id: "s1",
      status: "completed",
      duration_ms: 120,
    },
    {
      type: "step",
      step_id: "s1",
      tool: "search_knowledge",
      node: "知识库检索",
      status: "completed",
      duration_ms: 120,
    },
    { type: "content", content: "根据已核验证据，本月销售额为 150 万元。" },
    {
      type: "evidence",
      items: [
        {
          metric: "销售额",
          subject: "A1",
          period: "2026-10",
          value: "120",
          unit: "万元",
          verification_status: "verified",
          source_batch: "b1",
          as_of_date: "2026-11-30",
        },
        {
          metric: "销售额",
          subject: "A1",
          period: "2026-11",
          value: "150",
          unit: "万元",
          verification_status: "verified",
          source_batch: "b1",
          as_of_date: "2026-11-30",
        },
      ],
      knowledge: [
        {
          evidence_id: "k1",
          filename: "经营口径.pdf",
          page_number: 2,
          verification_status: "verified",
        },
      ],
    },
    {
      type: "done",
      trace: {
        model: "mock-model",
        duration_ms: 1200,
        token_usage: { model: "mock-model", total_tokens: 180 },
        intent: { intent: "execute", entities: ["A1"] },
        steps: [
          {
            type: "tool",
            tool: "search_knowledge",
            step_id: "s1",
            status: "completed",
            duration_ms: 120,
          },
        ],
      },
      budget: { tokens: 180 },
    },
  ];
  return `${events.map((event) => `data: ${JSON.stringify(event)}\n\n`).join("")}data: [DONE]\n\n`;
}

const TASKS = [
  {
    task_id: "task-1",
    session_id: SESSION.session_id,
    status: "completed",
    prompt: "整理当前会话的结论",
    result: { answer: "已完成汇总" },
    created_at: "2026-12-06T10:00:00+08:00",
  },
  {
    task_id: "task-2",
    session_id: SESSION.session_id,
    status: "failed",
    prompt: "生成周报",
    error: "模型调用失败",
    created_at: "2026-12-06T10:05:00+08:00",
  },
];

async function injectSuperAuth(page: Page) {
  const state = JSON.parse(readFileSync(SUPER_STATE, "utf8"));
  const token =
    state.origins
      ?.flatMap((origin: any) => origin.localStorage ?? [])
      .find((item: any) => item.name === "access_token")?.value ?? "";
  expect(token, "super 登录态缺失，请先采集 playwright/.auth/super.json").toBeTruthy();
  await page.addInitScript((value) => {
    localStorage.setItem("access_token", value);
    localStorage.setItem("remember_me", "true");
  }, token);
}

async function mockAgentApis(page: Page) {
  await page.route("**/api/v1/ai/agent/session/list**", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        code: 0,
        msg: "ok",
        data: { items: [SESSION], total: 1, page_no: 1, page_size: 50, has_next: false },
      }),
    })
  );
  await page.route("**/api/v1/ai/agent/session/create", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ code: 0, msg: "ok", data: SESSION }),
    })
  );
  await page.route("**/api/v1/ai/agent/session/detail/**", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ code: 0, msg: "ok", data: { ...SESSION, messages: [] } }),
    })
  );
  await page.route("**/api/v1/ai/agent/chat/stream", (route) =>
    route.fulfill({ status: 200, contentType: "text/event-stream", body: sseBody() })
  );
  await page.route("**/api/v1/ai/agent/task/list**", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ code: 0, msg: "ok", data: TASKS }),
    })
  );
  await page.route("**/api/v1/perf/user/identity/options**", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        code: 0,
        msg: "ok",
        data: { items: [], active: "admin:SUPER_ADMIN:0", default_key: null, stale: false },
      }),
    })
  );
}

async function goto(page: Page, hash: string) {
  await page.goto(`/${hash}`);
  const tour = page.locator(".el-tour");
  await tour.waitFor({ state: "visible", timeout: 3000 }).catch(() => {});
  if (await tour.count()) {
    const skip = tour.getByRole("button", { name: /跳过|Skip/i });
    if (await skip.count())
      await skip
        .first()
        .click({ timeout: 2000 })
        .catch(() => {});
  }
}

test.describe("P3 AI 交互体系", () => {
  test.setTimeout(120_000);

  test.beforeAll(() => {
    mkdirSync(SHOT_DIR, { recursive: true });
  });

  test("智能问答流式正文、步骤、证据与 Trace", async ({ page }) => {
    test.skip(test.info().project.name !== "operations", "全局验收只需要跑一次");
    await injectSuperAuth(page);
    await mockAgentApis(page);
    await goto(page, "#/ai-assistant/agent");
    await expect(page.locator(".agent-chat")).toBeVisible({ timeout: 20_000 });

    await page.locator(".agent-chat__composer textarea").fill("本月销售额是多少？");
    await page.getByRole("button", { name: "发送" }).click();

    await expect(page.locator(".agent-metric").first()).toContainText("销售额");
    await expect(page.locator(".agent-metrics")).toContainText("150");
    await expect(page.locator(".agent-chart")).toBeVisible();
    await expect(page.locator(".agent-chat__assistant .agent-chat__markdown")).toHaveCount(0);
    await expect(page.locator(".agent-trace summary").first()).toContainText("执行详情");
    await expect(page.locator(".agent-trace__steps")).toBeHidden();
    await page.locator(".agent-trace summary").first().click();
    await expect(page.locator(".agent-trace__steps")).toBeVisible();
    await page.locator(".agent-trace summary").first().click();
    await expect(page.locator(".agent-result__details:not([open])")).toBeVisible();
    await expect(page.locator(".agent-knowledge")).toContainText("经营口径.pdf");
    // 等本轮结束后再截图，避免停留在「正在分析」的瞬时状态。
    await expect(page.locator(".agent-trace__live")).toHaveCount(0);
    await page.screenshot({ path: join(SHOT_DIR, "01-agent-chat.png") });

    // 深色主题：应用通过 html.dark 切换 Element Plus 变量，验证核心组件不写死浅色。
    await page.evaluate(() => document.documentElement.classList.add("dark"));
    await page.waitForTimeout(300);
    await page.screenshot({ path: join(SHOT_DIR, "05-agent-chat-dark.png") });
    await page.evaluate(() => document.documentElement.classList.remove("dark"));
  });

  test("全局助手右侧停靠、最小化与恢复", async ({ page }) => {
    test.skip(test.info().project.name !== "operations", "全局验收只需要跑一次");
    await injectSuperAuth(page);
    await mockAgentApis(page);
    await goto(page, "#/dashboard");
    const launcher = page.getByTestId("agent-launcher");
    await expect(launcher).toBeVisible({ timeout: 20_000 });
    const content = page.locator("#app-content");
    const width = await content.evaluate((el) => el.clientWidth);
    await launcher.click();
    const floating = page.getByTestId("agent-floating");
    await expect(floating).toBeVisible();
    await expect(floating.getByRole("heading", { name: "智汇 · 全局助手" })).toBeVisible();
    await expect(floating.getByTestId("open-full-assistant")).toBeVisible();
    const dock = page.getByTestId("agent-dock");
    await expect(dock.getByTestId("agent-floating")).toBeVisible();
    expect(await content.evaluate((el) => el.clientWidth)).toBeLessThan(width);
    expect(
      (await content.boundingBox())!.x + (await content.boundingBox())!.width
    ).toBeLessThanOrEqual((await dock.boundingBox())!.x);
    await expect(floating.getByText("智能导航")).toBeVisible();
    await expect(floating.getByText("我要填自评", { exact: false })).toBeVisible();
    await floating.screenshot({ path: test.info().outputPath("floating-assistant.png") });
    await floating.getByRole("button", { name: "最小化" }).click();
    await expect(floating).toHaveCount(0);
    await expect(dock).toBeHidden();
    expect(await content.evaluate((el) => el.clientWidth)).toBe(width);
    await expect(launcher).toBeVisible();
    await launcher.click();
    await expect(floating).toBeVisible();

    const thread = floating.locator(".agent-chat__messages");
    const input = floating.locator("textarea");
    for (let i = 1; i <= 5; i++) {
      await input.fill("本月销售额是多少？");
      await input.press("Enter");
      await expect(thread.locator(".agent-chart")).toHaveCount(i);
      await expect(floating.getByRole("button", { name: "发送" })).toBeVisible();
    }
    const header = floating.locator("header.ai-head");
    const footer = floating.locator(".ai-composer");
    const top = await header.boundingBox();
    const bottom = await footer.boundingBox();
    await expect.poll(() => thread.evaluate((el) => el.scrollTop)).toBeGreaterThan(0);
    await thread.evaluate((el) => el.scrollTo(0, 0));
    await expect(thread.locator(".agent-thread__question").first()).toBeInViewport();
    expect(await header.boundingBox()).toEqual(top);
    expect(await footer.boundingBox()).toEqual(bottom);
    await page.setViewportSize({ width: 390, height: 844 });
    await expect(floating).toBeInViewport();
    await expect.poll(() => thread.evaluate((el) => el.scrollWidth - el.clientWidth)).toBe(0);
    await input.fill("第一行\n第二行\n第三行");
    await expect.poll(async () => (await input.boundingBox())?.height).toBeGreaterThan(48);
    await floating.getByRole("button", { name: "开启新对话" }).click();
    await expect(input).toHaveValue("");
    await expect(floating.getByText("制度问答")).toBeVisible();
    await expect.poll(() => floating.evaluate((el) => el.scrollWidth - el.clientWidth)).toBe(0);
  });

  test("会话列表与后台任务页面", async ({ page }) => {
    test.skip(test.info().project.name !== "operations", "全局验收只需要跑一次");
    await injectSuperAuth(page);
    await mockAgentApis(page);

    await goto(page, "#/ai-assistant/sessions");
    await expect(page.locator(".el-table")).toContainText("接口验收会话", { timeout: 20_000 });
    await page.screenshot({ path: join(SHOT_DIR, "03-sessions.png") });

    await goto(page, "#/ai-assistant/tasks");
    await expect(page.locator(".el-table")).toContainText("整理当前会话的结论", {
      timeout: 20_000,
    });
    await expect(page.locator(".el-table")).toContainText("失败");
    await page.screenshot({ path: join(SHOT_DIR, "04-tasks.png") });
  });
});
