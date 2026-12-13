/**
 * P7 经营合约 AI 页面验收：编制顾问、提交前规则审查与审核简报。
 *
 * P7 接口用固定响应验证交互；页面外壳、权限与列表/详情仍走真实开发库数据。
 * 不执行任何写操作：采纳只写本地草稿，审批动作不提交。
 */
import { mkdirSync, readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { join } from "node:path";

import { expect, test } from "@playwright/test";
import type { Page } from "@playwright/test";

const ROOT = fileURLToPath(new URL("../../../", import.meta.url));
const SHOT_DIR = join(ROOT, "docs/ai/screenshots/p7");
const AUTH_STATE = fileURLToPath(new URL("./.auth/operations.json", import.meta.url));

const DEPT = {
  dept_id: 10,
  dept_name: "AI创新中心",
  dept_type: "业务部门",
  party_a_id: 1,
  party_a_name: "分管EMT",
  party_b_id: 2,
  party_b_name: "部门负责人",
};
const PERIOD = { id: 1, period_code: "26H1", name: "2026年上半年", is_current: true };
const TARGET = {
  id: 1,
  uuid: "u1",
  contract_id: 100,
  seq: 1,
  source: "manual",
  strategy_name: "",
  index_name: "既有指标",
  index_type: "业务指标",
  measure_dimension: "完成数量/计划数量",
  annual_target: "100%",
  weight: "100",
  cap_score: "100",
  strategy_level2_id: null,
  index_library_id: null,
  index_library_uuid: null,
  index_snapshot: {},
};
const DETAIL = {
  id: 100,
  period_id: 1,
  period_code: "26H1",
  period_name: PERIOD.name,
  dept_id: 10,
  dept_name: DEPT.dept_name,
  dept_type: DEPT.dept_type,
  owner_name: DEPT.party_b_name,
  approval_status: "pending_review",
  sign_status: "unsigned",
  submit_count: 0,
  version_no: 0,
  emt_id: 1,
  emt_name: DEPT.party_a_name,
  party_a_id: 1,
  party_a_name: DEPT.party_a_name,
  party_b_id: 2,
  party_b_name: DEPT.party_b_name,
  target_count: 1,
  weight_total: "100",
  cap_score_total: "100",
  team_weight_total: "0",
  can_approve: true,
  targets: [TARGET],
  approval_records: [],
  sign_records: [],
};
const SHEET = {
  contract: { ...DETAIL, approval_status: "draft", can_approve: false },
  targets: [{ ...TARGET, weight: "75" }],
  field_permissions: {
    indexName: "edit",
    indexType: "edit",
    measureDim: "edit",
    yearTarget: "edit",
    weight: "edit",
    scoreCeiling: "read",
  },
  index_write_types: null,
  can_edit: true,
  can_submit: true,
  dept: DEPT,
  period: PERIOD,
};
const RECOMMEND = {
  scope: {
    contract_id: 100,
    dept_id: 10,
    dept_name: DEPT.dept_name,
    period_id: 1,
    period_code: "26H1",
    approval_status: "draft",
    editable: true,
    can_submit: true,
  },
  keyword: "",
  items: [
    {
      index_id: 24,
      code: "B002",
      name: "研发交付率",
      attribute: "权重指标",
      index_type: "业务指标",
      category: "通用业务",
      definition: "按计划完成交付的项目占比",
      measure_dimension: "按计划完成交付的项目占比",
      score: 86.5,
      reason: "命中部门战略承接与历史合约",
      matched_on: ["战略", "历史"],
      historical_usage: 2,
      historical_weights: ["20"],
      historical_targets: ["≥95%"],
      strategy_refs: ["提升研发交付"],
      present_in_draft: false,
      source: "战略承接",
    },
  ],
  missing_dimensions: [{ category: "客户", count: 1 }],
  duplicate_names: [],
  stats: {
    target_count: 1,
    weight_total: "75",
    strategy_count: 0,
    history_contracts: 1,
    recommendation_count: 1,
  },
  facts: [],
  warnings: [],
  model: "",
  generated_at: "",
  elapsed_ms: 18,
};
const REVIEW = {
  contract_id: 100,
  version_no: 0,
  content_hash: "h",
  rule_version: "contract-review/v1",
  status: "warn",
  summary: { status: "warn", pass: 9, warn: 1, fail: 0, blocking: 0, total: 10 },
  rules: [
    {
      code: "weight-total",
      name: "权重合计",
      version: "contract-review/v1",
      scenario: "经营合约提交",
      object: "合约",
      status: "pass",
      blocking: false,
      facts: ["当前合计：100%"],
      location: "",
      suggestion: "",
    },
    {
      code: "duplicate-name",
      name: "重复指标",
      version: "contract-review/v1",
      scenario: "经营合约提交",
      object: "既有指标",
      status: "warn",
      blocking: false,
      facts: ["同名 2 行"],
      location: "第 1 条",
      suggestion: "同一指标只保留一行",
    },
  ],
  semantic: [],
  cached: false,
  stale: false,
  facts: [],
  warnings: [],
  model: "",
  generated_at: "",
  elapsed_ms: 8,
};
const BRIEF = {
  contract_id: 100,
  status: "completed",
  task_id: null,
  version_no: 0,
  content_hash: "h",
  rule_version: "contract-review/v1",
  basic_info: {
    dept_name: DEPT.dept_name,
    period_code: "26H1",
    approval_status: "pending_review",
    version_no: 0,
  },
  structure: {
    count: 1,
    by_type: [{ key: "业务指标", count: 1 }],
    by_source: [{ key: "manual", count: 1 }],
  },
  weights: { total: "100", team_total: "0", detail_total: "100", top: [] },
  strategy: { available: 1, linked: 1, coverage: 1, missing: [], names: [] },
  version_diff: { available: false, reason: "尚未签约冻结版本" },
  history_compare: {
    available: true,
    period_code: "25H2",
    added: [],
    removed: ["旧指标"],
    changed: [],
  },
  review: {
    status: "warn",
    summary: { status: "warn", pass: 9, warn: 1, fail: 0, blocking: 0 },
    rule_version: "contract-review/v1",
    blocking: [],
    warnings: ["duplicate-name"],
  },
  risks: [
    {
      code: "duplicate-name",
      label: "重复指标",
      status: "warn",
      detail: "同名 2 行",
      basis: "contract-review/v1",
      suggestion: "",
      location: "",
    },
  ],
  key_checks: ["有 1 项提示需人工判断：重复指标"],
  semantic_summary: "",
  facts: [],
  cached: false,
  stale: false,
  model: "",
  warnings: [],
  error: "",
  generated_at: "",
  elapsed_ms: 12,
};
const FILL = {
  draft: {
    index_type: "财务指标",
    index_name: "AI工具投入产出比",
    measure_dimension: "统计周期内AI工具带来的收益与投入成本之比\n计算公式：收益/投入×100%",
    attribute: "权重指标",
    annual_target: "≥120%",
    data_source_dept: "AI创新中心",
    category: "效率",
  },
  basis_name: "AI建设与成果",
  reason: "结合部门职责与战略目标生成",
  warnings: [],
  model: "glm-test",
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

async function dismissOverlays(page: Page) {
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
}

function ok(data: unknown) {
  return {
    status: 200,
    contentType: "application/json",
    body: JSON.stringify({ code: 0, msg: "ok", data }),
  };
}

/** 目标制定页共用外壳：选项、整表与战略承接都用固定响应，避免依赖真实库。 */
async function mockTargetPage(page: Page) {
  await page.route("**/api/v1/perf/contract/options", (route) =>
    route.fulfill(ok({ periods: [PERIOD], depts: [DEPT] }))
  );
  await page.route("**/api/v1/perf/contract/target/sheet*", (route) => route.fulfill(ok(SHEET)));
  await page.route("**/api/v1/perf/contract/target/strategy-options*", (route) =>
    route.fulfill(ok([]))
  );
}

test.describe("P7 经营合约 AI", () => {
  test.setTimeout(120_000);
  test.beforeAll(() => mkdirSync(SHOT_DIR, { recursive: true }));

  test("编制页 AI 推荐可加入本地草稿并适配深色主题", async ({ page }) => {
    test.skip(test.info().project.name !== "operations", "页面验收只需要跑一次");
    await injectAuth(page);
    await mockTargetPage(page);
    await page.route("**/api/v1/perf/contract/ai/recommend", (route) =>
      route.fulfill(ok(RECOMMEND))
    );

    await page.goto("/#/contract/target");
    await dismissOverlays(page);

    await page.getByRole("button", { name: "AI 智约" }).click();
    const drawer = page
      .locator(".el-drawer")
      .filter({ hasText: "智约 · 经营合约编制顾问" })
      .first();
    await expect(drawer).toBeVisible({ timeout: 15_000 });
    await expect(drawer).toContainText("研发交付率");
    await expect(drawer).toContainText("推荐理由");
    await expect(drawer.getByRole("tab")).toHaveText(["智能推荐", "配置检查"]);
    const joinDraft = drawer.getByRole("button", { name: /加入草稿/ });
    await expect(joinDraft).toBeDisabled();
    await drawer.locator(".el-checkbox").first().click();
    await expect(joinDraft).toBeEnabled();
    await page.screenshot({ path: join(SHOT_DIR, "01-contract-ai-recommend.png") });

    await joinDraft.click();
    await expect(page.locator(".el-table__row").filter({ hasText: "研发交付率" })).toBeVisible();

    await page.evaluate(() => document.documentElement.classList.add("dark"));
    await page.waitForTimeout(200);
    await page.screenshot({ path: join(SHOT_DIR, "02-contract-ai-adopted-dark.png") });
    await page.evaluate(() => document.documentElement.classList.remove("dark"));
  });

  test("自主新增非库指标可用智约预览确认填充，且不覆盖人工目标", async ({ page }) => {
    test.skip(test.info().project.name !== "operations", "页面验收只需要跑一次");
    await injectAuth(page);
    await mockTargetPage(page);
    await page.route("**/api/v1/perf/contract/ai/draft", (route) => route.fulfill(ok(FILL)));

    await page.goto("/#/contract/target");
    await dismissOverlays(page);
    await page.getByRole("button", { name: /自主新增非库指标/ }).click();

    const dialog = page.getByRole("dialog", { name: /自主新增非库指标/ });
    await expect(dialog).toBeVisible({ timeout: 15_000 });
    const assist = dialog.locator(".ai-draft-assist");
    await expect(assist).toBeVisible();
    await expect(assist).toContainText("AI 智约 · 智能填充");

    const targetInput = dialog
      .locator(".el-form-item")
      .filter({ hasText: "目标值" })
      .locator("input");
    await targetInput.fill("我填的目标");
    await assist.getByRole("textbox").fill("衡量AI工具投入产出");
    await assist.getByRole("button", { name: "生成预览" }).click();

    const nameInput = dialog
      .locator(".el-form-item")
      .filter({ hasText: "指标名称" })
      .locator("input");
    const confirm = assist.getByRole("button", { name: "确认填充" });
    await expect(confirm).toBeVisible();
    await expect(nameInput).toHaveValue("");
    await assist.getByRole("button", { name: "取消" }).click();
    await expect(confirm).toBeHidden();
    await assist.getByRole("button", { name: "生成预览" }).click();
    await assist.getByRole("button", { name: "重新生成" }).click();
    await expect(confirm).toBeVisible();
    await expect(nameInput).toHaveValue("");
    // 人工填写的目标值不被覆盖，并显示保留提示。
    await expect(targetInput).toHaveValue("我填的目标");
    await expect(assist.locator(".draft-preview")).toContainText("已手动编辑，保留");
    await page.screenshot({ path: join(SHOT_DIR, "05-contract-ai-smart-fill.png") });

    await page.evaluate(() => document.documentElement.classList.add("dark"));
    await page.waitForTimeout(200);
    await page.screenshot({ path: join(SHOT_DIR, "06-contract-ai-smart-fill-dark.png") });
    await page.evaluate(() => document.documentElement.classList.remove("dark"));

    await confirm.click();
    await expect(nameInput).toHaveValue("AI工具投入产出比");
    const dimension = dialog
      .locator(".el-form-item")
      .filter({ hasText: "定义与公式" })
      .locator("textarea");
    await expect(dimension).toHaveValue(/收益\/投入/);
    await expect(targetInput).toHaveValue("我填的目标");
    await dialog.getByRole("button", { name: "确定" }).click();
    const row = page.locator(".el-table__row").filter({ hasText: "AI工具投入产出比" });
    await expect(row).toBeVisible();
    await expect(row).toContainText("财务指标");
    await expect(row).toContainText("我填的目标");
  });

  test("附件与库推荐去重，缺少类型时先补充再勾选", async ({ page }) => {
    test.skip(test.info().project.name !== "operations", "仅运营账号");
    await injectAuth(page);
    await mockTargetPage(page);
    await page.route("**/api/v1/perf/contract/ai/recommend", (route) =>
      route.fulfill(ok(RECOMMEND))
    );
    await page.route("**/api/v1/perf/contract/ai/documents", (route) =>
      route.fulfill(
        ok({
          status: "completed",
          file_name: "计划.xlsx",
          warnings: [],
          items: [
            { index_name: "研发交付率" },
            { index_name: "客户响应率", weight: "20", attribute: "权重指标" },
          ],
        })
      )
    );
    await page.goto("/#/contract/target");
    await dismissOverlays(page);
    await page.getByRole("button", { name: "AI 智约" }).click();
    const drawer = page.locator(".el-drawer:visible").last();
    await expect(drawer).toContainText("研发交付率");
    await drawer.locator("input[type=file]").setInputFiles({
      name: "计划.xlsx",
      mimeType: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
      buffer: Buffer.from("test"),
    });
    await expect(drawer.locator(".candidate")).toHaveCount(2);
    const file = drawer.locator(".candidate").filter({ hasText: "客户响应率" });
    await expect(file.locator("input[type=checkbox]")).toBeDisabled();
    await expect(file.getByRole("combobox")).toBeEnabled();
    await file.locator(".el-select").click();
    await page.getByRole("option", { name: "业务指标" }).click();
    await file.locator(".el-checkbox").click();
    await drawer.getByRole("button", { name: /加入草稿/ }).click();
    await expect(page.locator(".el-table__row").filter({ hasText: "客户响应率" })).toBeVisible();
  });

  for (const submitted of [false, true]) {
    test(submitted ? "审批只读仅分析并定位问题" : "满权重优先优化并定位问题", async ({ page }) => {
      test.skip(test.info().project.name !== "operations", "仅运营账号");
      await injectAuth(page);
      await mockTargetPage(page);
      const approval_status = submitted ? "pending" : "draft";
      await page.route("**/api/v1/perf/contract/target/sheet*", (route) =>
        route.fulfill(
          ok({
            ...SHEET,
            contract: { ...SHEET.contract, approval_status },
            can_edit: !submitted,
            targets: [{ ...TARGET, weight: submitted ? "80" : "100" }],
          })
        )
      );
      const calls: string[] = [];
      await page.route("**/api/v1/perf/contract/ai/*", (route) => {
        calls.push(route.request().url().split("/").pop()!);
        return route.fulfill(
          ok({
            scope: { ...RECOMMEND.scope, approval_status, editable: !submitted },
            checks: [
              {
                code: "dimension",
                label: "定义与公式",
                status: "warn",
                detail: "口径不明确",
                suggestion: "明确统计周期",
                location: "第 1 条",
              },
            ],
            stats: { summary: { warn: 1 } },
            warnings: [],
            history_comparison: [],
          })
        );
      });
      await page.goto("/#/contract/target");
      await dismissOverlays(page);
      await page.getByRole("button", { name: "AI 智约" }).click();
      const drawer = page.locator(".el-drawer:visible").last();
      await expect(drawer).toContainText(submitted ? "当前合约仅供分析" : "权重已分配完毕");
      await expect(drawer).toContainText("明确统计周期");
      await expect(drawer.getByRole("button", { name: /加入草稿/ })).toHaveCount(0);
      await drawer.getByRole("tab", { name: "配置检查" }).click();
      await drawer.getByRole("button", { name: /定位 · 既有指标/ }).click({ timeout: 5000 });
      await expect(page.locator(".contract-target-located").first()).toContainText("既有指标");
      expect(calls).toEqual(["analyze"]);
    });
  }

  test("审批页审核简报可回填意见草稿并查看规则审查", async ({ page }) => {
    test.skip(test.info().project.name !== "operations", "页面验收只需要跑一次");
    await injectAuth(page);
    await page.route("**/api/v1/perf/contract/options", (route) =>
      route.fulfill(ok({ periods: [PERIOD], depts: [DEPT] }))
    );
    await page.route("**/api/v1/perf/contract/pending-approval*", (route) =>
      route.fulfill(ok({ items: [DETAIL], total: 1, page_no: 1, page_size: 10 }))
    );
    await page.route("**/api/v1/perf/contract/detail/**", (route) => route.fulfill(ok(DETAIL)));
    await page.route("**/api/v1/perf/contract/ai/brief", (route) => route.fulfill(ok(BRIEF)));
    await page.route("**/api/v1/perf/contract/ai/review", (route) => route.fulfill(ok(REVIEW)));

    await page.goto("/#/contract/approval");
    await dismissOverlays(page);

    await page.getByText(DEPT.dept_name).first().click();
    const panel = page.locator(".el-card").filter({ hasText: "审核简报" }).first();
    await expect(panel).toBeVisible({ timeout: 15_000 });
    await panel.getByRole("button", { name: "生成简报" }).click();
    await expect(panel).toContainText("重点核查");
    await expect(panel).toContainText("旧指标");
    await expect(panel).toContainText("有 1 项提示需人工判断");
    await page.screenshot({ path: join(SHOT_DIR, "03-contract-brief.png") });

    await panel.getByRole("button", { name: "采用为审核意见草稿" }).click();
    const comment = page.locator('textarea[placeholder*="审批意见"]').first();
    await expect(comment).toHaveValue(/审核简报/);

    await page.getByRole("button", { name: "规则审查" }).click();
    const dialog = page.locator(".el-dialog").filter({ hasText: "提交前规则审查" }).first();
    await expect(dialog).toBeVisible({ timeout: 15_000 });
    await expect(dialog).toContainText("contract-review/v1");
    await expect(dialog).toContainText("重复指标");
    await expect(dialog.getByRole("button", { name: "仍然提交" })).toHaveCount(0);
    await page.evaluate(() => document.documentElement.classList.add("dark"));
    await page.waitForTimeout(200);
    await page.screenshot({ path: join(SHOT_DIR, "04-contract-review-dark.png") });
    await page.evaluate(() => document.documentElement.classList.remove("dark"));
  });
});
