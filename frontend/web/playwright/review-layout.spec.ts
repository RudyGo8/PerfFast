import { expect } from "@playwright/test";
import { test } from "./fixtures";

test("TC-038/039 自评与初审末行可滚动并点击", async ({ page, account }) => {
  const self = account.identityKey.includes(":dept_head:");
  test.skip(!self && !account.identityKey.includes(":president_office_ops:"));
  const items = Array.from({ length: 4 }, (_, i) => ({
    contract_target_id: i + 1,
    index_code: "B00" + (i + 1),
    index_name: "业务指标" + (i + 1),
    index_category: "业务指标",
    attribute: "权重指标",
    annual_target: "90%",
    actual_value: "",
    review_score: null,
    weight: 25,
    attachments: [],
  }));
  const group = {
    audit_id: 1,
    dept_id: 11,
    dept_name: "测试部门",
    period_code: "26H2",
    audit_status: "pending",
    items,
  };
  const data = self
    ? {
        ...group,
        overall_status: "self_evaluating",
        can_save: true,
        can_submit: true,
        groups: [{ category: "业务指标", items }],
        upload_types: [],
      }
    : [group];
  await page.route(/\/perf\/review\/(self-evaluation|initial-review\/list)(\?|$)/, (route) =>
    route.fulfill({ json: { code: 0, msg: "ok", data } })
  );
  await page.setViewportSize({ width: 655, height: 703 });
  await page.goto("/#/review/" + (self ? "self" : "initial"));
  const inputs = page.locator(self ? ".actual-cell input" : ".score-input input");
  await expect(inputs).toHaveCount(4, { timeout: 20000 });
  const skip = page.locator(".el-tour").getByRole("button", { name: /跳过|Skip/ });
  if (await skip.isVisible()) await skip.click();
  for (const [width, height, zoom] of [
    [655, 703, 1],
    [655, 703, 1.25],
    [524, 562, 1],
    [1024, 768, 1],
    [1440, 900, 1],
  ] as const) {
    await page.setViewportSize({ width, height });
    await page.evaluate((level) => {
      document.documentElement.style.zoom = String(level);
    }, zoom);
    if (width < 940 || height <= 768) {
      await expect(page.locator(".fa-summary-bar")).toHaveCSS("position", "static", {
        timeout: 1500,
      });
    }
    for (const i of [2, 3]) {
      const field = inputs.nth(i);
      await field.evaluate((el) =>
        el.scrollIntoView({ block: "center", inline: "center", behavior: "instant" })
      );
      await field.click({ timeout: 3500 });
      await expect(field).toBeFocused();
      const adjacent = page
        .locator(".table-wrap tbody tr")
        .nth(i)
        .locator(self ? ".proof-cell button" : "td:nth-child(10) input")
        .first();
      await adjacent.scrollIntoViewIfNeeded();
      await adjacent.click({ trial: true, timeout: 3500 });
    }
  }
});

test("TC-033/035 仅授权的 PBC 下拉框可选择并提交", async ({ page, account }) => {
  const coo = account.identityKey.includes(":coo:");
  test.skip(!coo && !account.identityKey.includes(":ceo:"));
  const row = {
    id: 1,
    dept_id: 11,
    dept_name: "测试部门",
    evaluated: true,
    archived: false,
    can_edit_coo: coo,
    can_edit_ceo: !coo,
    coo_total_score: 1,
    coo_final_score: 90,
    contract_final_score: 90,
    emt_calibrated_score: 0,
    team_adjust: 0,
    ai_adjust: 0,
  };
  await page.route(/\/perf\/summary\/list(\?|$)/, (route) =>
    route.fulfill({ json: { code: 0, data: { items: [row], has_next: false } } })
  );
  let saved: string | undefined;
  await page.route("**/perf/summary/*/calibrate", (route) => {
    const body = route.request().postDataJSON();
    saved = coo ? body.pbc_proposed : body.pbc_adjust;
    return route.fulfill({ json: { code: 0, data: row } });
  });
  await page.goto("/#/review/summary");
  const selector = page.locator("td.col-pbc .cell-select");
  await expect(selector).toHaveCount(1, { timeout: 15000 });
  await selector.click();
  await page.getByRole("option", { name: "B+", exact: true }).click();
  await expect.poll(() => saved).toBe("B+");
});
