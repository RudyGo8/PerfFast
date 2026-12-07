import { expect } from "@playwright/test";
import type { Page } from "@playwright/test";
import { test } from "./fixtures";

/** 抽屉标题（FaDrawer 渲染 Element Plus 抽屉）。 */
function drawer(page: Page, title: string) {
  return page.locator(".el-drawer").filter({ hasText: title });
}

/** 首次登录会弹新手引导，遮罩会拦截点击；测试里显式跳过，不改业务代码。 */
async function openPage(page: Page, hash: string) {
  await page.goto(hash);
  const tour = page.locator(".el-tour");
  await tour.waitFor({ state: "visible", timeout: 3000 }).catch(() => {});
  if (await tour.count()) {
    const skip = tour.getByRole("button", { name: /跳过|Skip/i });
    if (await skip.count())
      await skip
        .first()
        .click({ timeout: 3000 })
        .catch(() => {});
  }
}

/** 打开左侧第一条待处理记录（没有数据时返回 false）。 */
async function selectFirst(page: Page, tag: string) {
  const item = page.getByRole("button").filter({ hasText: tag }).first();
  if (!(await item.count())) return false;
  await item.click();
  return true;
}

test.describe("P7 合约评价页面与权限", () => {
  test("运营：初审列表、历史抽屉与驳回弹窗", async ({ page, account }) => {
    test.skip(!account.identityKey.startsWith("role:president_office_ops"), "仅总裁办运营身份");
    await openPage(page, "/#/review/initial");
    await expect(page.getByText("经营合约初审").first()).toBeVisible();
    await expect(page.getByRole("combobox").first()).toBeVisible();

    // 顶部“初审通过/驳回”按钮受功能权限控制，运营可见，且没有校准页的保存按钮。
    await expect(page.getByRole("button", { name: "保存校正" })).toHaveCount(0);

    if (await selectFirst(page, "待初审")) {
      await page.getByRole("button", { name: "初审历史" }).click();
      await expect(drawer(page, "初审历史")).toBeVisible();
      await page.keyboard.press("Escape");

      await page.getByRole("button", { name: "驳回", exact: true }).click();
      const rejectDialog = page.locator(".el-dialog").filter({ hasText: "请填写驳回原因" });
      await expect(rejectDialog).toBeVisible();
      await expect(rejectDialog.getByRole("button", { name: "确认驳回" })).toBeDisabled();
      await rejectDialog.getByRole("button", { name: "取消" }).click();
      await expect(rejectDialog).toHaveCount(0);

      // 通过前二次确认；只验证弹窗，不写库。
      await page.getByRole("button", { name: "初审通过" }).click();
      const confirm = page.locator(".el-message-box");
      await expect(confirm).toBeVisible();
      await expect(confirm).toContainText("确认通过");
      await confirm.getByRole("button", { name: /取消|Cancel/ }).click();
      await expect(confirm).toHaveCount(0);
    }
  });

  test("EMT：校准页字段、操作按钮与评审历史", async ({ page, account }) => {
    test.skip(account.identityKey !== "role:emt:0", "仅分管 EMT 身份");
    await openPage(page, "/#/review/score");
    await expect(page.getByText("经营合约校准").first()).toBeVisible();

    const selected = await page
      .getByRole("button")
      .filter({ hasText: "待 EMT 评审" })
      .first()
      .count();
    if (selected) {
      await page.getByRole("button").filter({ hasText: "待 EMT 评审" }).first().click();
      await expect(page.getByRole("button", { name: "保存校正" })).toBeVisible();
      await expect(page.getByRole("button", { name: "通过", exact: true })).toBeVisible();
      await expect(page.getByRole("button", { name: "驳回", exact: true })).toBeVisible();
      await expect(page.getByText("指标明细与细项校正")).toBeVisible();

      await page.getByRole("button", { name: "评审历史" }).click();
      await expect(drawer(page, "评审历史")).toBeVisible();
      await page.keyboard.press("Escape");
    } else {
      await expect(page.getByText("当前没有待评审的记录")).toBeVisible();
    }
  });

  test("COO：校准页只读/可写边界与历史", async ({ page, account }) => {
    test.skip(account.identityKey !== "role:coo:0", "仅 COO 身份");
    await openPage(page, "/#/review/score");
    await expect(page.getByText("经营合约校准").first()).toBeVisible();

    const selected = await page
      .getByRole("button")
      .filter({ hasText: "待 COO 评审" })
      .first()
      .count();
    if (selected) {
      await page.getByRole("button").filter({ hasText: "待 COO 评审" }).first().click();
      await expect(page.getByRole("button", { name: "保存校正" })).toBeVisible();
      await page.getByRole("button", { name: "评审历史" }).click();
      await expect(drawer(page, "评审历史")).toBeVisible();
      await page.keyboard.press("Escape");
    } else {
      await expect(page.getByText("当前没有待评审的记录")).toBeVisible();
    }
  });

  test("被考核人：自评页与提交确认，不出现审批按钮", async ({ page, account }) => {
    test.skip(!account.identityKey.startsWith("dept:dept_head:"), "仅被考核人身份");
    await openPage(page, "/#/review/self");
    await expect(page.getByText("完成情况录入").first()).toBeVisible();
    await expect(page.getByRole("button", { name: "保存草稿" })).toBeVisible();
    await expect(page.getByRole("button", { name: "提交自评" })).toBeVisible();
    await expect(page.getByRole("button", { name: "初审通过" })).toHaveCount(0);
    await expect(page.getByRole("button", { name: "保存校正" })).toHaveCount(0);

    await page.getByRole("button", { name: "历史记录" }).click();
    await expect(drawer(page, "历史记录")).toBeVisible();
    await page.keyboard.press("Escape");

    // 提交前二次确认；取消后不写库。
    await page.getByRole("button", { name: "提交自评" }).click();
    const confirm = page.locator(".el-message-box");
    await expect(confirm).toBeVisible();
    await expect(confirm).toContainText("提交后将进入评审流程");
    await confirm.getByRole("button", { name: /取消|Cancel/ }).click();
    await expect(confirm).toHaveCount(0);
  });

  test("述职汇总：表格、新增打分弹窗与评委唯一性提示", async ({ page, account }) => {
    test.skip(
      !["role:president_office_ops:0", "role:emt:0", "role:coo:0"].includes(account.identityKey),
      "仅打分角色"
    );
    await openPage(page, "/#/review/presentation");
    await expect(page.getByText("述职情况汇总").first()).toBeVisible();
    if (await page.locator(".el-table__body-wrapper tbody tr").count()) {
      await expect(page.getByRole("columnheader", { name: "部门" })).toBeVisible();
      await expect(page.getByRole("columnheader", { name: "综合得分" })).toBeVisible();
    } else {
      await expect(page.getByText("本期没有述职评分记录")).toBeVisible();
    }

    await page.getByRole("button", { name: "新增打分" }).click();
    const dialog = page.locator(".el-dialog").filter({ hasText: "评委打分表" });
    await expect(dialog).toBeVisible();
    await expect(dialog.getByRole("button", { name: "保存" })).toBeVisible();
    await dialog.getByRole("button", { name: "取消" }).click();
    await expect(dialog).toHaveCount(0);
  });
});
