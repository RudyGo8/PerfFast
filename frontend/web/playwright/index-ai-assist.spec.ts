/**
 * P4.2.1 新增指标弹窗「AI 辅助填写」验收。
 *
 * 只跑 operations 项目；草稿接口用 mock 固定，验证折叠、回填、责任部门保护和覆盖确认。
 */
import { mkdirSync, readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { join } from "node:path";

import { expect, test } from "@playwright/test";
import type { Page } from "@playwright/test";

const ROOT = fileURLToPath(new URL("../../../", import.meta.url));
const SHOT_DIR = join(ROOT, "docs/ai/screenshots/p4-2-1");
const AUTH_STATE = fileURLToPath(new URL("./.auth/operations.json", import.meta.url));

const DRAFT = {
  draft: {
    name: "研发项目按时交付率",
    index_type: "业务指标",
    category: "研发管理",
    attribute: "权重指标",
    definition:
      "衡量研发部门项目交付效率，按季度统计按时交付的项目占比\n计算公式：按时交付项目数/应交付项目总数×100%",
    target_ref: "",
    measure_dimension: "季度",
    source_dept_id: 9,
  },
  basis_id: 5,
  basis_name: "AI建设与成果",
  reason: "命中关键词：交付、研发；适用于系统部门",
  warnings: [],
  model: "glm-5.3",
  facts: [],
  evidence: [
    {
      metric: "指标推荐匹配度",
      subject: "AI建设与成果",
      value: "8.5",
      verification_status: "verified",
    },
  ],
  generated_at: "2026-12-06T12:00:00+00:00",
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

async function openCreateDialog(page: Page) {
  await page.route("**/api/v1/perf/index/ai/draft", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ code: 0, msg: "ok", data: DRAFT }),
    })
  );
  // 生成后会自动查重；这里固定为空结果，避免浏览器验收依赖真实模型/向量库。
  await page.route("**/api/v1/perf/index/ai/duplicates", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        code: 0,
        data: {
          name: DRAFT.draft.name,
          exact: [],
          similar: [],
          has_risk: false,
          source: "vector",
          warnings: [],
          model: "glm-5.3",
          facts: [],
          evidence: [],
          elapsed_ms: 20,
          generated_at: "",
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
  return dialog;
}

test.describe("P4.2.1 AI 辅助填写", () => {
  test.setTimeout(120_000);
  test.beforeAll(() => mkdirSync(SHOT_DIR, { recursive: true }));

  test("默认收起，生成只出字段建议，采纳后才写入表单", async ({ page }) => {
    test.skip(test.info().project.name !== "operations", "页面验收只需要跑一次");
    await injectAuth(page);
    const dialog = await openCreateDialog(page);
    const panel = dialog.locator(".index-ai-assist");
    await expect(panel).toBeVisible();
    await expect(panel.locator(".index-ai-assist__body")).toBeHidden();
    await page.screenshot({ path: join(SHOT_DIR, "00-dialog-collapsed.png") });

    await panel.getByRole("button", { name: /AI 辅助填写/ }).click();
    const input = panel.locator("textarea");
    await expect(input).toBeVisible();
    await page.screenshot({ path: join(SHOT_DIR, "01-ai-assist-expanded.png") });
    await input.fill("我想衡量研发部门的项目交付效率，要求按季度统计按时交付的项目占比");
    await panel.getByRole("button", { name: "智能生成" }).click();
    await expect(panel.locator(".index-ai-assist__result")).toBeVisible();

    const nameInput = dialog.locator('input[placeholder="请输入指标名称"]');
    // 生成不直接改写表单，先给字段建议。
    await expect(nameInput).toHaveValue("");
    const nameRow = panel.locator(".index-ai-adopt__item").filter({ hasText: "指标名称" });
    await expect(nameRow).toContainText("研发项目按时交付率");

    await panel.getByRole("button", { name: "全部采纳" }).click();
    await expect(nameInput).toHaveValue("研发项目按时交付率");
    await expect(dialog.locator('textarea[placeholder="请输入指标定义与计算公式"]')).toHaveValue(
      /按时交付/
    );
    const responsible = dialog.locator(".el-form-item").filter({ hasText: "申请责任部门" });
    await expect(responsible).toContainText("根据当前身份自动解析");
    await assertResponsibleNotFromAi(responsible);
    await page.screenshot({ path: join(SHOT_DIR, "02-ai-assist-generated.png") });
  });

  test("生成不覆盖已填内容，全部采纳保留已编辑字段，单字段可采纳与撤销", async ({ page }) => {
    test.skip(test.info().project.name !== "operations", "页面验收只需要跑一次");
    await injectAuth(page);
    const dialog = await openCreateDialog(page);
    const panel = dialog.locator(".index-ai-assist");
    await panel.getByRole("button", { name: /AI 辅助填写/ }).click();
    const nameInput = dialog.locator('input[placeholder="请输入指标名称"]');
    await nameInput.fill("我手工填写的指标名称");
    await panel.locator("textarea").fill("衡量研发部门项目按时交付的比例");
    await panel.getByRole("button", { name: "智能生成" }).click();

    // 生成失败也不影响表单；成功时同样只给建议。
    await expect(panel.locator(".index-ai-assist__result")).toBeVisible();
    await expect(nameInput).toHaveValue("我手工填写的指标名称");
    const nameRow = panel.locator(".index-ai-adopt__item").filter({ hasText: "指标名称" });
    await expect(nameRow).toContainText("已手动编辑，保留");
    await page.screenshot({ path: join(SHOT_DIR, "03-field-suggestions.png") });

    await panel.getByRole("button", { name: "全部采纳" }).click();
    await expect(nameInput).toHaveValue("我手工填写的指标名称");

    await nameRow.getByRole("button", { name: "采纳" }).click();
    await expect(nameInput).toHaveValue("研发项目按时交付率");
    await nameRow.getByRole("button", { name: "撤销" }).click();
    await expect(nameInput).toHaveValue("我手工填写的指标名称");
    await page.screenshot({ path: join(SHOT_DIR, "04-adopt-undo.png") });
  });

  async function assertResponsibleNotFromAi(responsible: ReturnType<Page["locator"]>) {
    await expect(responsible).not.toContainText("财务中心");
  }
});
