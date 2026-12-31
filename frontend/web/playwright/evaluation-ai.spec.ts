/**
 * P8 评价 AI 页面验收：自评建议采纳/撤销、初审 RulePack 审查。
 *
 * AI 接口用固定响应验证交互；页面外壳、登录态与列表仍走真实开发环境。
 * 不执行写操作：采纳只改本地表单草稿，审查不调用审批按钮。
 */
import { mkdirSync, readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { join } from "node:path";

import { expect, test } from "@playwright/test";
import type { Page } from "@playwright/test";

const ROOT = fileURLToPath(new URL("../../../", import.meta.url));
const SHOT_DIR = join(ROOT, "docs/ai/screenshots/p8");
const AUTH_STATE = fileURLToPath(new URL("./.auth/operations.json", import.meta.url));

const PERIOD = { id: 1, period_code: "26H1", name: "2026年上半年", is_current: true };
const DEPT = { id: 10, name: "AI创新中心", dept_type: "业务部门" };
const ITEM = {
  id: 1,
  period_id: 1,
  dept_id: 10,
  dept_name: DEPT.name,
  contract_target_id: 101,
  index_library_uuid: "u1",
  index_name: "研发交付率",
  index_category: "业务指标",
  annual_target: "95%",
  weight: 100,
  cap_score: 110,
  sort_order: 1,
  actual_value: "96%",
  progress_grade: "completed",
  self_score: 100,
  completion_description: "原说明",
  next_quarter_plan: "原计划",
  review_score: null,
  review_adjust_score: null,
  review_final_score: null,
  review_comment: "",
  evidence: [],
  status: "draft",
};
const SELF_LIST = {
  dept_id: 10,
  dept_name: DEPT.name,
  period_code: PERIOD.period_code,
  overall_status: "draft",
  index_write_types: null,
  can_submit: true,
  evidence_contract_version: "data-collection-evidence/v1",
  groups: [{ category: "业务指标", items: [ITEM] }],
};
const SCOPE = {
  period_id: 1,
  period_code: PERIOD.period_code,
  dept_id: 10,
  dept_name: DEPT.name,
  contract_id: 100,
  contract_version_no: 1,
  self_eval_status: "draft",
  score_review_status: "",
  review_stage: "",
  editable: true,
  can_submit: true,
};
const CONTEXT = {
  scope: SCOPE,
  identity: {},
  basic_info: {},
  items: [
    {
      ...ITEM,
      index_type: "业务指标",
      evidence_count: 1,
      confirmed_evidence_count: 1,
      data_version: "2026-12-08T10:00:00",
      target_measure: { raw: "95%", value: "95", unit: "%", parseable: true, reason: "" },
      actual_measure: { raw: "96%", value: "96", unit: "%", parseable: true, reason: "" },
      index_attribute: "",
    },
  ],
  summary: {
    item_count: 1,
    weight_total: "100",
    evidence_items: 1,
    missing_actual: 0,
    missing_description: 0,
    confirmed_evidence: 1,
  },
  warnings: [],
  generated_at: "",
  elapsed_ms: 12,
};
const EVIDENCE = {
  scope: SCOPE,
  rule_version: "contract-evaluation-review/v1",
  contract_version: "data-collection-evidence/v1",
  rows: [
    {
      contract_target_id: 101,
      index_library_uuid: "u1",
      index_name: "研发交付率",
      index_attribute: "",
      annual_target: "95%",
      actual_value: "96%",
      unit: "%",
      weight: "100",
      period_code: PERIOD.period_code,
      dept_name: DEPT.name,
      match_status: "confirmed",
      match_basis: ["指标 UUID 精确匹配：u1"],
      evidence: [
        {
          demand_id: 7,
          demand_content: "研发交付率数据合集",
          status: "completed",
          is_overdue: false,
          data_source: "项目管理系统",
          provider_dept_name: DEPT.name,
          owner_name: "数据负责人",
          submitted_at: "2026-12-08T10:00:00",
          update_note: "已按口径提供",
          period_code: PERIOD.period_code,
          relation: "both",
          attachments: [],
          data_links: [],
          supporting_indexes: [],
          match_method: "stable_id",
          match_basis: ["指标 UUID 精确匹配：u1"],
          locator: "biz_data_demand#7",
          data_version: "2026-12-08T10:00:00",
        },
      ],
      missing_fields: [],
      quality: [],
    },
  ],
  summary: { total: 1, confirmed: 1, pending: 0, conflict: 0, none: 0, with_evidence: 1 },
  quality: [],
  facts: [],
  warnings: [],
  generated_at: "",
  elapsed_ms: 8,
};
const DRAFT = {
  scope: SCOPE,
  status: "completed",
  task_id: null,
  items: [
    {
      contract_target_id: 101,
      index_name: "研发交付率",
      annual_target: "95%",
      actual_value: "96%",
      unit: "%",
      weight: "100",
      current_description: "原说明",
      proposed_description:
        "实际完成值：96%；目标值：95%。达成率约 101.05%。已匹配 1 条已确认数据证据。",
      proposed_plan: "目标已达成，请补充后续巩固措施或下一周期计划。",
      achievement_rate: "101.05",
      difference: "1",
      evidence_refs: [7],
      evidence_status: "confirmed",
      missing: [],
      checks: [],
      source: "deterministic",
      narrative: "",
    },
  ],
  summary: { total: 1, generated: 1, missing_actual: 0, missing_evidence: 0 },
  warnings: [],
  model: "",
  error: "",
  generated_at: "",
  elapsed_ms: 9,
};
const REVIEW = {
  period_code: PERIOD.period_code,
  dept_id: 10,
  contract_id: 100,
  content_hash: "h",
  rule_version: "contract-evaluation-review/v1",
  status: "warn",
  summary: { total: 16, pass: 12, warn: 2, fail: 0, unassessed: 2, blocking: 0, status: "warn" },
  rules: [
    {
      code: "eval-completion",
      name: "完成情况说明",
      version: "contract-evaluation-review/v1",
      scenario: "经营合约评价审核",
      object: "研发交付率",
      status: "pass",
      blocking: false,
      facts: ["全部指标已填写完成情况说明"],
      location: "",
      suggestion: "",
    },
    {
      code: "eval-special-attribute",
      name: "红黑榜/底限型指标",
      version: "contract-evaluation-review/v1",
      scenario: "经营合约评价审核",
      object: "研发交付率",
      status: "unassessed",
      blocking: false,
      facts: ["系统仅有属性标签与人工加减分字段，没有经业务确认的扣分/排名/否决算法"],
      location: "",
      suggestion: "业务确认计算条件后再启用",
    },
  ],
  semantic: [],
  blocking: [],
  cached: false,
  stale: false,
  facts: [],
  warnings: [],
  model: "",
  generated_at: "",
  elapsed_ms: 11,
};
const INITIAL_GROUP = {
  dept_id: 10,
  dept_name: DEPT.name,
  period_code: PERIOD.period_code,
  submit_time: "2026-12-08T10:00:00",
  items: [
    {
      self_eval_id: 1,
      contract_target_id: 101,
      index_name: "研发交付率",
      index_category: "业务指标",
      weight: 100,
      cap_score: 110,
      progress_grade: "completed",
      self_score: 100,
      completion_description: "实际完成 96%",
      next_quarter_plan: "保持",
      review_score: 90,
      review_weighted_score: 90,
      review_note: "完成质量高",
    },
  ],
  weighted_score: 90,
  no_team_score: 90,
  total_weight: 100,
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

test.describe("P8 经营合约评价 AI", () => {
  test.setTimeout(120_000);
  test.beforeAll(() => mkdirSync(SHOT_DIR, { recursive: true }));

  test("自评建议可逐项采纳与撤销，并适配深色主题", async ({ page }) => {
    test.skip(test.info().project.name !== "operations", "页面验收只需要跑一次");
    await injectAuth(page);
    await page.route("**/api/v1/perf/review/options", (route) =>
      route.fulfill(ok({ periods: [PERIOD], depts: [DEPT] }))
    );
    await page.route("**/api/v1/perf/review/self-evaluation*", (route) =>
      route.fulfill(ok(SELF_LIST))
    );
    await page.route("**/api/v1/perf/field-perm/effective*", (route) =>
      route.fulfill(
        ok({
          indexName: "edit",
          actualValue: "edit",
          progressGrade: "edit",
          selfEvalDesc: "edit",
          attachments: "edit",
          initialScore: "edit",
          finalScore: "edit",
          reviewComment: "edit",
        })
      )
    );
    await page.route("**/api/v1/perf/evaluation/ai/context", (route) => route.fulfill(ok(CONTEXT)));
    await page.route("**/api/v1/perf/evaluation/ai/evidence", (route) =>
      route.fulfill(ok(EVIDENCE))
    );
    await page.route("**/api/v1/perf/evaluation/ai/self-draft/batch", (route) =>
      route.fulfill(ok(DRAFT))
    );

    await page.goto("/#/review/self");
    await dismissOverlays(page);
    const row = page.locator(".el-table__row").filter({ hasText: "研发交付率" }).first();
    await expect(row).toBeVisible({ timeout: 15_000 });

    await page.getByRole("button", { name: "AI 自评助手" }).click();
    const drawer = page
      .getByTestId("agent-specialist")
      .filter({ hasText: "经营合约评价 AI 助手" })
      .first();
    await expect(drawer).toBeVisible({ timeout: 15_000 });
    await expect(drawer).toContainText("研发交付率");

    await drawer.getByRole("button", { name: "批量生成自评建议" }).click();
    await expect(drawer).toContainText("实际完成值：96%");
    await drawer.getByRole("button", { name: "采纳说明" }).click();
    await expect(row.locator("textarea").nth(1)).toHaveValue(/实际完成值：96%/);
    await page.screenshot({ path: join(SHOT_DIR, "01-self-eval-adopted.png") });

    await drawer.getByRole("button", { name: "撤销采纳" }).click();
    await expect(row.locator("textarea").nth(1)).toHaveValue("原说明");

    await page.evaluate(() => document.documentElement.classList.add("dark"));
    await page.waitForTimeout(200);
    await page.screenshot({ path: join(SHOT_DIR, "02-self-eval-dark.png") });
    await page.evaluate(() => document.documentElement.classList.remove("dark"));
  });

  test("初审页可查看 RulePack 审查且不触发审批", async ({ page }) => {
    test.skip(test.info().project.name !== "operations", "页面验收只需要跑一次");
    await injectAuth(page);
    await page.route("**/api/v1/perf/review/options", (route) =>
      route.fulfill(ok({ periods: [PERIOD], depts: [DEPT] }))
    );
    await page.route("**/api/v1/perf/review/initial-review/list*", (route) =>
      route.fulfill(ok([INITIAL_GROUP]))
    );
    await page.route("**/api/v1/perf/field-perm/effective*", (route) =>
      route.fulfill(
        ok({
          indexName: "edit",
          initialScore: "edit",
          reviewComment: "edit",
          finalScore: "edit",
        })
      )
    );
    await page.route("**/api/v1/perf/evaluation/ai/review", (route) => route.fulfill(ok(REVIEW)));

    await page.goto("/#/review/initial");
    await dismissOverlays(page);
    await expect(page.getByText(DEPT.name).first()).toBeVisible({ timeout: 15_000 });
    await page.getByRole("button", { name: "评价规则审查" }).click();
    const dialog = page.locator(".el-dialog").filter({ hasText: "评价规则审查" }).first();
    await expect(dialog).toBeVisible({ timeout: 15_000 });
    await expect(dialog).toContainText("contract-evaluation-review/v1");
    await expect(dialog).toContainText("红黑榜/底限型指标");
    await expect(dialog).toContainText("业务确认计算条件后再启用");
    await expect(dialog.getByRole("button", { name: /通过|同意/ })).toHaveCount(0);

    await page.evaluate(() => document.documentElement.classList.add("dark"));
    await page.waitForTimeout(200);
    await page.screenshot({ path: join(SHOT_DIR, "03-initial-review-dark.png") });
    await page.evaluate(() => document.documentElement.classList.remove("dark"));
  });
});
