import { expect } from "@playwright/test";
import type { Page } from "@playwright/test";

import { matches, test } from "./fixtures";

const SUMMARY_HASH = "/#/review/summary";
const LIST = "/api/v1/perf/summary/list";
const VALIDATE = "/api/v1/perf/performance/validate";
const PERIODS = "/api/v1/perf/performance/periods";

function role() {
  return test.info().project.name;
}

function isViewer(name: string) {
  return ["operations", "coo", "ceo"].includes(name);
}

/** 首次登录会弹新手引导，遮罩会拦截点击；测试里显式跳过，不改业务代码。 */
async function gotoSummary(page: Page) {
  const list = page.waitForResponse((response) => matches(response, LIST, "GET"));
  await page.goto(SUMMARY_HASH);
  const tour = page.locator(".el-tour");
  // 引导在登录后异步挂载，先等它出现再跳过；没出现说明已关闭
  await tour.waitFor({ state: "visible", timeout: 5000 }).catch(() => {});
  if (await tour.count()) {
    const skip = tour.getByRole("button", { name: /跳过|Skip/i });
    if (await skip.count())
      await skip
        .first()
        .click({ timeout: 3000 })
        .catch(() => {});
  }
  return list;
}

test.describe("P8 组织绩效汇总", () => {
  test("汇总表、统计卡片与状态标签按接口数据展示", async ({ page }) => {
    test.skip(!isViewer(role()), "仅汇总查看角色");
    const list = await gotoSummary(page);
    const payload = (await (await list).json()).data as {
      items: Array<Record<string, unknown>>;
      total: number;
    };
    const items = payload.items;

    const table = page.locator(".el-table").first();
    await expect(table).toBeVisible();
    const rows = table.locator(".el-table__body-wrapper tbody tr");
    await expect(rows).toHaveCount(items.length);

    const statusTags = table
      .locator(".el-table__body-wrapper tbody tr")
      .filter({ has: page.locator(".el-tag") });
    await expect(statusTags).toHaveCount(items.length);
    // 状态与「是否已评价」必须一致，且只出现已知状态
    const known = [
      "not_evaluated",
      "pending_evaluation",
      "rule_missing",
      "calculating",
      "coo_reviewed",
      "ceo_reviewed",
      "calibrated",
      "archived",
    ];
    for (const item of items) {
      expect(known).toContain(String(item.status));
      expect(item.evaluated).toBe(
        item.status !== "not_evaluated" &&
          item.status !== "pending_evaluation" &&
          item.status !== "rule_missing"
      );
    }

    // 统计卡片：部门总数取列表接口 total（不是「已评价」统计口径），未/待评价卡片取列表口径
    const cards = page.locator(".fa-card-xs");
    const pending = items.filter(
      (item) => item.status === "not_evaluated" || item.status === "pending_evaluation"
    ).length;
    const evaluated = items.filter((item) => item.evaluated === true).length;
    await expect(cards.filter({ hasText: /部门总数|Departments/ }).first()).toContainText(
      String(payload.total)
    );
    await expect(cards.filter({ hasText: /未\/待评价|Not\/pending/ }).first()).toContainText(
      String(pending)
    );
    await expect(cards.filter({ hasText: /^已评价|Evaluated/ }).first()).toContainText(
      String(evaluated)
    );
  });

  test("筛选联动：组织类型、状态、关键字与 PBC", async ({ page }) => {
    test.skip(role() !== "operations", "仅运营验证筛选");
    const first = await gotoSummary(page);
    const baseline = (await (await first).json()).data.items as Array<Record<string, unknown>>;
    const table = page.locator(".el-table").first();
    const rows = table.locator(".el-table__body-wrapper tbody tr");
    await expect(rows).toHaveCount(baseline.length);

    const orgTypes = [...new Set(baseline.map((item) => item.org_type as string))];
    expect(orgTypes.length).toBeGreaterThan(1);

    const selects = page
      .locator(".el-card")
      .filter({ has: page.locator(".el-select") })
      .first()
      .locator(".el-select");
    const filtered = page.waitForResponse((response) => {
      if (!matches(response, LIST, "GET")) return false;
      return new URL(response.url()).searchParams.get("dept_type") === orgTypes[0];
    });
    await selects.nth(1).click();
    await page
      .locator(".el-select-dropdown:visible .el-select-dropdown__item")
      .filter({ hasText: orgTypes[0] })
      .first()
      .click();
    const filteredItems = (await (await filtered).json()).data.items as Array<
      Record<string, unknown>
    >;
    expect(filteredItems.length).toBeGreaterThan(0);
    expect(filteredItems.every((item) => item.org_type === orgTypes[0])).toBe(true);
    await expect(rows).toHaveCount(filteredItems.length);

    // 关键字：按部门名检索应只返回命中的行
    const keyword = filteredItems[0]?.dept_name;
    if (typeof keyword !== "string" || !keyword) throw new Error("汇总行缺少部门名称");
    const searched = page.waitForResponse((response) => {
      if (!matches(response, LIST, "GET")) return false;
      return new URL(response.url()).searchParams.get("keyword") === keyword;
    });
    const keywordInput = page
      .locator(".el-input")
      .filter({ has: page.locator(".el-input__prefix") })
      .locator("input")
      .first();
    await keywordInput.fill(keyword);
    await keywordInput.press("Enter");
    const searchedItems = (await (await searched).json()).data.items as Array<
      Record<string, unknown>
    >;
    expect(searchedItems.length).toBeGreaterThan(0);
    expect(searchedItems.every((item) => String(item.dept_name).includes(keyword))).toBe(true);

    // PBC 过滤：只返回该档位，且数量不超过全量
    const pbc = page.waitForResponse((response) => {
      if (!matches(response, LIST, "GET")) return false;
      return new URL(response.url()).searchParams.get("pbc_grade") === "A";
    });
    await selects.nth(3).click();
    await page
      .locator(".el-select-dropdown:visible .el-select-dropdown__item")
      .filter({ hasText: /^A$/ })
      .first()
      .click();
    const pbcItems = (await (await pbc).json()).data.items as Array<Record<string, unknown>>;
    expect(pbcItems.length).toBeLessThanOrEqual(baseline.length);
    expect(pbcItems.every((item) => item.pbc_grade === "A")).toBe(true);
    await expect(rows).toHaveCount(pbcItems.length);
  });

  test("校验明细抽屉展示全周期异常", async ({ page }) => {
    test.skip(role() !== "operations", "仅运营验证校验");
    const validate = page.waitForResponse((response) => matches(response, VALIDATE, "GET"));
    await gotoSummary(page);
    const report = (await (await validate).json()).data as Record<string, unknown>;
    await page.getByRole("button", { name: /校验/ }).first().click();
    const drawer = page
      .locator(".el-drawer:visible")
      .filter({ hasText: /校验|异常/ })
      .last();
    await expect(drawer).toBeVisible();
    const drawerRows = drawer.locator(".el-table__body-wrapper tbody tr");
    await expect(drawerRows).toHaveCount((report.items as unknown[]).length);
  });

  test("部门详情抽屉展示评价缺失与校验结论", async ({ page }) => {
    test.skip(role() !== "operations", "仅运营验证详情");
    const list = await gotoSummary(page);
    const listBody = (await (await list).json()).data as {
      items: Array<Record<string, unknown>>;
      total: number;
    };
    const items = listBody.items;
    // 未评价行才应报 NOT_EVALUATED；已评价行的详情不再出现该异常
    const targetIndex = items.findIndex((item) => item.evaluated === false);
    expect(targetIndex).toBeGreaterThanOrEqual(0);
    const detail = page.waitForResponse(
      (response) =>
        response.request().method() === "GET" &&
        /\/api\/v1\/perf\/performance\/\d+$/.test(new URL(response.url()).pathname)
    );
    await page
      .locator(".el-table__body-wrapper tbody tr")
      .nth(targetIndex)
      .getByRole("button", { name: /详情/ })
      .first()
      .click();
    const payload = (await (await detail).json()).data as Record<string, unknown>;
    const drawer = page.locator(".el-drawer:visible").last();
    await expect(drawer).toBeVisible();
    expect(typeof payload.rule_configured).toBe("boolean");
    expect(
      (payload.anomalies as Array<Record<string, unknown>>).map((item) => item.code)
    ).toContain("NOT_EVALUATED");
    expect(payload.versions).toEqual([]);
    const deptName = items[targetIndex]?.dept_name;
    if (typeof deptName !== "string" || !deptName) throw new Error("汇总详情缺少部门名称");
    await expect(drawer.getByText(deptName).first()).toBeVisible();
  });

  test("历史周期与版本入口：没有冻结版本时不伪造", async ({ page }) => {
    test.skip(role() !== "operations", "仅运营验证历史");
    const periods = page.waitForResponse((response) => matches(response, PERIODS, "GET"));
    await gotoSummary(page);
    await page.getByRole("button", { name: /历史/ }).first().click();
    const periodRows = (await (await periods).json()).data as Array<Record<string, unknown>>;
    expect(periodRows.map((item) => item.period_code)).toContain("26H2");
    const drawer = page.locator(".el-drawer:visible").last();
    const history = (
      await (
        await page.request.get("/api/v1/perf/performance/history?period_code=26H2", {
          headers: {
            Authorization: `Bearer ${await page.evaluate(() => localStorage.getItem("access_token"))}`,
          },
        })
      ).json()
    ).data.versions as Array<Record<string, unknown>>;
    await expect(drawer).toBeVisible();
    await expect(drawer.locator(".el-table").first()).toBeVisible();
    // 有冻结版本就列出同样条数；没有版本时必须显示空态，不能伪造
    if (history.length) {
      await expect(
        drawer.locator(".el-table").last().locator(".el-table__body-wrapper tbody tr")
      ).toHaveCount(history.length);
      // 冻结快照可回看：弹窗显示版本与冻结时的指标明细
      const snapshot = page.waitForResponse((response) =>
        /\/api\/v1\/perf\/performance\/history\/\d+$/.test(new URL(response.url()).pathname)
      );
      await drawer
        .locator(".el-table")
        .last()
        .getByRole("button", { name: /快照/ })
        .first()
        .click();
      const snap = ((await (await snapshot).json()).data ?? {}) as Record<string, unknown>;
      const dialog = page.locator(".el-dialog:visible").last();
      await expect(dialog).toBeVisible();
      await expect(dialog.getByText(`V${snap.version}`).first()).toBeVisible();
      const indicators = ((snap.evaluation ?? {}) as { items?: unknown[] }).items ?? [];
      if (indicators.length) {
        await expect(dialog.locator(".el-table__body-wrapper tbody tr")).toHaveCount(
          indicators.length
        );
      }
    } else {
      await expect(drawer.locator(".el-empty, .el-table__empty-block").first()).toBeVisible();
    }
  });

  test("未完成评价与核定的周期不能归档", async ({ page }) => {
    test.skip(role() !== "ceo", "仅 CEO 验证归档");
    await gotoSummary(page);
    const token = await page.evaluate(() => localStorage.getItem("access_token"));
    const before = (
      await (
        await page.request.get("/api/v1/perf/performance/history?period_code=26H2", {
          headers: { Authorization: `Bearer ${token}` },
        })
      ).json()
    ).data.versions as Array<Record<string, unknown>>;
    const archive = page.waitForResponse((response) =>
      matches(response, "/api/v1/perf/performance/archive", "POST")
    );
    await page.getByRole("button", { name: /归档/ }).first().click();
    await page
      .locator(".el-dialog")
      .last()
      .getByRole("button", { name: /确认|归档/ })
      .last()
      .click();
    const response = await archive;
    expect(response.status()).toBe(400);
    await expect(page.locator(".el-message--error")).toBeVisible();
    const after = (
      await (
        await page.request.get("/api/v1/perf/performance/history?period_code=26H2", {
          headers: { Authorization: `Bearer ${token}` },
        })
      ).json()
    ).data.versions as Array<Record<string, unknown>>;
    // 归档被拒绝时不得产生新版本，也不得出现 archived 快照
    expect(after.map((item) => item.version)).toEqual(before.map((item) => item.version));
    expect(after.some((item) => item.kind === "archived")).toBe(false);
  });

  test("字段权限为只读时校准入口不可用", async ({ page }) => {
    test.skip(!isViewer(role()), "仅汇总查看角色");
    await gotoSummary(page);
    const table = page.locator(".el-table").first();
    await expect(table).toBeVisible();
    const calibrate = table
      .locator(".el-table__body-wrapper tbody tr")
      .first()
      .getByRole("button", { name: /校准/ });
    await expect(calibrate).toBeDisabled();
  });

  test("非汇总角色看不到汇总数据", async ({ page }) => {
    test.skip(isViewer(role()), "仅非汇总角色");
    await page.goto(SUMMARY_HASH);
    const token = await page.evaluate(() => localStorage.getItem("access_token"));
    const api = await page.request.get(
      "/api/v1/perf/summary/list?period_code=26H2&page_no=1&page_size=10",
      {
        headers: { Authorization: `Bearer ${token}` },
      }
    );
    expect(api.status()).toBe(403);
    const tables = page.locator(".el-table");
    if ((await tables.count()) > 0) {
      await expect(tables.first().locator(".el-table__body-wrapper tbody tr")).toHaveCount(0);
    }
  });

  test("深浅主题渲染切换且无横向溢出", async ({ page }) => {
    test.skip(role() !== "operations", "仅运营验证主题");
    await gotoSummary(page);
    await expect(page.locator(".el-table").first()).toBeVisible();
    const read = () =>
      page.evaluate(() => {
        const card = document.querySelector(".el-card");
        return {
          body: getComputedStyle(document.body).backgroundColor,
          card: card ? getComputedStyle(card).backgroundColor : "",
          text: getComputedStyle(document.body).color,
        };
      });
    const light = await read();
    await page.evaluate(() => document.documentElement.classList.add("dark"));
    await expect
      .poll(() => read().then((value) => value.card), { timeout: 5000 })
      .not.toBe(light.card);
    const dark = await read();
    expect(dark.body).not.toBe(light.body);
    expect(dark.card).not.toBe(light.card);
    expect(dark.text).not.toBe(light.text);
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth
    );
    expect(overflow).toBeLessThanOrEqual(1);
    await page.evaluate(() => document.documentElement.classList.remove("dark"));
  });
});
