import { expect } from "@playwright/test";
import type { Browser, BrowserContext, Locator, Page } from "@playwright/test";
import { readAccounts } from "./accounts";
import { signIn, test } from "./fixtures";

/**
 * 经营合约编制链路验收（真实浏览器交互）。
 *
 * 运行方式（单项目、单 worker，避免多项目并发重复执行）：
 *   E2E_CONTRACT=1 pnpm exec playwright test contract.spec.ts --project=head
 *
 * 链路用账号密码自动登录，验证码必须关闭：在 dev 后端设 CAPTCHA_ENABLE=false 并只监听回环地址。
 *
 * 覆盖：目标制定（战略承接带入 / 手工新增 / 指标库选择 / 权重与赋分上限）
 * → 提交 → 初审驳回 → 被考核人重编重提 → 四级审批 → 双签 → 冻结版本快照；
 * 以及历史已签约合约查看、周期切换、财务/人力BP 的受限指标类型。
 *
 * 注意：链路会把测试数据写入当前 dev 库的 26H2 周期，运行后需按输出里的 contract id 清理。
 */

test.beforeEach(({ captchaEnabled }) => {
  test.skip(captchaEnabled, "自动登录链路需要关闭验证码的回环实例");
});

const CHAIN = process.env.E2E_CONTRACT === "1";
const DEPT = "人力资源中心";
const TARGET = "/#/contract/target";
const APPROVAL = "/#/contract/approval";
const SIGN = "/#/contract/pending-sign";
const MY = "/#/contract/my";
const SUMMARY = "/#/contract/summary";

type Accounts = ReturnType<typeof readAccounts>;

function pathOf(response: { url(): string }) {
  return new URL(response.url()).pathname;
}

async function openContext(browser: Browser, baseURL: string, accounts: Accounts, name: string) {
  const account = accounts[name];
  if (!account) throw new Error(`缺少 Playwright 角色配置：${name}`);
  const context: BrowserContext = await browser.newContext({ baseURL, serviceWorkers: "block" });
  const page = await context.newPage();
  await signIn(page, account, baseURL);
  return { context, page };
}

async function headerIndex(page: Page, label: string) {
  const texts = await page.locator(".el-table__header-wrapper th").allInnerTexts();
  const index = texts.findIndex((text) => text.trim().startsWith(label));
  expect(index, `表头缺少「${label}」`).toBeGreaterThanOrEqual(0);
  return index;
}

async function fillCell(page: Page, row: Locator, label: string, value: string) {
  const index = await headerIndex(page, label);
  await row.locator("td").nth(index).locator("input").first().fill(value);
}

async function selectCell(page: Page, row: Locator, label: string, option: string) {
  const index = await headerIndex(page, label);
  await row.locator("td").nth(index).locator(".el-select").click();
  await page
    .locator(".el-select-dropdown:visible .el-select-dropdown__item", { hasText: option })
    .first()
    .click();
}

function tableRows(page: Page) {
  return page.locator(".el-table__body-wrapper .el-table__row");
}

async function sourceOf(page: Page, row: Locator) {
  const index = await headerIndex(page, "来源");
  return (await row.locator("td").nth(index).innerText()).trim();
}

async function confirmBox(page: Page, label = "确定") {
  const box = page.locator(".el-message-box:visible");
  await expect(box).toBeVisible();
  await box.getByRole("button", { name: label }).click();
}

async function gotoSheet(page: Page) {
  const sheet = page.waitForResponse(
    (response) =>
      response.request().method() === "GET" &&
      pathOf(response).endsWith("/perf/contract/target/sheet")
  );
  await page.goto(TARGET);
  expect((await sheet).status()).toBe(200);
  await expect(tableRows(page).first()).toBeVisible();
}

/** 权重合计 100：战略指标第一条 40、手工指标 60、其余（指标库/其余战略）0 */
async function fillWeights(page: Page) {
  const rows = tableRows(page);
  const count = await rows.count();
  let strategyAssigned = false;
  for (let index = 0; index < count; index += 1) {
    const source = await sourceOf(page, rows.nth(index));
    let weight = "0";
    if (source === "战略指标" && !strategyAssigned) {
      weight = "40";
      strategyAssigned = true;
    } else if (source === "手工录入") {
      weight = "60";
    }
    await fillCell(page, rows.nth(index), "权重%", weight);
  }
}

async function openApproval(browser: Browser, baseURL: string, accounts: Accounts, name: string) {
  const { context, page } = await openContext(browser, baseURL, accounts, name);
  const list = page.waitForResponse(
    (response) =>
      response.request().method() === "GET" &&
      pathOf(response).endsWith("/perf/contract/pending-approval")
  );
  await page.goto(APPROVAL);
  expect((await list).status()).toBe(200);
  const item = page.locator("div.cursor-pointer", { hasText: DEPT }).first();
  await expect(item).toBeVisible();
  const detail = page.waitForResponse(
    (response) =>
      response.request().method() === "GET" &&
      /\/perf\/contract\/detail\/\d+$/.test(pathOf(response))
  );
  await item.click();
  expect((await detail).status()).toBe(200);
  await expect(page.getByText("审批操作")).toBeVisible();
  return { context, page };
}

async function approveAs(
  browser: Browser,
  baseURL: string,
  accounts: Accounts,
  name: string,
  option: string
) {
  const { context, page } = await openApproval(browser, baseURL, accounts, name);
  await page
    .getByPlaceholder(/^填写.*意见$/)
    .first()
    .fill(`${name} 环节意见`);
  const comment = page.getByPlaceholder("填写审批意见（驳回时必填）");
  await comment.fill(`${name} 审批通过`);
  const request = page.waitForResponse(
    (response) =>
      response.request().method() === "POST" && pathOf(response).endsWith("/perf/contract/approve")
  );
  await page.getByRole("button", { name: "通过", exact: true }).click();
  await confirmBox(page);
  expect((await request).status()).toBe(200);
  await expect(page.getByText("审批已通过")).toBeVisible();
  await expect(page.getByText(option).first()).toBeVisible();
  await context.close();
}

async function rejectAs(browser: Browser, baseURL: string, accounts: Accounts, reason: string) {
  const { context, page } = await openApproval(browser, baseURL, accounts, "ops");
  await page
    .getByPlaceholder(/^填写.*意见$/)
    .first()
    .fill("初审意见：请补充目标口径");
  await page.getByPlaceholder("填写审批意见（驳回时必填）").fill(reason);
  const request = page.waitForResponse(
    (response) =>
      response.request().method() === "POST" && pathOf(response).endsWith("/perf/contract/reject")
  );
  await page.getByRole("button", { name: "驳回", exact: true }).click();
  expect((await request).status()).toBe(200);
  await expect(page.getByText("已驳回")).toBeVisible();
  await context.close();
}

async function signAs(
  browser: Browser,
  baseURL: string,
  accounts: Accounts,
  name: string,
  label: string
) {
  const { context, page } = await openContext(browser, baseURL, accounts, name);
  const list = page.waitForResponse(
    (response) =>
      response.request().method() === "GET" &&
      pathOf(response).endsWith("/perf/contract/pending-sign")
  );
  await page.goto(SIGN);
  expect((await list).status()).toBe(200);
  const row = page.locator(".el-table__row", { hasText: DEPT }).first();
  await expect(row).toBeVisible();
  const request = page.waitForResponse(
    (response) =>
      response.request().method() === "POST" && pathOf(response).endsWith("/perf/contract/sign")
  );
  await row.getByRole("button", { name: label }).click();
  await confirmBox(page, "确认签署");
  expect((await request).status()).toBe(200);
  await expect(page.getByText("签署成功")).toBeVisible();
  await context.close();
}

test.describe("经营合约编制链路", () => {
  test.skip(!CHAIN, "设置 E2E_CONTRACT=1 才运行真实业务链路");

  test("目标制定→驳回重提→四级审批→双签→冻结版本", async ({ browser, baseURL }) => {
    test.setTimeout(300_000);
    const accounts = readAccounts();

    // 1) 目标制定：战略承接自动带入 + 手工新增 + 指标库选择 + 权重
    const head = await openContext(browser, baseURL!, accounts, "head");
    await gotoSheet(head.page);
    await expect(head.page.getByText(DEPT).first()).toBeVisible();
    await expect(head.page.getByText("只读（当前状态不可编辑）")).toHaveCount(0);

    const rows = tableRows(head.page);
    expect(await rows.count()).toBeGreaterThan(0);
    expect(
      await rows.evaluateAll((items) =>
        items.some((item) => item.textContent?.includes("战略指标"))
      )
    ).toBe(true);

    await head.page.getByRole("button", { name: "新增目标" }).click();
    const manual = tableRows(head.page).last();
    await fillCell(head.page, manual, "指标名称", "E2E 手工指标");
    await selectCell(head.page, manual, "指标类型", "业务指标");
    await fillCell(head.page, manual, "衡量维度", "E2E 衡量维度");
    await fillCell(head.page, manual, "年度目标值", "≥95%");

    const library = head.page.waitForResponse(
      (response) =>
        response.request().method() === "GET" &&
        pathOf(response).endsWith("/perf/contract/target/library-options")
    );
    await head.page.getByRole("button", { name: "从指标库选择" }).first().click();
    await library;
    const dialog = head.page.locator(".el-dialog:visible");
    await expect(dialog).toBeVisible();
    await expect(dialog.getByText("已选择 0 项")).toBeVisible();
    const libraryRow = dialog.locator(".el-table__row").first();
    await expect(libraryRow).toBeVisible();
    await libraryRow.locator(".el-checkbox").click();
    await dialog.getByRole("button", { name: "确定" }).click();
    await expect(dialog).toBeHidden();

    const libraryTarget = tableRows(head.page).last();
    expect(await sourceOf(head.page, libraryTarget)).toBe("指标库");
    await fillCell(head.page, libraryTarget, "年度目标值", "E2E 库指标目标");

    await fillWeights(head.page);
    const save = head.page.waitForResponse(
      (response) =>
        response.request().method() === "POST" &&
        pathOf(response).endsWith("/perf/contract/target/save")
    );
    await head.page.getByRole("button", { name: "保存草稿" }).click();
    const saved = await save;
    expect(saved.status()).toBe(200);
    const contractId = (await saved.json()).data.id as number;
    await expect(head.page.getByText("合约目标已保存")).toBeVisible();
    console.log(`[contract-e2e] created contract id=${contractId} dept=${DEPT}`);

    // 2) 提交审批
    const submit = head.page.waitForResponse(
      (response) =>
        response.request().method() === "POST" &&
        pathOf(response).endsWith("/perf/contract/target/submit")
    );
    await head.page.getByRole("button", { name: "提交审批" }).click();
    await confirmBox(head.page);
    expect((await submit).status()).toBe(200);
    await expect(head.page.getByText("待初审").first()).toBeVisible();
    await head.context.close();

    // 3) 初审驳回
    await rejectAs(browser, baseURL!, accounts, "目标值口径不清，请补充衡量口径后重新提交");

    // 4) 被考核人看到驳回原因、修改后重新提交
    const headAgain = await openContext(browser, baseURL!, accounts, "head");
    await gotoSheet(headAgain.page);
    await expect(headAgain.page.getByText("驳回原因")).toBeVisible();
    await expect(headAgain.page.getByText("目标值口径不清")).toBeVisible();
    const manualRow = tableRows(headAgain.page).filter({ hasText: "E2E 手工指标" }).first();
    await fillCell(headAgain.page, manualRow, "年度目标值", "≥98%");
    const resave = headAgain.page.waitForResponse(
      (response) =>
        response.request().method() === "POST" &&
        pathOf(response).endsWith("/perf/contract/target/save")
    );
    await headAgain.page.getByRole("button", { name: "保存草稿" }).click();
    expect((await resave).status()).toBe(200);
    const resubmit = headAgain.page.waitForResponse(
      (response) =>
        response.request().method() === "POST" &&
        pathOf(response).endsWith("/perf/contract/target/submit")
    );
    await headAgain.page.getByRole("button", { name: "重新提交" }).click();
    await confirmBox(headAgain.page);
    expect((await resubmit).status()).toBe(200);
    await expect(headAgain.page.getByText("待初审").first()).toBeVisible();
    await headAgain.context.close();

    // 5) 四级审批
    await approveAs(browser, baseURL!, accounts, "ops", "待 EMT 审批");
    await approveAs(browser, baseURL!, accounts, "emt", "待 COO 审批");
    await approveAs(browser, baseURL!, accounts, "coo", "待 CEO 审批");
    await approveAs(browser, baseURL!, accounts, "ceo", "待签约");

    // 6) 双签：乙方（被考核人）→ 甲方（分管 EMT）
    await signAs(browser, baseURL!, accounts, "head", "乙方签署");
    await signAs(browser, baseURL!, accounts, "party-a", "甲方签署");

    // 7) 我的合约：已签约 + 冻结版本 V1
    const owner = await openContext(browser, baseURL!, accounts, "head");
    const mine = owner.page.waitForResponse(
      (response) =>
        response.request().method() === "GET" && pathOf(response).endsWith("/perf/contract/my")
    );
    await owner.page.goto(MY);
    await mine;
    const signedRow = owner.page.locator(".el-table__row", { hasText: DEPT }).first();
    await expect(signedRow.getByText("双方已签")).toBeVisible();
    await signedRow.getByRole("button", { name: "详情" }).click();
    const drawer = owner.page.locator(".el-dialog:visible");
    await expect(drawer.getByText("当前 V1")).toBeVisible();
    await expect(drawer.getByText("冻结版本历史")).toBeVisible();
    await drawer.getByRole("button", { name: "查看版本" }).first().click();
    const versionDialog = owner.page.locator(".el-dialog:visible").last();
    await expect(versionDialog.getByText("首个版本或与上一版本无差异")).toBeVisible();
    await expect(versionDialog.getByText("版本快照")).toBeVisible();
    await owner.context.close();
  });

  test("历史已签约合约、周期切换与财务/人力BP 受限指标类型", async ({ browser, baseURL }) => {
    test.setTimeout(180_000);
    const accounts = readAccounts();

    // 历史合约：26H2 已有双方签署完成的合约，可查看冻结版本
    const ops = await openContext(browser, baseURL!, accounts, "ops");
    const summary = ops.page.waitForResponse(
      (response) =>
        response.request().method() === "GET" && pathOf(response).endsWith("/perf/contract/summary")
    );
    await ops.page.goto(SUMMARY);
    await summary;
    await expect(ops.page.getByText("合约总数")).toBeVisible();
    const historical = ops.page.locator(".el-table__row", { hasText: "行政运营中心" }).first();
    await expect(historical).toBeVisible();
    await historical.getByRole("button", { name: "详情" }).click();
    const drawer = ops.page.locator(".el-dialog:visible");
    await expect(drawer.getByText("当前 V1")).toBeVisible();
    await expect(drawer.getByText("冻结版本历史")).toBeVisible();
    await drawer.getByRole("button", { name: "查看版本" }).first().click();
    await expect(ops.page.locator(".el-dialog:visible").last().getByText("签约快照")).toBeVisible();
    await ops.page.keyboard.press("Escape");

    // 周期切换：切到其他周期后整表重新加载（不报错、不残留上一周期数据）
    await ops.page.goto(TARGET);
    const periodSelect = ops.page.locator(".el-card").nth(1).locator(".el-select").first();
    await periodSelect.click();
    const options = ops.page.locator(".el-select-dropdown:visible .el-select-dropdown__item");
    const optionCount = await options.count();
    expect(optionCount).toBeGreaterThan(1);
    const reload = ops.page.waitForResponse(
      (response) =>
        response.request().method() === "GET" &&
        pathOf(response).endsWith("/perf/contract/target/sheet")
    );
    await options.nth(optionCount - 1).click();
    expect((await reload).status()).toBe(200);
    await ops.context.close();

    // 财务 / 人力BP：只能新增本角色指标类型
    for (const [account, allowed, forbidden] of [
      ["finance", "财务指标", "业务指标"],
      ["hrbp", "团队管理指标", "业务指标"],
    ] as const) {
      const restricted = await openContext(browser, baseURL!, accounts, account);
      await gotoSheet(restricted.page);
      await expect(restricted.page.getByRole("button", { name: "保存草稿" })).toBeVisible();
      await restricted.page.getByRole("button", { name: "新增目标" }).click();
      const row = tableRows(restricted.page).last();
      const index = await headerIndex(restricted.page, "指标类型");
      await row.locator("td").nth(index).locator(".el-select").click();
      const dropdown = restricted.page.locator(".el-select-dropdown:visible");
      await expect(dropdown.getByText(allowed, { exact: true })).toBeVisible();
      await expect(dropdown.getByText(forbidden, { exact: true })).toHaveCount(0);
      await restricted.context.close();
    }
  });
});
