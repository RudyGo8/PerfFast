/**
 * P6.3 指标治理页面验收：详情抽屉健康度/相似指标与指标库批量诊断。
 *
 * 健康度与批量接口用固定响应验证 UI；列表与详情走真实开发库数据。
 */
import { mkdirSync, readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { join } from "node:path";

import { expect, test } from "@playwright/test";
import type { Page } from "@playwright/test";

const ROOT = fileURLToPath(new URL("../../../", import.meta.url));
const SHOT_DIR = join(ROOT, "docs/ai/screenshots/p6");
const AUTH_STATE = fileURLToPath(new URL("./.auth/operations.json", import.meta.url));

const DIMENSIONS = [
  { code: "completeness", label: "完整性", weight: 0.2, status: "pass", score: 100, rules: [] },
  {
    code: "standardization",
    label: "规范性",
    weight: 0.15,
    status: "warn",
    score: 92,
    rules: [
      {
        code: "attribute",
        label: "指标属性",
        status: "warn",
        detail: "未标记标准属性。",
        basis: "biz_index_library.attribute",
        suggestion: "标记标准属性。",
      },
      {
        code: "unit",
        label: "计量单位",
        status: "unassessed",
        detail: "指标主数据未单独存储计量单位。",
        basis: "biz_index_library 无 unit 字段",
        suggestion: "",
      },
    ],
  },
  { code: "consistency", label: "一致性", weight: 0.15, status: "pass", score: 100, rules: [] },
  { code: "duplication", label: "重复性", weight: 0.15, status: "pass", score: 100, rules: [] },
  { code: "activity", label: "活跃度", weight: 0.15, status: "pass", score: 100, rules: [] },
  { code: "lifecycle", label: "生命周期", weight: 0.1, status: "pass", score: 100, rules: [] },
  { code: "relation", label: "关联性", weight: 0.1, status: "pass", score: 100, rules: [] },
];

const HEALTH = {
  index_id: 5,
  code: "B001",
  name: "AI建设与成果",
  index_type: "业务指标",
  category: "通用业务",
  status: 0,
  version: 1,
  score: 88,
  grade: "good",
  rule_version: "index-health/v1",
  dimensions: DIMENSIONS,
  unassessed: ["规范性"],
  relations: {
    usage_count: 2,
    contract_refs: 1,
    strategy_refs: 3,
    demand_refs: 0,
    version_count: 2,
    in_flight: 0,
    duplicate_names: 0,
  },
  suggestions: [
    {
      action: "review",
      label: "人工复核",
      reason: "指标存在经营合约引用，不能直接废弃。",
      safe: false,
      blocked_by: ["经营合约引用（名称快照匹配 1 行为潜在影响）"],
    },
  ],
  facts: [],
  warnings: [],
  elapsed_ms: 12,
  generated_at: "",
};

const SIMILAR = {
  name: "AI建设与成果",
  exact: [],
  similar: [
    {
      id: 24,
      name: "专利申请数量",
      code: "B002",
      index_type: "业务指标",
      status: 0,
      version: 1,
      similarity: 0.66,
      match_type: "semantic",
      level: "medium",
      difference: "对象不同：一个是 AI 成果，一个是专利数量。",
      suggestion: "可参考，不建议直接复用。",
    },
  ],
  has_risk: false,
  source: "vector",
  warnings: [],
  model: "",
  facts: [],
  evidence: [],
  elapsed_ms: 10,
  generated_at: "",
};

const BATCH = {
  status: "completed",
  task_id: null,
  total: 1,
  items: [
    {
      index_id: 5,
      code: "B001",
      name: "AI建设与成果",
      index_type: "业务指标",
      category: "通用业务",
      status: 0,
      version: 1,
      score: 88,
      grade: "good",
      rule_version: "index-health/v1",
      dimensions: DIMENSIONS,
      unassessed: ["规范性"],
      relations: HEALTH.relations,
      suggestions: HEALTH.suggestions,
      facts: [],
      warnings: [],
      elapsed_ms: 12,
      generated_at: "",
    },
  ],
  failed: [],
  summary: { total: 1, assessed: 1, average_score: 88, rule_version: "index-health/v1" },
  truncated: false,
  rule_version: "index-health/v1",
  elapsed_ms: 12,
};

async function injectAuth(page: Page) {
  const state = JSON.parse(readFileSync(AUTH_STATE, "utf8"));
  const token =
    state.origins
      ?.flatMap((origin: any) => origin.localStorage ?? [])
      .find((item: any) => item.name === "access_token")?.value ?? "";
  expect(token, "operations 登录态缺失").toBeTruthy();
  await page.addInitScript((value) => {
    localStorage.setItem("access_token", value);
    localStorage.setItem("remember_me", "true");
  }, token);
}

async function openLibrary(page: Page) {
  await page.route("**/api/v1/perf/index/ai/health", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ code: 0, data: [HEALTH] }),
    })
  );
  await page.route("**/api/v1/perf/index/ai/similar", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ code: 0, data: SIMILAR }),
    })
  );
  await page.route("**/api/v1/perf/index/ai/health/batch", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ code: 0, data: BATCH }),
    })
  );
  await page.route("**/api/v1/perf/index/detail/*", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        code: 0,
        data: {
          id: 24,
          name: "专利申请数量",
          code: "B002",
          index_type: "业务指标",
          category: "通用业务",
          definition: "统计年度内被受理的专利申请数量",
          status: 0,
          version: 1,
          dept_ids: [],
          dept_names: [],
        },
      }),
    })
  );
  await page.goto("/#/index/library");
  // 「新版本已发布」通知会遮挡点击，先关掉。
  const notice = page.locator(".el-notification .el-notification__closeBtn");
  if (await notice.count())
    await notice
      .first()
      .click({ timeout: 2000 })
      .catch(() => {});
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
  await expect(page.locator(".el-table-v2__row").first()).toBeVisible({ timeout: 20_000 });
}

test.describe("P6.3 指标治理", () => {
  test.setTimeout(120_000);
  test.beforeAll(() => mkdirSync(SHOT_DIR, { recursive: true }));

  test("详情抽屉按需展示七维健康度、治理建议与相似指标", async ({ page }) => {
    test.skip(test.info().project.name !== "operations", "页面验收只需要跑一次");
    await injectAuth(page);
    await openLibrary(page);

    await page.locator(".el-table-v2__row").first().locator("button").first().click();
    const drawer = page.locator(".el-drawer").first();
    await expect(drawer).toBeVisible({ timeout: 15_000 });

    // 打开详情不触发健康度请求；点击后才按需计算。
    await drawer.getByRole("button", { name: "健康度诊断" }).click();
    await expect(drawer.locator(".index-health__score")).toHaveText("88");
    await expect(drawer).toContainText("index-health/v1");
    await expect(drawer.locator(".index-health__dimension")).toHaveCount(7);
    await expect(drawer).toContainText("未计入总分");
    await expect(drawer).toContainText("人工复核");
    await expect(drawer).toContainText("经营合约引用");
    await page.screenshot({ path: join(SHOT_DIR, "01-health.png") });

    await drawer.getByRole("button", { name: "加载相似指标" }).click();
    await expect(drawer).toContainText("专利申请数量");
    await expect(drawer).toContainText("对象不同");
    await page.evaluate(() => document.documentElement.classList.add("dark"));
    await page.waitForTimeout(200);
    await page.screenshot({ path: join(SHOT_DIR, "02-similar-dark.png") });
    await page.evaluate(() => document.documentElement.classList.remove("dark"));

    await drawer.getByRole("button", { name: "查看" }).first().click();
    await expect(page.locator(".el-drawer").filter({ hasText: "专利申请数量" })).toBeVisible();
    await page.screenshot({ path: join(SHOT_DIR, "03-open-original.png") });
  });

  test("指标库批量诊断按筛选范围返回汇总与逐条结果", async ({ page }) => {
    test.skip(test.info().project.name !== "operations", "页面验收只需要跑一次");
    await injectAuth(page);
    await openLibrary(page);

    await page.getByRole("button", { name: "批量诊断" }).click();
    const dialog = page.locator(".el-dialog").filter({ hasText: "指标批量诊断" }).first();
    await expect(dialog).toBeVisible({ timeout: 15_000 });
    await dialog.getByRole("button", { name: /诊断当前筛选/ }).click();
    await expect(dialog).toContainText("诊断结果");
    await expect(dialog).toContainText("平均 88 分");
    await expect(dialog).toContainText("人工复核");
    await page.screenshot({ path: join(SHOT_DIR, "04-batch.png") });
  });
});
