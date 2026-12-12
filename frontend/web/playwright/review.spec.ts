import { expect } from "@playwright/test";
import type { Locator, Page } from "@playwright/test";
import { test } from "./fixtures";
import type { Account } from "./accounts";

/**
 * P7 评价流程（1210 评审口径）页面与权限 E2E。
 *
 * - 只读验收：二次确认与弹窗一律取消，不向开发库写入数据。
 * - 数据无关：按当前状态分支（无数据 / 待处理 / 已提交 / 已归档），不依赖特定演示数据。
 * - 菜单授权（sys_role_menus）：01 含签约甲方，02 运营/COO/CEO，03 EMT/COO/CEO，
 *   04/05 仅 COO/CEO，06 被考核人/COO/CEO；其余角色访问应落 404。
 *
 * 运行：pnpm test:e2e review.spec.ts（登录态失效时先 pnpm test:e2e:auth --account=<角色>）。
 */

const PAGE_TIMEOUT = 30_000;
const NOT_FOUND = "抱歉，您访问的页面不存在";

const INITIAL_ROLES = ["president_office_ops", "coo", "ceo"];
const SCORE_ROLES = ["emt", "coo", "ceo"];
const PRESENTATION_ROLES = ["coo", "ceo"];
const SUMMARY_ROLES = ["coo", "ceo"];
const CROSS_ROLES = ["coo", "ceo"];
/** 01 页面除被考核人外，还有菜单权限的代填/只读角色。 */
const SELF_OTHER_ROLES = [
  "editor",
  "hrbp",
  "finance",
  "president_office_ops",
  "coo",
  "ceo",
  "emt",
  "contract_party_a",
];

const hasRole = (account: Account, code: string) => account.identityKey.startsWith(`role:${code}:`);
const hasDeptRole = (account: Account, code: string) =>
  account.identityKey.startsWith(`dept:${code}:`);
const inRoles = (account: Account, codes: string[]) =>
  codes.some((code) => hasRole(account, code) || hasDeptRole(account, code));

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

/** 等页面骨架出现并结束加载（开发服务器首次编译路由可能较慢）。 */
async function ready(page: Page, root: Locator) {
  await expect(root).toBeVisible({ timeout: PAGE_TIMEOUT });
  await page.waitForFunction(
    () =>
      ![...document.querySelectorAll(".el-loading-mask")].some(
        (el) => el.getClientRects().length > 0
      ),
    null,
    { timeout: 15_000 }
  );
}

/** 无菜单权限的角色访问评价页：首次进入会被重定向到首页，之后的未知路由落 404；两种都不应渲染评价页。 */
async function expectNotFound(page: Page, hash: string) {
  await page.waitForFunction(
    ([target, notFound]) => location.hash !== target || document.body.innerText.includes(notFound),
    [hash, NOT_FOUND],
    { timeout: PAGE_TIMEOUT }
  );
  await page.waitForTimeout(1000);
  await expect(page.locator(".review-page")).toHaveCount(0);
}

/** 二次确认弹窗：断言文案后取消，不写库。 */
async function cancelConfirm(page: Page, text: string) {
  const confirm = page.locator(".el-message-box");
  await expect(confirm).toBeVisible();
  await expect(confirm).toContainText(text);
  await confirm.getByRole("button", { name: /取消|Cancel/ }).click();
  await expect(confirm).toBeHidden();
}

/** 打开弹窗（FaDialog 渲染 Element Plus 对话框）后用 Esc 关闭。 */
async function closeDialog(page: Page, title: string) {
  const dialog = page.locator(".el-dialog").filter({ hasText: title });
  await expect(dialog).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(dialog).toBeHidden();
}

test.describe("P7 评价流程页面与权限", () => {
  test.describe("01 完成情况录入", () => {
    test("被考核人：页面结构、状态提示与提交确认（不写库）", async ({ page, account }) => {
      test.skip(!hasDeptRole(account, "dept_head"), "仅被考核人身份");
      await openPage(page, "/#/review/self");
      const root = page.locator(".review-page.self-page");
      await ready(page, root);

      // 上下文栏（周期 + 部门 + 状态）与三方并行填报进度卡
      await expect(root.locator(".context-bar .context-select")).toHaveCount(2);
      const status = (await root.locator(".context-right .tag").innerText()).trim();
      await expect(root.locator(".progress-grid .stat-card")).toHaveCount(3);
      for (const title of ["财务指标填报", "团队管理指标填报", "业务/战略指标填报"]) {
        await expect(root.locator(".progress-grid .stat-card", { hasText: title })).toBeVisible();
      }

      // 9 列主表与佐证抽屉（只查看，不保存）
      const rows = root.locator(".table-card tbody tr");
      if (await rows.count()) {
        await expect(root.locator(".table-card thead th")).toHaveCount(9);
        await rows
          .first()
          .getByRole("button", { name: /查看佐证|上传附件\/编辑说明/ })
          .click();
        const drawer = page.locator(".el-drawer.open").filter({ hasText: "自评说明" });
        await expect(drawer).toBeVisible();
        await expect(drawer.getByText("自评说明")).toBeVisible();
        await page.keyboard.press("Escape");
        await expect(drawer).toBeHidden();
      } else {
        await expect(root.getByText("本部门本期没有可填报的指标")).toBeVisible();
      }

      // 被考核人页不应出现审批、校准、互评的写操作
      for (const name of [/初审通过/, /驳回退回乙方/, /提交校准/, /提交评价/]) {
        await expect(root.getByRole("button", { name })).toHaveCount(0);
      }

      const submit = root.getByRole("button", { name: "核对无误 · 提交初审" });
      if (status.includes("并行自评中") || status.includes("初审驳回")) {
        await expect(root.locator(".footer-bar")).toBeVisible();
        if (await submit.count()) {
          await submit.click();
          await cancelConfirm(page, "提交后将进入经营合约初审");
        }
      } else if (status.includes("已提交初审")) {
        await expect(root.locator(".footer-hint")).toContainText("当前仅可查看");
        await expect(submit).toHaveCount(0);
      } else if (status.includes("锁定态")) {
        await expect(root.locator(".banner-warn")).toContainText("本期考核尚未发起");
        await expect(submit).toHaveCount(0);
      } else {
        await expect(root.locator(".footer-hint")).toContainText("仅供查阅");
        await expect(submit).toHaveCount(0);
      }
    });

    test("代填与只读角色：页面可见但不能代替乙方提交初审", async ({ page, account }) => {
      test.skip(!inRoles(account, SELF_OTHER_ROLES), "仅代填 / 只读身份");
      await openPage(page, "/#/review/self");
      const root = page.locator(".review-page.self-page");
      await ready(page, root);

      await expect(root.locator(".progress-grid .stat-card")).toHaveCount(3);
      await expect(root.getByRole("button", { name: "核对无误 · 提交初审" })).toHaveCount(0);
      for (const name of [/初审通过/, /驳回退回乙方/, /提交校准/]) {
        await expect(root.getByRole("button", { name })).toHaveCount(0);
      }

      // 角色横幅只在自评进行中（含驳回重提）时出现
      const status = (await root.locator(".context-right .tag").innerText()).trim();
      test.skip(
        !(status.includes("并行自评中") || status.includes("初审驳回")),
        "当前周期非自评进行中"
      );
      if (hasDeptRole(account, "editor")) {
        await expect(root.locator(".banner")).toContainText("辅助编辑者");
      } else if (hasRole(account, "hrbp")) {
        await expect(root.locator(".banner")).toContainText("人力BP");
      } else if (hasRole(account, "finance")) {
        await expect(root.locator(".banner")).toContainText("财务角色");
      } else if (hasRole(account, "president_office_ops")) {
        await expect(root.locator(".footer-hint")).toContainText("提交初审由被考核人");
      } else {
        await expect(root.locator(".banner")).toContainText("只读角色");
        await expect(root.getByRole("button", { name: "参考数据合集" })).toHaveCount(0);
      }
    });
  });

  test.describe("02 经营合约初审", () => {
    test("运营 / COO / CEO：初审列表、AI 报告与决策栏（不写库）", async ({ page, account }) => {
      test.skip(!inRoles(account, INITIAL_ROLES), "仅运营 / COO / CEO 身份");
      const aiCalls: string[] = [];
      page.on("request", (request) => {
        if (new URL(request.url()).pathname.endsWith("/perf/evaluation/ai/review")) {
          aiCalls.push(request.postData() ?? "");
        }
      });
      await openPage(page, "/#/review/initial");
      const root = page.locator(".review-page.initial-page");
      await ready(page, root);

      // 顶部 3 张状态卡 + 左侧筛选
      await expect(root.locator(".top-summary-row .stats-grid > *")).toHaveCount(3);
      for (const title of ["待初审合约", "已初审待提交", "已驳回待修改"]) {
        await expect(root.locator(".top-summary-row .stats-grid")).toContainText(title);
      }
      await expect(root.locator(".left-filters .el-select")).toHaveCount(2);

      const cards = root.locator(".contract-card");
      if (!(await cards.count())) {
        await expect(root.getByText("当前筛选条件下暂无合约单据")).toBeVisible();
        await expect(root.getByText("请在左侧选择一份合约查看详情")).toBeVisible();
        return;
      }

      // 右侧常驻：AI 报告 + 11 列初审表 + 合计行 + 决策栏
      await expect(root.locator(".right-pane .ai-box")).toBeVisible();
      await expect(root.locator(".right-pane table thead th")).toHaveCount(11);
      await expect(root.locator(".right-pane tfoot")).toBeVisible();
      await expect(root.locator(".decision-bar")).toBeVisible();

      // 选中当前合约不重复请求 AI；切换合约才请求
      const before = aiCalls.length;
      await root.locator(".contract-card.selected").click();
      await page.waitForTimeout(1000);
      expect(aiCalls.length).toBe(before);
      if ((await cards.count()) > 1) {
        await cards.nth(1).click();
        await expect.poll(() => aiCalls.length, { timeout: 10_000 }).toBeGreaterThan(before);
      }

      // 「重新核查」强制重算并打开报告弹窗
      await root.getByRole("button", { name: "重新核查" }).click();
      await closeDialog(page, "评价规则审查");
      expect(JSON.parse(aiCalls.at(-1) ?? "{}").refresh).toBe(true);

      const status = (await root.locator(".right-head-title .tag").innerText()).trim();
      const approve = root.getByRole("button", { name: "初审通过 · 暂存待提交" });
      const reject = root.getByRole("button", { name: "驳回退回乙方" });
      if (status === "待初审") {
        await expect(approve).toBeVisible();
        await expect(reject).toBeVisible();
        // 通过前二次确认；只验证弹窗，不写库
        await approve.click();
        await cancelConfirm(page, "确认通过");
        // 驳回必须填写原因
        await reject.click();
        const dialog = page.locator(".el-dialog").filter({ hasText: "驳回退回乙方" });
        await expect(dialog).toBeVisible();
        await expect(dialog.getByRole("button", { name: "确认驳回" })).toBeDisabled();
        await dialog.getByRole("button", { name: "取消" }).click();
        await expect(dialog).toBeHidden();
        return;
      }
      await expect(approve).toHaveCount(0);
      await expect(reject).toHaveCount(0);
      if (status === "已初审待提交") {
        const actions = root.locator(".contract-card.selected .card-actions");
        if (await actions.count()) {
          await actions.getByRole("button", { name: "提交校准" }).click();
          await cancelConfirm(page, "提交至「经营合约校准」");
          // 进入修改态后取消，不保存
          await actions.getByRole("button", { name: "修改" }).click();
          await expect(root.locator(".edit-banner")).toBeVisible();
          await root.getByRole("button", { name: "取消修改" }).click();
          await expect(root.locator(".edit-banner")).toBeHidden();
        }
      } else if (status === "已提交校准") {
        await expect(root.locator(".decision-summary")).toContainText("已推送至「经营合约校准」");
      }
    });

    test("其余角色：初审页不可见", async ({ page, account }) => {
      test.skip(inRoles(account, INITIAL_ROLES), "运营 / COO / CEO 有初审菜单");
      await openPage(page, "/#/review/initial");
      await expectNotFound(page, "/#/review/initial");
    });
  });

  test.describe("03 经营合约校准", () => {
    test("EMT：校准列表、行内编辑与提交确认（不写库）", async ({ page, account }) => {
      test.skip(!hasRole(account, "emt"), "仅分管 EMT 身份");
      await openPage(page, "/#/review/score");
      const root = page.locator(".review-page.score-page");
      await ready(page, root);

      await expect(root.locator(".panel-head .muted").first()).toContainText(
        "行内填写「校准调分值」"
      );
      const list = root.locator(".panel").first();
      const rows = list.locator("tbody tr");
      if (!(await rows.count())) {
        await expect(root.getByText("当前没有可校准的部门")).toBeVisible();
        await expect(root.getByText("请选择左侧部门查看合约明细")).toBeVisible();
        return;
      }

      // 10 列主表：调分值与说明行内可编辑
      await expect(list.locator("thead th")).toHaveCount(10);
      const row = rows.first();
      await expect(row.locator(".delta-input")).toBeVisible();
      await expect(row.locator(".note-input")).toBeVisible();

      // 右侧完整合约与初评明细 + 初评/调分/校准后三格
      await row.getByRole("button", { name: "查看合约" }).click();
      const detail = root.locator(".detail-pane");
      await expect(detail).toContainText("完整合约与初评明细");
      await expect(detail.locator(".score-box")).toHaveCount(3);

      // 提交前二次确认；取消后不写库
      await row.getByRole("button", { name: "提交校准" }).click();
      await cancelConfirm(page, "的校准？提交后校准后总分同步至组织绩效汇总");
    });

    test("COO / CEO：校准结果只读", async ({ page, account }) => {
      test.skip(!inRoles(account, ["coo", "ceo"]), "仅 COO / CEO 身份");
      await openPage(page, "/#/review/score");
      const root = page.locator(".review-page.score-page");
      await ready(page, root);

      await expect(root.locator(".panel-head .muted").first()).toContainText("全量只读角色");
      await expect(root.locator(".delta-input")).toHaveCount(0);
      await expect(root.locator(".note-input")).toHaveCount(0);
      await expect(root.getByRole("button", { name: "提交校准" })).toHaveCount(0);
      await expect(root.getByRole("button", { name: "导出校准表" })).toBeVisible();

      const rows = root.locator(".panel").first().locator("tbody tr");
      if (await rows.count()) {
        await rows.first().getByRole("button", { name: "查看合约" }).click();
        await expect(root.locator(".detail-pane")).toContainText("完整合约与初评明细");
      } else {
        await expect(root.getByText("当前没有可校准的部门")).toBeVisible();
      }
    });

    test("其余角色：校准页不可见", async ({ page, account }) => {
      test.skip(inRoles(account, SCORE_ROLES), "EMT / COO / CEO 有校准菜单");
      await openPage(page, "/#/review/score");
      await expectNotFound(page, "/#/review/score");
    });
  });

  test.describe("04 述职情况汇总", () => {
    test("COO / CEO：述职台账只读与详情", async ({ page, account }) => {
      test.skip(!inRoles(account, PRESENTATION_ROLES), "仅 COO / CEO 身份");
      await openPage(page, "/#/review/presentation");
      const root = page.locator(".review-page.presentation-page");
      await ready(page, root);

      await expect(root.locator("h1")).toContainText("述职情况汇总");
      await expect(root.locator(".role-pill")).toContainText("全量只读");
      await expect(root.locator(".stats-grid > *")).toHaveCount(4);
      await expect(root.getByRole("button", { name: "导出只读台账" })).toBeVisible();
      await expect(root.getByRole("button", { name: /批量导入|录入述职记录/ })).toHaveCount(0);

      const rows = root.locator(".table-card tbody tr");
      if (await rows.count()) {
        // 12 列台账：原始分 + 去极值分 + 整体平均分
        await expect(root.locator(".table-card thead th")).toHaveCount(12);
        await expect(root.getByRole("button", { name: /^(编辑|录入|删除)$/ })).toHaveCount(0);
        await rows.first().getByRole("button", { name: "查看详情" }).click();
        await closeDialog(page, "述职得分详情");
      } else {
        await expect(root.getByText("当前筛选条件下暂无述职记录")).toBeVisible();
      }
      await expect(root.locator(".table-footer")).toContainText("条组织述职记录");
    });

    test("其余角色：述职页不可见", async ({ page, account }) => {
      test.skip(inRoles(account, PRESENTATION_ROLES), "COO / CEO 有述职菜单");
      await openPage(page, "/#/review/presentation");
      await expectNotFound(page, "/#/review/presentation");
    });
  });

  test.describe("05 组织绩效汇总", () => {
    test("COO / CEO：签批进度与签批弹窗（不写库）", async ({ page, account }) => {
      test.skip(!inRoles(account, SUMMARY_ROLES), "仅 COO / CEO 身份");
      const isCoo = hasRole(account, "coo");
      await openPage(page, "/#/review/summary");
      const root = page.locator(".review-page.summary-page");
      await ready(page, root);

      await expect(root.locator("h1")).toContainText("组织绩效汇总");
      await expect(root.locator(".role-pill")).toContainText(isCoo ? "COO" : "CEO");
      // COO ∥ CEO 并行签批进度条 + 4 张统计卡
      await expect(root.locator(".signoff-flow .sign-node")).toHaveCount(3);
      await expect(root.locator(".stats-grid > *")).toHaveCount(4);

      if (await root.locator("tbody tr").count()) {
        // 25 列分 4 个表头组
        await expect(root.locator("thead tr")).toHaveCount(2);
        await expect(root.locator("thead .col-row th")).toHaveCount(25);
      } else {
        await expect(root.getByText("当前周期尚无汇总结果")).toBeVisible();
      }

      if (await root.locator(".sign-node.archived").count()) {
        // 已归档：全表锁定，没有签批按钮与行内编辑
        await expect(root.locator(".sign-node.archived")).toContainText("已正式归档锁定");
        await expect(root.locator(".signoff-actions button")).toHaveCount(0);
        await expect(root.locator("tbody .cell-input")).toHaveCount(0);
        await expect(root.locator("tbody .cell-select")).toHaveCount(0);
        return;
      }

      const own = root.getByRole("button", { name: isCoo ? "COO 签批确认" : "CEO 签批确认" });
      if (!(await own.count())) return; // 本角色已签批，或本期没有已评价部门
      await expect(
        root.getByRole("button", { name: isCoo ? "CEO 签批确认" : "COO 签批确认" })
      ).toHaveCount(0);
      // 只验证签批弹窗，不签批
      await own.click();
      const dialog = page
        .locator(".el-dialog")
        .filter({ hasText: isCoo ? "COO 签批" : "CEO 签批" });
      await expect(dialog).toBeVisible();
      await expect(dialog.locator(".sign-desc")).toContainText(
        isCoo ? "提交 COO 签批通过" : "提交 CEO 签批通过"
      );
      await dialog.getByRole("button", { name: "取消" }).click();
      await expect(dialog).toBeHidden();
    });

    test("其余角色：汇总页不可见", async ({ page, account }) => {
      test.skip(inRoles(account, SUMMARY_ROLES), "COO / CEO 有汇总菜单");
      await openPage(page, "/#/review/summary");
      await expectNotFound(page, "/#/review/summary");
    });
  });

  test.describe("06 跨部门互评", () => {
    test("被考核人 / COO / CEO：互评任务、结果与详情（不写库）", async ({ page, account }) => {
      test.skip(
        !(hasDeptRole(account, "dept_head") || inRoles(account, CROSS_ROLES)),
        "仅被考核人 / COO / CEO 身份"
      );
      await openPage(page, "/#/review/cross");
      const root = page.locator(".review-page.cross-page");
      await ready(page, root);

      await expect(root.getByText("403 · 当前角色无权访问")).toHaveCount(0);
      await expect(root.locator(".el-tabs__item", { hasText: "互评任务" })).toBeVisible();
      await expect(root.locator(".el-tabs__item", { hasText: "互评结果" })).toBeVisible();
      // 没有任务但有结果时默认停在「互评结果」，先切回任务页再断言
      await root.locator(".el-tabs__item", { hasText: "互评任务" }).click();

      const statusTag = (await root.locator(".fa-search-bar .el-tag").innerText()).trim();
      if (statusTag.includes("本期已开启")) {
        await expect(root.locator(".stats-grid > *")).toHaveCount(4);
        const target = root.locator(".target-card").first();
        if (await target.count()) {
          await target.getByRole("button", { name: /去评价|查看我的评价/ }).click();
          const dialog = page.locator(".el-dialog").filter({ hasText: "评价 · " });
          await expect(dialog).toBeVisible();
          const submit = dialog.getByRole("button", { name: "提交评价" });
          if (await submit.count()) {
            // 填分只在本地表单，取消确认后不写库
            const inputs = dialog.locator(".score-row input");
            for (let index = 0; index < (await inputs.count()); index += 1) {
              await inputs.nth(index).fill("80");
            }
            await submit.click();
            await cancelConfirm(page, "提交后本期不可修改");
          }
          await page.keyboard.press("Escape");
          await expect(dialog).toBeHidden();
        } else {
          await expect(root.getByText("当前身份本期没有互评任务")).toBeVisible();
        }
      } else {
        await expect(root.getByText("本期未开启跨部门互评，暂未下发评价任务。")).toBeVisible();
      }

      await root.locator(".el-tabs__item", { hasText: "互评结果" }).click();
      const resultRows = root.locator(".el-table__body-wrapper tbody tr");
      if (await resultRows.count()) {
        await resultRows.first().getByRole("button", { name: "详情" }).click();
        await closeDialog(page, "互评结果 · ");
      } else {
        await expect(root.getByText("暂无互评结果")).toBeVisible();
      }
    });

    test("其余角色：互评页不可见", async ({ page, account }) => {
      test.skip(
        hasDeptRole(account, "dept_head") || inRoles(account, CROSS_ROLES),
        "被考核人 / COO / CEO 有互评菜单"
      );
      await openPage(page, "/#/review/cross");
      await expectNotFound(page, "/#/review/cross");
    });
  });
});
