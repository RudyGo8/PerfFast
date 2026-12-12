import { expect } from "@playwright/test";
import { test } from "./fixtures";

test("指标库和考核排期使用可读标签，紧凑布局保持筛选尺寸", async ({ page }, info) => {
  test.skip(info.project.name !== "ops", "运营角色可见两个页面");
  for (const [path, labels] of [
    ["/index/library", ["指标类型", "指标属性", "推荐应用组织", "取数源", "关键词"]],
    ["/ops/schedule", ["考核周期"]],
  ] as const) {
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto("/#" + path);
    const bar = page.locator(".fa-search-bar:visible").first();
    const fields = bar.locator(".el-form-item__label");
    await expect(fields).toHaveText([...labels]);
    await expect(bar).not.toContainText("永不锁死");
    for (const width of [1440, 390]) {
      await page.setViewportSize({ width, height: 900 });
      await expect(bar).toHaveCSS("padding", "12px 16px");
      await expect(bar.locator(".search-form")).toHaveCSS("gap", "12px 16px");
      await expect(fields.first()).toHaveCSS("font-size", "14px");
      await expect(fields.first()).toHaveCSS("font-weight", "400");
      await expect(fields.first()).toHaveCSS("padding-right", "8px");
      await expect(bar.locator(".el-select__wrapper").first()).toHaveCSS("height", "32px");
      await expect.poll(() => bar.evaluate((el) => el.scrollWidth <= el.clientWidth)).toBe(true);
    }
  }
});
