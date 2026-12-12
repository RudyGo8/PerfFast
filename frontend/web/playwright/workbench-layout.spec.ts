import { existsSync } from "node:fs";
import { expect, test } from "@playwright/test";
import { storageStatePath } from "./accounts";

// 跨模块验收使用本地管理员会话，每轮仅执行一次。
const adminState = storageStatePath("super");
test.use({ storageState: adminState });

test.describe("工作台与业务列表布局", () => {
  test.beforeEach(() => {
    const { project, config } = test.info();
    test.skip(
      project.name !== config.projects[0]?.name || !existsSync(adminState),
      "需要管理员登录态"
    );
  });

  test("工作台单入口展示简报和绩效分析", async ({ page }) => {
    await page.goto("/#/dashboard");
    await page.locator(".workbench-brief__action").click();
    await expect(page.locator(".insight-fab")).toHaveCount(0);
    const drawer = page.locator(".el-drawer:visible");
    await expect(drawer.locator("#pane-brief")).toContainText("我的待办");
    await expect(drawer.getByRole("tab")).toHaveCount(6);
    await drawer.locator("#tab-overview").click();
    await expect(drawer.locator("#pane-overview")).toBeVisible();
    await drawer.locator("#tab-brief").click();
    await expect(drawer.locator("#pane-brief")).toBeVisible();
  });

  test("合约审核、总表和指标库的统计卡同高，分页靠底", async ({ page }) => {
    await page.setViewportSize({ width: 1600, height: 950 });
    for (const path of ["contract/approval", "contract/summary", "index/library"]) {
      await page.goto("/#/" + path);
      const card = page.locator(".fa-stat-group-item:visible, .fa-stats-card:visible").first();
      await expect(card).toHaveCSS("height", "108px");
      const list = page.locator(".fa-table-card:visible").first();
      await expect(list.locator(".el-pagination")).toBeVisible();
      await expect
        .poll(() => list.evaluate((el) => Math.round(el.getBoundingClientRect().bottom)))
        .toBe(930);
      await expect
        .poll(() =>
          list.evaluate((el) =>
            Math.round(el.querySelector(".el-pagination")!.getBoundingClientRect().bottom)
          )
        )
        .toBe(909);
    }
    await page.setViewportSize({ width: 980, height: 760 });
    await page.goto("/#/contract/summary");
    const table = page.locator(".fa-table__main:visible").first();
    await expect.poll(() => table.evaluate((el) => el.clientHeight)).toBeGreaterThan(150);
    const pager = page.locator(".el-pagination:visible").first();
    await pager.scrollIntoViewIfNeeded();
    await expect(pager).toBeInViewport();
  });
});
