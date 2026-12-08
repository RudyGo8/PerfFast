/**
 * P4.2.2 新增指标弹窗 AI 语义查重验收。
 *
 * 查重接口用固定响应验证 UI；真实向量/模型结果由接口验收脚本覆盖。
 */
import { mkdirSync, readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { join } from "node:path";

import { expect, test } from "@playwright/test";
import type { Page } from "@playwright/test";

const ROOT = fileURLToPath(new URL("../../../", import.meta.url));
const SHOT_DIR = join(ROOT, "docs/ai/screenshots/p4-2-2");
const AUTH_STATE = fileURLToPath(new URL("./.auth/operations.json", import.meta.url));

const DRAFT_NAME = "研发项目按时交付率";
const DRAFT_DEFINITION = "统计研发部门在计划时间内完成交付的项目占比";

const SIMILAR = [
  {
    id: 5,
    uuid: "u5",
    name: "准时交付率（OTD）",
    code: "B018",
    index_type: "业务指标",
    category: "通用业务",
    definition: "统计订单准时交付占比",
    status: 0,
    version: 1,
    similarity: 0.92,
    match_type: "semantic",
    level: "high",
    difference: "对象为订单，不是研发项目；统计口径不同。",
    suggestion: "若确为研发项目交付，请保留独立指标并说明差异。",
  },
  {
    id: 6,
    uuid: "u6",
    name: "项目延期率",
    code: "B019",
    index_type: "业务指标",
    category: "通用业务",
    definition: "统计研发项目超过计划交付时间的项目占比",
    status: 0,
    version: 1,
    similarity: 0.64,
    match_type: "semantic",
    level: "medium",
    difference: "统计方向相反（延期率 vs 按时率）。",
    suggestion: "可参考，不建议直接复用。",
  },
];

function duplicateResult(overrides: Record<string, unknown> = {}) {
  return {
    name: DRAFT_NAME,
    exact: [],
    similar: SIMILAR,
    has_risk: true,
    source: "vector",
    warnings: [],
    model: "glm-5.3",
    facts: [],
    evidence: [
      {
        metric: "指标语义相似度",
        subject: "准时交付率（OTD）",
        value: "0.92",
        verification_status: "verified",
      },
    ],
    elapsed_ms: 1234,
    generated_at: "",
    ...overrides,
  };
}

const DRAFT = {
  draft: {
    name: DRAFT_NAME,
    index_type: "业务指标",
    category: "通用业务",
    attribute: "权重指标",
    definition: DRAFT_DEFINITION + "\n计算公式：按时交付数/应交付数×100%",
    target_ref: "",
    measure_dimension: "季度",
    source_dept_id: 22,
  },
  basis_id: 5,
  basis_name: "准时交付率（OTD）",
  reason: "命中关键词：交付、研发",
  warnings: [],
  model: "glm-5.3",
  facts: [],
  evidence: [],
  generated_at: "",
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

async function openCreateDialog(page: Page, duplicate = duplicateResult()) {
  await page.route("**/api/v1/perf/index/ai/duplicates", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ code: 0, msg: "ok", data: duplicate }),
    })
  );
  await page.route("**/api/v1/perf/index/detail/**", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        code: 0,
        msg: "ok",
        data: {
          id: 5,
          name: "准时交付率（OTD）",
          code: "B018",
          index_type: "业务指标",
          attribute: "权重指标",
          category: "通用业务",
          depts: "通用",
          definition: "统计订单准时交付占比",
          status: 0,
          version: 1,
          dept_ids: [22],
          dept_names: ["AI创新中心"],
          owner_dept_id: 1,
          owner_dept_name: "系统部门",
        },
      }),
    })
  );
  await page.goto("/#/index/management");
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
  await page.locator(".entry-card").filter({ hasText: "指标新增" }).first().click();
  const dialog = page.locator(".el-dialog").filter({ hasText: "新增指标" }).first();
  await expect(dialog).toBeVisible({ timeout: 15_000 });
  await dialog.getByRole("button", { name: /AI 辅助填写/ }).click();
  const panel = dialog.locator(".index-ai-assist");
  await expect(panel).toBeVisible();
  await dialog.locator('input[placeholder="请输入指标名称"]').fill(DRAFT_NAME);
  await dialog.locator('textarea[placeholder="请输入指标定义与计算公式"]').fill(DRAFT_DEFINITION);
  return { dialog, panel };
}

async function runDuplicate(page: Page, panel: ReturnType<Page["locator"]>) {
  await panel.getByRole("button", { name: "AI 查重" }).click();
  await expect(panel.locator(".index-ai-similar")).toBeVisible({ timeout: 30_000 });
}

test.describe("P4.2.2 AI 语义查重", () => {
  test.setTimeout(120_000);
  test.beforeAll(() => mkdirSync(SHOT_DIR, { recursive: true }));

  test("主动查重展示真实相似度、口径差异与继续新增确认", async ({ page }) => {
    test.skip(test.info().project.name !== "operations", "页面验收只需要跑一次");
    await injectAuth(page);
    const { panel } = await openCreateDialog(page);
    await runDuplicate(page, panel);

    await expect(panel).toContainText("向量检索");
    await expect(panel).toContainText("92% 匹配");
    await expect(panel).toContainText("口径差异");
    await expect(panel).toContainText("对象为订单");
    await expect(panel).toContainText("查看原指标");
    await expect(panel).toContainText("发起变更申请");
    await page.screenshot({ path: join(SHOT_DIR, "01-duplicate-result.png") });

    await panel.getByRole("button", { name: "确认继续新增" }).click();
    await expect(panel).toContainText("已确认继续新增");
    await page.screenshot({ path: join(SHOT_DIR, "02-continue-confirmed.png") });
  });

  test("查看原指标与发起变更申请沿用现有能力", async ({ page }) => {
    test.skip(test.info().project.name !== "operations", "页面验收只需要跑一次");
    await injectAuth(page);
    const { dialog, panel } = await openCreateDialog(page);
    await runDuplicate(page, panel);

    await panel.getByRole("button", { name: "查看原指标" }).first().click();
    const drawer = page.locator(".el-drawer").filter({ hasText: "准时交付率（OTD）" });
    await expect(drawer).toBeVisible();
    await page.screenshot({ path: join(SHOT_DIR, "03-original-index.png") });
    await drawer.getByRole("button", { name: "关闭" }).first().click();

    await panel.getByRole("button", { name: "发起变更申请" }).first().click();
    await expect(dialog).toBeHidden({ timeout: 10_000 });
    await expect(page.locator(".el-dialog").filter({ hasText: "修改指标" })).toBeVisible();
    await page.waitForTimeout(600);
    await page.screenshot({ path: join(SHOT_DIR, "04-change-application.png") });
  });

  test("修改名称/定义后旧查重失效，深色主题与降级结果可用", async ({ page }) => {
    test.skip(test.info().project.name !== "operations", "页面验收只需要跑一次");
    await injectAuth(page);
    const { dialog, panel } = await openCreateDialog(
      page,
      duplicateResult({
        source: "keyword",
        has_risk: false,
        warnings: ["向量检索不可用，已降级为关键词与精确查重"],
        similar: [
          {
            id: 8,
            uuid: "u8",
            name: "研发交付数量",
            code: "B020",
            index_type: "业务指标",
            category: "通用业务",
            definition: "统计研发项目交付数量",
            status: 0,
            version: 1,
            similarity: null,
            match_type: "keyword",
            level: "keyword",
            difference: "关键词命中；未能计算语义相似度，请人工核对口径。",
            suggestion: "核对定义、周期与取数源后再决定复用或新增。",
          },
        ],
      })
    );
    await runDuplicate(page, panel);
    await expect(panel).toContainText("关键词降级");
    await expect(panel).toContainText("关键词匹配");
    await expect(panel).toContainText("向量检索不可用");
    await page.evaluate(() => document.documentElement.classList.add("dark"));
    await page.waitForTimeout(200);
    await page.screenshot({ path: join(SHOT_DIR, "05-degraded-dark.png") });
    await page.evaluate(() => document.documentElement.classList.remove("dark"));

    // 修改后旧结果立即失效；后续防抖查重本次固定为失败，确保失效状态可断言。
    await page.route("**/api/v1/perf/index/ai/duplicates", (route) => route.abort());
    await dialog
      .locator('textarea[placeholder="请输入指标定义与计算公式"]')
      .fill("修改后的定义与公式，用于触发查重失效");
    await expect(panel).not.toContainText("已确认继续新增");
    await expect(panel.locator(".index-ai-tabs")).toHaveCount(0);
  });

  test("智能生成回填后自动触发查重", async ({ page }) => {
    test.skip(test.info().project.name !== "operations", "页面验收只需要跑一次");
    await injectAuth(page);
    await page.route("**/api/v1/perf/index/ai/draft", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({ code: 0, msg: "ok", data: DRAFT }),
      })
    );
    const { dialog, panel } = await openCreateDialog(page);
    await dialog.locator('input[placeholder="请输入指标名称"]').fill("");
    await dialog.locator('textarea[placeholder="请输入指标定义与计算公式"]').fill("");
    await panel.locator("textarea").fill("我想衡量研发部门的项目交付效率，按季度统计");

    await panel.getByRole("button", { name: "智能生成" }).click();
    // 生成后先出字段建议；采纳写入表单后自动触发查重。
    await expect(panel.locator(".index-ai-adopt__item").first()).toBeVisible({ timeout: 30_000 });
    const duplicateRequest = page.waitForRequest("**/api/v1/perf/index/ai/duplicates");
    await panel.getByRole("button", { name: "全部采纳" }).click();
    await duplicateRequest;
    await expect(panel.locator(".index-ai-similar")).toBeVisible({ timeout: 30_000 });
    await expect(dialog.locator('input[placeholder="请输入指标名称"]')).toHaveValue(DRAFT_NAME);
    await expect(panel.getByRole("tab", { name: /相似指标/ })).toHaveAttribute(
      "aria-selected",
      "true"
    );
    await page.screenshot({ path: join(SHOT_DIR, "07-auto-duplicate.png") });
  });

  test("存在风险时提交前弹出确认，返回核对不提交", async ({ page }) => {
    test.skip(test.info().project.name !== "operations", "页面验收只需要跑一次");
    await injectAuth(page);
    const { dialog, panel } = await openCreateDialog(page);
    await runDuplicate(page, panel);
    await dialog.getByRole("button", { name: /确认新增|提交审批/ }).click();
    const box = page.locator(".el-message-box");
    await expect(box).toBeVisible();
    await expect(box).toContainText("指标查重提醒");
    await page.waitForTimeout(300);
    await page.screenshot({ path: join(SHOT_DIR, "06-submit-risk-confirm.png") });
    await box.getByRole("button", { name: "返回核对" }).click();
    await expect(dialog).toBeVisible();
  });
});
