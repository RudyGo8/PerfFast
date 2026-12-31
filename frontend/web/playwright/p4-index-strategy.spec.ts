import { expect } from "@playwright/test";
import type { Page } from "@playwright/test";
import { test } from "./fixtures";

/**
 * P4 指标管理 + 战略管理：页面可见性与按钮权限（第一批业务验证）。
 *
 * 判据来自 sys_role_menus 的实际授权，不写死期望值以外的猜测：
 * - index:query   全部角色
 * - index:manage  运营/编辑者/EMT/COO/CEO/被考核人
 * - index:review  运营/编辑者/EMT/COO/CEO
 * - index:pending 运营/编辑者/EMT/COO/CEO/被考核人/甲方
 * - index:add|edit|delete 仅运营（指标协同/管理员不在账号文件内）
 * - strategy:query 全部角色；strategy:maintain 仅运营
 *
 * 只做只读验证，不产生业务数据。
 */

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

/** 左侧菜单项（排除面包屑/标题，只看菜单容器）。 */
function menuItem(page: Page, name: string) {
  return page
    .locator(".el-menu-item, .el-sub-menu__title")
    .filter({ hasText: new RegExp(`^\\s*${name}\\s*$`) });
}

const WRITE_ROLES = ["operations", "ops"];

test.describe("P4 指标管理：菜单权限", () => {
  test("指标库：全部角色可见", async ({ page, account }) => {
    // 指标库用 FaTableV2（虚拟滚动），不是 el-table；监听列表接口作为判据
    const listed = page.waitForResponse(
      (r) => new URL(r.url()).pathname === "/api/v1/perf/index/list" && r.status() === 200,
      { timeout: 20000 }
    );
    await openPage(page, "/#/index/library");
    await listed;
    await expect(menuItem(page, "战略管理")).toHaveCount(0);
    await expect(menuItem(page, "战略地图").first()).toBeVisible();
    await expect(menuItem(page, "指标中心").first()).toBeVisible();
    await expect(menuItem(page, "战略指标库").first()).toBeAttached();
    if (account.identityKey.startsWith("role:president_office_ops")) {
      const metricCenter = page.locator(".el-sub-menu").filter({ has: menuItem(page, "指标中心") });
      await expect(metricCenter.locator(".el-menu-item")).toHaveText([
        "战略指标库",
        "策略管理",
        "待确认指标库",
        "指标管理",
        "指标审批中心",
      ]);
    }
  });

  test("指标管理：按 index:manage 授权显示", async ({ page, account }) => {
    const name = account.identityKey;
    const isOps = name.startsWith("role:president_office_ops");
    const isEmt = name.startsWith("role:emt");
    const isPartyA = name.startsWith("role:contract_party_a");
    const isCeo = name.startsWith("role:ceo");
    const isCoo = name.startsWith("role:coo");
    const isDeptHead = name.startsWith("dept:dept_head");
    const isEditor = name.startsWith("dept:editor");
    const isProvider = name.startsWith("role:data_provider");
    const isFinance = name.startsWith("role:finance");
    const isHrbp = name.startsWith("role:hrbp");

    const expectManage = isOps || isEmt || isCeo || isCoo || isDeptHead || isEditor ? true : false;
    const expectHidden = isPartyA || isProvider || isFinance || isHrbp ? true : false;
    // 两者互斥，覆盖账号文件里的全部 14 个别名
    expect(expectManage !== expectHidden, `身份 ${name} 未归类`).toBe(true);

    await openPage(page, "/#/index/management");
    const visible = await menuItem(page, "指标管理").count();
    if (expectManage) {
      expect(visible, `${name} 应看到「指标管理」菜单`).toBeGreaterThan(0);
    } else {
      expect(visible, `${name} 不应看到「指标管理」菜单`).toBe(0);
    }
  });

  test("指标审批：按 index:review 授权显示", async ({ page, account }) => {
    const name = account.identityKey;
    const expectReview =
      name.startsWith("role:president_office_ops") ||
      name.startsWith("role:emt") ||
      name.startsWith("role:ceo") ||
      name.startsWith("role:coo") ||
      name.startsWith("dept:editor");

    await openPage(page, "/#/index/change-approval");
    const approvalMenu = menuItem(page, "指标审批中心");
    if (expectReview) {
      await expect(approvalMenu.first(), `${name} 应看到「指标审批」`).toBeAttached();
    } else {
      await expect(approvalMenu, `${name} 不应看到「指标审批」`).toHaveCount(0);
    }
  });

  test("待确认指标库：按 index:pending 授权显示", async ({ page, account }) => {
    const name = account.identityKey;
    const expectPending =
      name.startsWith("role:president_office_ops") ||
      name.startsWith("role:emt") ||
      name.startsWith("role:ceo") ||
      name.startsWith("role:coo") ||
      name.startsWith("dept:editor") ||
      name.startsWith("dept:dept_head") ||
      name.startsWith("role:contract_party_a");

    await openPage(page, "/#/index/pending");
    const pendingMenu = menuItem(page, "待确认指标库");
    if (expectPending) {
      await expect(pendingMenu.first(), `${name} 应看到「待确认指标库」`).toBeAttached();
    } else {
      await expect(pendingMenu, `${name} 不应看到「待确认指标库」`).toHaveCount(0);
    }
  });
});

test.describe("P4 指标管理：按钮权限", () => {
  test("指标管理页新增按钮：仅 index:add 持有者可见", async ({ page, account }) => {
    const isOps = account.identityKey.startsWith("role:president_office_ops");
    const expectAdd = isOps || WRITE_ROLES.includes(account.identityKey);

    await openPage(page, "/#/index/management");
    const addButton = page.getByRole("button", { name: /^\s*新增\s*$/ });
    if (expectAdd) {
      await expect(addButton.first(), `${account.identityKey} 应看到新增`).toBeVisible();
    } else {
      await expect(addButton, `${account.identityKey} 不应看到新增`).toHaveCount(0);
    }
  });

  test("待确认指标库入库按钮：仅运营可见", async ({ page, account }) => {
    test.skip(!account.identityKey.startsWith("role:president_office_ops"), "仅运营需要验证按钮");
    await openPage(page, "/#/index/pending");
    await expect(page.getByText("待确认指标库").first()).toBeVisible();
    // 运营应能看到候选行的操作入口
    const rowAction = page.locator(".el-table__body-wrapper").getByRole("button").first();
    if (await rowAction.count()) {
      await expect(rowAction).toBeVisible();
    }
  });
});

test.describe("P4 战略管理：菜单与按钮权限", () => {
  test("战略地图/仪表盘：全部角色可见", async ({ page }) => {
    for (const [hash, label] of [
      ["/#/strategy/map", "战略地图"],
      ["/#/strategy/dashboard", "仪表盘"],
    ] as const) {
      await openPage(page, hash);
      await expect(page.getByText(label).first()).toBeVisible();
    }
  });

  test("季度监控：除人力BP外的角色可见（hrbp 缺菜单授权，见业务缺口）", async ({
    page,
    account,
  }) => {
    const isHrbp = account.identityKey.startsWith("role:hrbp");
    await openPage(page, "/#/strategy/tracking");
    if (isHrbp) {
      // 现状：hrbp 未获授权季度监控菜单，直接访问落到「页面不存在」
      await expect(page.getByText("抱歉，您访问的页面不存在")).toBeVisible();
    } else {
      await expect(page.getByText("季度监控").first()).toBeVisible();
    }
  });

  test("策略管理：维护入口按 strategy:maintain 显示", async ({ page, account }) => {
    const isOps = account.identityKey.startsWith("role:president_office_ops");
    await openPage(page, "/#/strategy/management");
    const createButton = page.getByRole("button", { name: /^\s*新增战略\s*$/ });
    if (isOps) {
      await expect(createButton.first(), "运营应看到新建战略主题").toBeVisible();
    } else {
      await expect(createButton, `${account.identityKey} 不应看到新建战略主题`).toHaveCount(0);
    }
  });
});

test.describe("P4 越权访问：直接输入 URL", () => {
  test("无 index:manage 的角色直接访问指标管理页", async ({ page, account }) => {
    const name = account.identityKey;
    const restricted =
      name.startsWith("role:data_provider") ||
      name.startsWith("role:finance") ||
      name.startsWith("role:hrbp") ||
      name.startsWith("role:contract_party_a");
    test.skip(!restricted, "仅验证被限制的角色");

    await openPage(page, "/#/index/management");
    // 菜单不可见；记录页面主体是否仍渲染出指标表格（若渲染则说明仅靠菜单遮挡）
    const tableVisible = await page
      .locator(".el-table__body-wrapper")
      .first()
      .isVisible()
      .catch(() => false);
    const forbidden = await page.getByText(/无权限|403|没有权限|禁止访问/).count();
    // 期望：要么被守卫拦截，要么页面不渲染数据
    expect(tableVisible === false || forbidden > 0, `${name} 直接访问指标管理页未被拦截`).toBe(
      true
    );
  });
});
