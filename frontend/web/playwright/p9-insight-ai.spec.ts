import { expect } from "@playwright/test";
import type { Page } from "@playwright/test";

import { matches, test } from "./fixtures";

const SUMMARY_HASH = "/#/review/summary";
const QUALITY_HASH = "/#/data-center/quality";
const OVERVIEW = "/api/v1/perf/analytics/ai/overview";
const TREND = "/api/v1/perf/analytics/ai/trend";
const RISK = "/api/v1/perf/analytics/ai/risks";
const REPORT = "/api/v1/perf/analytics/ai/report";
const QUALITY = "/api/v1/perf/data/ai/quality";
const COVERAGE = "/api/v1/perf/data/ai/coverage";

function role() {
  return test.info().project.name;
}

/** 首次登录会弹新手引导，遮罩会拦截点击；测试里显式跳过，不改业务代码。 */
async function skipTour(page: Page) {
  const tour = page.locator(".el-tour");
  await tour.waitFor({ state: "visible", timeout: 5000 }).catch(() => {});
  if (await tour.count()) {
    const skip = tour.getByRole("button", { name: /跳过|Skip/i });
    if (await skip.count())
      await skip
        .first()
        .click({ timeout: 3000 })
        .catch(() => {});
  }
}

async function gotoPage(page: Page, hash: string) {
  await page.goto(hash);
  // 页面主体接口先落地，再处理登录引导：引导是异步挂载的，太早跳过会被后到的遮罩挡住点击
  await page.waitForLoadState("networkidle").catch(() => {});
  await skipTour(page);
  await page.keyboard.press("Escape").catch(() => {});
}

test.describe("P9 智析 / 智数", () => {
  test("绩效汇总 AI 分析：概览数字与接口一致，按需加载各标签", async ({ page }) => {
    test.skip(role() !== "operations", "仅运营验证 AI 分析抽屉");
    await gotoPage(page, SUMMARY_HASH);
    const overview = page.waitForResponse((r) => matches(r, OVERVIEW, "POST"));
    await page
      .getByRole("button", { name: /AI 分析/ })
      .first()
      .click();
    const payload = (await (await overview).json()).data as {
      scope: { data_version: string; rule_version: string; period_code: string };
      counts: { total: number; effective: number; pending: number; missing: number };
      scores: { comprehensive: { average: string | null } };
      gaps: Array<{ code: string }>;
    };

    const drawer = page.locator(".el-drawer:visible").last();
    await expect(drawer).toBeVisible();
    await expect(drawer.getByText("智析 · 绩效分析").first()).toBeVisible();
    // 数据快照与规则版本必须来自服务端，页面不得自行编造
    await expect(
      drawer.getByText(`数据快照 ${payload.scope.data_version}`, { exact: false })
    ).toBeVisible();
    await expect(drawer.getByText(payload.scope.rule_version, { exact: false })).toBeVisible();

    const cards = drawer.locator(".insight-card");
    const expected = [
      String(payload.counts.effective),
      String(payload.counts.pending),
      String(payload.counts.missing),
      payload.scores.comprehensive.average ?? "—",
    ];
    for (const [index, value] of expected.entries()) {
      await expect(cards.nth(index).locator(".insight-value")).toHaveText(value);
    }

    // 趋势：切标签才请求，不阻塞首屏
    const trend = page.waitForResponse((r) => matches(r, TREND, "POST"));
    await drawer.getByRole("tab", { name: /趋势对比/ }).click();
    const trendPayload = (await (await trend).json()).data as {
      series: Array<{
        points: Array<{
          period_code: string;
          evaluated: boolean;
          comprehensive_score: string | null;
        }>;
      }>;
      comparability: Array<{ check: string; status: string }>;
    };
    const points = trendPayload.series[0]?.points ?? [];
    expect(points.length).toBeGreaterThan(0);
    // 未评价周期不得补 0：分数列为空，并给出「不补 0」的说明
    for (const point of points) {
      const row = drawer
        .locator(".el-table__body-wrapper tbody tr")
        .filter({ hasText: point.period_code })
        .first();
      const cells = row.locator("td");
      if (point.evaluated) {
        await expect(cells.nth(1)).toHaveText(point.comprehensive_score ?? "");
      } else {
        await expect(cells.nth(1)).toHaveText("");
        await expect(row).toContainText("不补 0");
      }
    }

    // 风险：规则全部只提示，不阻断
    const risk = page.waitForResponse((r) => matches(r, RISK, "POST"));
    await drawer.getByRole("tab", { name: /风险诊断/ }).click();
    const riskPayload = (await (await risk).json()).data as {
      results: Array<{ code: string; blocking: boolean; status: string }>;
      summary: Record<string, number>;
    };
    expect(riskPayload.results.every((item) => item.blocking === false)).toBe(true);
    // 每条规则一条记录，状态与接口逐条一致
    const rules = drawer.locator(".insight-rule");
    await expect(rules).toHaveCount(riskPayload.results.length);
    for (const [index, item] of riskPayload.results.entries()) {
      await expect(rules.nth(index).locator(".el-tag").first()).toHaveText(item.status);
    }

    // 报告：确定性段落 + 数据来源
    const report = page.waitForResponse((r) => matches(r, REPORT, "POST"));
    await drawer.getByRole("tab", { name: /分析报告/ }).click();
    const reportPayload = (await (await report).json()).data as {
      sections: Array<{ code: string }>;
      tables: Array<{ code: string }>;
      scope: { data_version: string };
    };
    expect(reportPayload.sections.map((section) => section.code)).toContain("source");
    expect(reportPayload.scope.data_version).toBe(payload.scope.data_version);
    await expect(drawer.getByText("数据来源及统计口径").first()).toBeVisible();
  });

  test("数据中心 AI 诊断：六维质量与证据覆盖同源", async ({ page }) => {
    test.skip(role() !== "operations", "仅运营验证 AI 数据诊断");
    await gotoPage(page, QUALITY_HASH);
    const quality = page.waitForResponse((r) => matches(r, QUALITY, "POST"));
    await page
      .getByRole("button", { name: /AI 数据诊断/ })
      .first()
      .click();
    const payload = (await (await quality).json()).data as {
      dimensions: Array<{ code: string; status: string }>;
      findings: Array<{ code: string }>;
      summary: Record<string, number>;
    };

    const drawer = page.locator(".el-drawer:visible").last();
    await expect(drawer).toBeVisible();
    await expect(drawer.getByText("智数 · 数据智能").first()).toBeVisible();
    // 六个维度必须全部出现，未评估维度不能显示为通过
    expect(payload.dimensions.map((item) => item.code)).toEqual([
      "completeness",
      "uniqueness",
      "consistency",
      "timeliness",
      "validity",
      "traceability",
    ]);
    await expect(drawer.locator(".insight-card")).toHaveCount(payload.dimensions.length);
    await expect(drawer.locator(".el-table__body-wrapper tbody tr").first()).toHaveCount(
      payload.findings.length ? 1 : 0
    );

    const coverage = page.waitForResponse((r) => matches(r, COVERAGE, "POST"));
    await drawer.getByRole("tab", { name: /证据覆盖/ }).click();
    const coveragePayload = (await (await coverage).json()).data as {
      rows: Array<Record<string, string>>;
      summary: Record<string, number>;
    };
    const table = drawer.locator(".el-table").last();
    await expect(table.locator(".el-table__body-wrapper tbody tr").first()).toHaveCount(
      coveragePayload.rows.length ? 1 : 0
    );
    // 覆盖恒等式：已确认 + 待确认 + 无证据 = 指标总数
    expect(
      coveragePayload.summary.confirmed +
        coveragePayload.summary.pending +
        coveragePayload.summary.none
    ).toBe(coveragePayload.summary.indicators);
  });

  test("抽屉深浅主题与横向溢出", async ({ page }) => {
    test.skip(role() !== "operations", "仅运营验证主题");
    await gotoPage(page, SUMMARY_HASH);
    const overview = page.waitForResponse((r) => matches(r, OVERVIEW, "POST"));
    await page
      .getByRole("button", { name: /AI 分析/ })
      .first()
      .click();
    await overview;
    const drawer = page.locator(".el-drawer:visible").last();
    await expect(drawer.locator(".insight-card").first()).toBeVisible();

    const read = () =>
      page.evaluate(() => {
        const card = document.querySelector(".el-drawer .insight-card");
        const label = document.querySelector(".el-drawer .insight-label");
        const drawer = document.querySelector(".el-drawer");
        return {
          card: card ? getComputedStyle(card).backgroundColor : "",
          label: label ? getComputedStyle(label).color : "",
          drawer: drawer ? getComputedStyle(drawer).backgroundColor : "",
        };
      });
    const light = await read();
    await page.evaluate(() => document.documentElement.classList.add("dark"));
    await expect
      .poll(() => read().then((value) => `${value.card}|${value.label}|${value.drawer}`), {
        timeout: 5000,
      })
      .not.toBe(`${light.card}|${light.label}|${light.drawer}`);
    const dark = await read();
    expect(dark.drawer).not.toBe(light.drawer);
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth
    );
    expect(overflow).toBeLessThanOrEqual(1);
    await page.evaluate(() => document.documentElement.classList.remove("dark"));
  });

  test("无汇总角色的分析接口被服务端拒绝", async ({ page }) => {
    test.skip(["operations", "coo", "ceo"].includes(role()), "仅非汇总角色");
    await gotoPage(page, SUMMARY_HASH);
    const token = await page.evaluate(() => localStorage.getItem("access_token"));
    const api = await page.request.post(OVERVIEW, {
      headers: { Authorization: `Bearer ${token}` },
      data: { period_code: "26H2" },
    });
    expect(api.status()).toBe(403);
  });
});
