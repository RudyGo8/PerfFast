/**
 * 全局悬浮助手视觉对齐验收：PerfFast 与 SopFast feature 分支逐项对比。
 *
 * - PerfFast 使用本地开发环境（5180）与已保存的 super 登录态；
 * - SopFast 只做前端视觉对比：接口用路由 mock 固定，未启动时自动跳过；
 * - 三态截图：入口、展开、最小化；并比较入口/停靠窗/窗口的几何与圆角。
 */
import { mkdirSync, readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { join } from "node:path";

import { expect, test } from "@playwright/test";
import type { Page } from "@playwright/test";

const ROOT = fileURLToPath(new URL("../../../", import.meta.url));
const SHOT_DIR = join(ROOT, "docs/ai/screenshots/floating-parity");
const SUPER_STATE = fileURLToPath(new URL("./.auth/super.json", import.meta.url));
const SOPFAST_URL = process.env.SOPFAST_URL || "http://127.0.0.1:5182/web/";

const SESSION = {
  id: 1,
  session_id: "parity-session",
  title: "对齐验收会话",
  identity: { kind: "admin", role_code: "SUPER_ADMIN", dept_id: null },
  page_context: {},
  context: {},
  status: 0,
  message_count: 0,
  last_active_time: null,
  messages: [],
};

const SSE = [
  { type: "intent", intent: { intent: "execute", entities: [] } },
  { type: "step", step_id: "s1", tool: "perf_query_org", node: "组织查询", status: "completed" },
  { type: "content", content: "跨页回答保持。" },
  {
    type: "done",
    trace: {
      model: "mock",
      duration_ms: 10,
      token_usage: { model: "mock", total_tokens: 5 },
      steps: [],
    },
    budget: {},
  },
]
  .map((event) => `data: ${JSON.stringify(event)}\n\n`)
  .join("");

function injectSuperAuth(page: Page) {
  const state = JSON.parse(readFileSync(SUPER_STATE, "utf8"));
  const token =
    state.origins
      ?.flatMap((origin: any) => origin.localStorage ?? [])
      .find((item: any) => item.name === "access_token")?.value ?? "";
  expect(token, "super 登录态缺失，请先采集 playwright/.auth/super.json").toBeTruthy();
  return page.addInitScript((value) => {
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
        data: { items: [SESSION], total: 1, page_no: 1, page_size: 50, has_next: false },
      }),
    })
  );
  await page.route("**/api/v1/ai/agent/session/create", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ code: 0, data: SESSION }),
    })
  );
  await page.route("**/api/v1/ai/agent/chat/stream", (route) =>
    route.fulfill({
      status: 200,
      contentType: "text/event-stream",
      body: `${SSE}data: [DONE]\n\n`,
    })
  );
  await page.route("**/api/v1/perf/user/identity/options**", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        code: 0,
        data: { items: [], active: "admin:SUPER_ADMIN:0", default_key: null, stale: false },
      }),
    })
  );
}

const sidebar = (page: Page) => page.locator("#app-sidebar");

/** 首页是壳层页（meta.shellRoute），没有悬浮入口：验收统一直接进业务页「工作台」。 */
async function gotoPerf(page: Page) {
  await page.goto("/#/dashboard");
  await expect(page.getByTestId("agent-launcher")).toBeVisible({ timeout: 20_000 });
}

const SOP_MENUS = [
  {
    id: 1,
    title: "S&OP 分析",
    type: 1,
    route_path: "/sop-analysis",
    route_name: "SopAnalysis",
    icon: "",
    hidden: false,
    keep_alive: true,
    affix: false,
    always_show: true,
    children: [
      {
        id: 2,
        title: "工作台",
        type: 2,
        route_path: "workspace",
        route_name: "SopAnalysisWorkspace",
        component_path: "module_sop/dashboard/index",
        permission: "module_sop:data:query",
        hidden: false,
        keep_alive: true,
        affix: false,
        always_show: false,
        children: [
          {
            id: 3,
            title: "AI 分析",
            type: 3,
            permission: "module_sop:chat:stream",
            hidden: true,
            children: [],
          },
        ],
      },
    ],
  },
];

async function openSopFast(page: Page) {
  await page.route("**/api/v1/**", async (route) => {
    const url = route.request().url();
    let data: unknown = null;
    if (url.includes("/system/user/current/info")) {
      data = {
        id: 2,
        username: "admin",
        nickname: "管理员",
        avatar: "",
        is_superuser: true,
        roles: [{ id: 1, name: "超级管理员", code: "ROLE_ROOT" }],
        menus: SOP_MENUS,
        dept_id: null,
      };
    } else if (url.includes("/system/params/init/config")) {
      data = [];
    } else if (url.includes("/system/menu")) {
      data = [];
    }
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ code: 0, msg: "ok", data }),
    });
  });
  await page.addInitScript(() => {
    localStorage.setItem("access_token", "mock-token");
    localStorage.setItem("refresh_token", "mock-refresh");
    localStorage.setItem("remember_me", "true");
  });
  await page.goto(`${SOPFAST_URL}#/sop-analysis/workspace`, { waitUntil: "domcontentloaded" });
}

async function measure(page: Page, selector: string) {
  return page.locator(selector).evaluate((element) => {
    const style = getComputedStyle(element);
    const rect = element.getBoundingClientRect();
    return {
      x: Math.round(rect.x),
      y: Math.round(rect.y),
      width: Math.round(rect.width),
      height: Math.round(rect.height),
      radius: style.borderRadius,
      shadow: style.boxShadow,
    };
  });
}

test.describe("全局悬浮助手与 SopFast 对齐", () => {
  test.setTimeout(150_000);
  test.beforeAll(() => mkdirSync(SHOT_DIR, { recursive: true }));

  test("入口、展开与最小化三态视觉一致", async ({ page, request }) => {
    test.skip(test.info().project.name !== "operations", "视觉验收只需要跑一次");
    const sopReachable = await request
      .get(SOPFAST_URL)
      .then((response) => response.ok())
      .catch(() => false);
    test.skip(!sopReachable, "SopFast 前端未启动（默认 5182）");

    await injectSuperAuth(page);
    await mockAgentApis(page);
    await gotoPerf(page);
    const perfLauncher = page.locator(".agent-ai-launcher");
    await expect(perfLauncher).toBeVisible({ timeout: 20_000 });
    const perfLauncherBox = await measure(page, ".agent-ai-launcher");
    await page.screenshot({ path: join(SHOT_DIR, "01-perf-launcher.png") });
    await perfLauncher.click();
    await expect(page.locator(".agent-ai-window")).toBeVisible();
    const perf = {
      launcher: perfLauncherBox,
      window: await measure(page, ".agent-ai-window"),
      dock: await measure(page, ".agent-ai-dock"),
    };
    await page.screenshot({ path: join(SHOT_DIR, "02-perf-expanded.png") });
    await page.evaluate(() => document.documentElement.classList.add("dark"));
    await page.waitForTimeout(200);
    await page.screenshot({ path: join(SHOT_DIR, "02b-perf-dark.png") });
    await page.evaluate(() => document.documentElement.classList.remove("dark"));
    await page.getByTestId("agent-floating").getByRole("button", { name: "最小化" }).click();
    await page.screenshot({ path: join(SHOT_DIR, "03-perf-minimized.png") });

    await openSopFast(page);
    const sopLauncher = page.locator(".sop-ai-launcher");
    await expect(sopLauncher).toBeVisible({ timeout: 20_000 });
    await page.screenshot({ path: join(SHOT_DIR, "04-sop-launcher.png") });
    const sop = {
      launcher: await measure(page, ".sop-ai-launcher"),
      window: null as Awaited<ReturnType<typeof measure>> | null,
      dock: null as Awaited<ReturnType<typeof measure>> | null,
    };
    await sopLauncher.click();
    await expect(page.locator(".sop-ai-window")).toBeVisible();
    sop.window = await measure(page, ".sop-ai-window");
    sop.dock = await measure(page, ".sop-ai-dock");
    await page.screenshot({ path: join(SHOT_DIR, "05-sop-expanded.png") });
    await page.evaluate(() => document.documentElement.classList.add("dark"));
    await page.waitForTimeout(200);
    await page.screenshot({ path: join(SHOT_DIR, "05b-sop-dark.png") });
    await page.evaluate(() => document.documentElement.classList.remove("dark"));
    await page.getByRole("button", { name: "最小化" }).click();
    await page.screenshot({ path: join(SHOT_DIR, "06-sop-minimized.png") });

    // 入口与停靠窗尺寸、圆角必须一致；纵向位置只允许应用顶栏高度造成的少量差异。
    expect(sop.launcher.width).toBe(perf.launcher.width);
    expect(sop.launcher.height).toBe(perf.launcher.height);
    expect(Math.abs(sop.launcher.x - perf.launcher.x)).toBeLessThanOrEqual(1);
    expect(Math.abs(sop.launcher.y - perf.launcher.y)).toBeLessThanOrEqual(4);
    expect(sop.window.width).toBe(perf.window.width);
    expect(sop.window.radius).toBe(perf.window.radius);
    expect(sop.window.shadow).toBe(perf.window.shadow);
    expect(Math.abs(sop.window.y - perf.window.y)).toBeLessThanOrEqual(8);
    expect(Math.abs(sop.window.height - perf.window.height)).toBeLessThanOrEqual(8);
    expect(sop.dock.width).toBe(perf.dock.width);
  });

  test("窄屏改为上下停靠且页面不横向溢出", async ({ page, request }) => {
    test.skip(test.info().project.name !== "operations", "响应式验收只需要跑一次");
    const sopReachable = await request
      .get(SOPFAST_URL)
      .then((response) => response.ok())
      .catch(() => false);
    test.skip(!sopReachable, "SopFast 前端未启动（默认 5182）");
    await page.setViewportSize({ width: 1000, height: 800 });

    await injectSuperAuth(page);
    await mockAgentApis(page);
    await gotoPerf(page);
    await page.getByTestId("agent-launcher").click();
    await expect(page.getByTestId("agent-floating")).toBeVisible();
    const perfOverflow = await page.evaluate(
      () => document.documentElement.scrollWidth - window.innerWidth
    );
    const perfDock = await measure(page, ".agent-ai-dock");
    expect(perfOverflow).toBeLessThanOrEqual(1);
    expect(perfDock.width).toBeGreaterThan(700);
    await page.screenshot({ path: join(SHOT_DIR, "08-perf-narrow.png") });

    await openSopFast(page);
    await page.locator(".sop-ai-launcher").click();
    await expect(page.locator(".sop-ai-window")).toBeVisible();
    const sopOverflow = await page.evaluate(
      () => document.documentElement.scrollWidth - window.innerWidth
    );
    const sopDock = await measure(page, ".sop-ai-dock");
    expect(sopOverflow).toBeLessThanOrEqual(1);
    expect(sopDock.width).toBeGreaterThan(700);
    await page.screenshot({ path: join(SHOT_DIR, "09-sop-narrow.png") });
  });

  test("切换页面收起浮窗、最小化恢复与会话保留", async ({ page }) => {
    test.skip(test.info().project.name !== "operations", "交互验收只需要跑一次");
    await injectSuperAuth(page);
    await mockAgentApis(page);
    await gotoPerf(page);
    const launcher = page.getByTestId("agent-launcher");
    await expect(launcher).toBeVisible({ timeout: 20_000 });
    await launcher.click();
    const floating = page.getByTestId("agent-floating");
    await expect(floating).toBeVisible();
    await floating.locator(".ai-composer input").fill("测试跨页");
    await floating.locator(".ai-composer input").press("Enter");
    await expect(floating.locator(".ai-turn.is-assistant")).toContainText("跨页回答保持", {
      timeout: 20_000,
    });

    // 与 SopFast 一致：切到其他页面不保留展开的浮窗，只保留入口。
    await sidebar(page).locator(".el-sub-menu__title", { hasText: "指标管理" }).first().click();
    await sidebar(page).locator(".el-menu-item", { hasText: "指标库" }).first().click();
    await page.waitForURL(/#\/index\/library/, { timeout: 15_000 });
    await expect(floating).toHaveCount(0);
    await expect(page.getByTestId("agent-dock")).toBeHidden();
    await expect(launcher).toBeVisible();
    await page.screenshot({ path: join(SHOT_DIR, "07-perf-cross-page.png") });

    // 再次点击入口才展开，上一轮的会话与消息仍在 store 中。
    await launcher.click();
    await expect(floating).toBeVisible();
    await expect(floating.locator(".ai-turn.is-assistant")).toContainText("跨页回答保持");

    await floating.getByRole("button", { name: "最小化" }).click();
    await expect(floating).toHaveCount(0);
    await expect(page.getByTestId("agent-dock")).toBeHidden();
    await launcher.click();
    await expect(floating).toBeVisible();
  });

  test("首页不出现悬浮入口，只有业务页显示", async ({ page }) => {
    test.skip(test.info().project.name !== "operations", "入口可见性验收只需要跑一次");
    await injectSuperAuth(page);
    await mockAgentApis(page);
    await page.goto("/#/home");
    await expect(
      sidebar(page).locator(".el-menu-item", { hasText: "工作台" }).first()
    ).toBeVisible();
    // 与 SopFast 一致：壳层首页不发布业务语境，入口与窗口都不出现。
    await expect(page.locator(".agent-ai-launcher")).toHaveCount(0);
    await expect(page.locator(".agent-ai-window")).toHaveCount(0);

    await sidebar(page).locator(".el-menu-item", { hasText: "工作台" }).first().click();
    await page.waitForURL(/#\/dashboard/, { timeout: 15_000 });
    await expect(page.getByTestId("agent-launcher")).toBeVisible();

    await sidebar(page).locator(".el-menu-item", { hasText: "首页" }).first().click();
    await page.waitForURL(/#\/home/, { timeout: 15_000 });
    await expect(page.locator(".agent-ai-launcher")).toHaveCount(0);
  });
});
