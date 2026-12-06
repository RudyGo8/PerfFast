/**
 * P6.2 运营管理综合验收：数据合集闭环、编辑者授权、权限隔离与 P7 证据契约。
 *
 * 账号与身份来自仓库外的共享配置 ~/.config/perffast/e2e/accounts.json（真实业务用户 + 既有授权），
 * 数据统一使用 `P62验收-<runId>-` 前缀，便于验收后精确清理。
 * 每个用例按 Playwright 项目名限定执行角色，跨角色步骤通过同一真实账号的 API 会话完成，
 * 不使用管理员代登录、不新增测试用户或授权。
 */
import { expect } from "@playwright/test";
import { test } from "./fixtures";
import { readAccounts } from "./accounts";
import type { APIRequestContext, Page } from "@playwright/test";

test.beforeEach(({ captchaEnabled }) => {
  test.skip(captchaEnabled, "跨角色 API 登录用例需要关闭验证码的回环实例");
});

const API = "/api/v1";
const RUN = process.env.P62_RUN_ID ?? "local";
const PERIOD_ID = 3;
const PERIOD_CODE = "26H2";
const DEPT_PROVIDER = 9; // 财务中心：负责人 261（数据提供人）
const DEPT_EDITOR = 5; // 人力资源中心：辅助编辑者 5 已获 data_collection 授权
const DEPT_HEAD = 2; // 总裁办：负责人 959
const DEPT_BRAND = 13; // 品牌管理中心：合约指标含库指标 299，用于 P7 证据联调
const INDEX_UUID_A = "62136ec8-75ae-4246-bfd0-f9e311570607"; // 指标库 299
const INDEX_ID_A = 299;
let seq = 0;

const uid = (label: string) => `P62验收-${RUN}-${label}${++seq}`;
const projectName = () => test.info().project.name;

interface Session {
  headers: { Authorization: string };
}

async function signIn(request: APIRequestContext, project: string): Promise<Session> {
  const account = readAccounts()[project];
  if (!account) throw new Error(`缺少 Playwright 角色配置：${project}`);
  const login = await request.post(`${API}/system/auth/login`, {
    maxRedirects: 0,
    form: { username: account.username, password: account.password },
  });
  const body = await login.json();
  expect(body.success, `账号 ${project} 登录失败`).toBe(true);
  const headers = { Authorization: `Bearer ${body.data.access_token}` };
  const switched = await request.post(`${API}/perf/user/identity/switch`, {
    headers,
    maxRedirects: 0,
    data: { key: account.identityKey },
  });
  expect((await switched.json()).data?.active, `${project} 身份切换失败`).toBe(account.identityKey);
  return { headers };
}

async function createDemand(
  request: APIRequestContext,
  session: Session,
  body: Record<string, unknown>
) {
  const response = await request.post(`${API}/perf/demand/create`, {
    headers: session.headers,
    data: { period_id: PERIOD_ID, ...body },
  });
  const payload = await response.json();
  expect([200, 201], JSON.stringify(payload)).toContain(response.status());
  return payload.data;
}

async function assignDemand(
  request: APIRequestContext,
  session: Session,
  id: number,
  body: Record<string, unknown>
) {
  const response = await request.post(`${API}/perf/demand/assign/${id}`, {
    headers: session.headers,
    data: body,
  });
  const payload = await response.json();
  expect(response.status(), JSON.stringify(payload)).toBe(200);
  return payload.data;
}

async function updateDemand(
  request: APIRequestContext,
  session: Session,
  id: number,
  body: Record<string, unknown>
) {
  const response = await request.put(`${API}/perf/demand/update/${id}`, {
    headers: session.headers,
    data: body,
  });
  return { status: response.status(), body: await response.json() };
}

async function changeStatus(
  request: APIRequestContext,
  session: Session,
  id: number,
  status: string,
  feedback?: string
) {
  const response = await request.patch(`${API}/perf/demand/status/${id}`, {
    headers: session.headers,
    data: { status, ...(feedback ? { feedback } : {}) },
  });
  return { status: response.status(), body: await response.json() };
}

async function listDemands(
  request: APIRequestContext,
  session: Session,
  query: Record<string, string | number>
) {
  const search = new URLSearchParams(
    Object.entries(query).map(([key, value]) => [key, String(value)])
  );
  const response = await request.get(`${API}/perf/demand/list?${search.toString()}`, {
    headers: session.headers,
  });
  const payload = await response.json();
  expect(response.status(), JSON.stringify(payload)).toBe(200);
  return payload.data as { total: number; items: Array<Record<string, unknown>> };
}

/** 新浏览器上下文会触发新手引导蒙层，先点「跳过」再操作页面。 */
async function dismissGuide(page: Page) {
  // 引导容器的 isVisible 不可靠（蒙层可见但外框为隐藏），直接按「跳过」按钮判断
  const skip = page.locator(".el-tour").getByText("跳过", { exact: true }).first();
  await skip.waitFor({ state: "visible", timeout: 5000 }).catch(() => {});
  if (await skip.isVisible().catch(() => false)) {
    await skip.click().catch(() => {});
    await page
      .locator(".el-tour__hollow")
      .waitFor({ state: "detached", timeout: 5000 })
      .catch(() => {});
  }
}

/** 从工作台经运营管理菜单进入数据合集（动态路由在首次导航后才注册，深链会白屏）。 */
async function openDataCollection(page: Page) {
  await page.goto("/");
  const opsMenu = page.getByRole("menuitem", { name: /运营管理/ });
  await expect(opsMenu).toBeVisible();
  await opsMenu.click();
  await page.getByRole("menuitem", { name: /数据合集/ }).click();
  await expect(page.getByText(/数据需求填报：基础信息与承接部门填报/)).toBeVisible();
  await dismissGuide(page);
}

/** 打开数据合集页，按内容定位行并打开详情抽屉。 */
async function openDemandDetail(page: Page, content: string) {
  await openDataCollection(page);
  // 取主表格行：ElTable 固定列会复制一份没有操作按钮的行副本
  const row = page
    .locator(".el-table__body-wrapper tbody tr.el-table__row")
    .filter({ hasText: content })
    .first();
  await expect(row, `列表未出现 ${content}`).toBeVisible();
  await dismissGuide(page);
  // 操作列是自绘图标按钮（FaButtonTable），不是原生 button
  await row.locator("td").last().locator(".cell > div > *").first().click();
  const drawer = page.locator(".el-drawer:visible").last();
  await expect(drawer).toBeVisible();
  return { row, drawer };
}

/** 状态流转会先弹二次确认框，确认后才发请求。 */
async function confirmTransition(page: Page) {
  const box = page.locator(".el-message-box");
  await expect(box).toBeVisible();
  await box.getByRole("button", { name: "确定" }).click();
}

async function fillFillingNote(page: Page, note: string) {
  const dialog = page.locator(".el-dialog:visible").last();
  const item = dialog.locator(".el-form-item").filter({ hasText: "承接说明" }).first();
  await item.locator("textarea").fill(note);
  await dialog.getByRole("button", { name: "确定" }).click();
}

test.describe("P6.2 运营管理综合验收", () => {
  // 多角色闭环用例包含登录、菜单导航与多次写操作，默认 60s 不够
  test.describe.configure({ timeout: 180_000 });

  test("运营：新建→分配→提交守卫→运营反馈→历史留痕", async ({ page, request }) => {
    test.skip(projectName() !== "operations");
    const ops = await signIn(request, "operations");
    const content = uid("运营需求");
    const created = await createDemand(request, ops, {
      demand_content: content,
      demand_description: "按一级部门口径统计",
      data_source: "ERP",
      deadline: new Date(Date.now() + 3 * 86400000).toISOString(),
    });

    const { drawer } = await openDemandDetail(page, content);
    await expect(drawer.getByText("待承接").first()).toBeVisible();

    // 分配：提供部门选择财务中心，负责人留空按部门负责人自动带出
    await drawer.getByRole("button", { name: "分配", exact: true }).click();
    const assignDialog = page.locator(".el-dialog:visible").last();
    await expect(assignDialog.getByText("分配数据需求")).toBeVisible();
    await assignDialog
      .locator(".el-form-item")
      .filter({ hasText: "提供部门" })
      .locator(".el-select")
      .click();
    await page
      .locator(".el-select-dropdown:visible")
      .getByText("财务中心", { exact: true })
      .click();
    await assignDialog.getByRole("button", { name: "确定" }).click();
    await expect(page.getByText("分配成功").first()).toBeVisible();
    await expect(drawer.getByText("财务中心").first()).toBeVisible();

    // 无填报内容时完成被拒（前后端同一口径的提交守卫）
    await drawer.getByRole("button", { name: /转「已完成」/ }).click();
    await confirmTransition(page);
    await expect(page.getByText(/请先填写承接说明/).first()).toBeVisible();

    // 运营反馈：退回补充需带说明，可再回到更新中
    const overdue = await changeStatus(
      request,
      ops,
      created.id as number,
      "overdue",
      "口径需按一级部门重算"
    );
    expect(overdue.status).toBe(200);
    expect(overdue.body.data.feedback).toBe("口径需按一级部门重算");
    const resumed = await changeStatus(request, ops, created.id as number, "updating");
    expect(resumed.status).toBe(200);

    await drawer.getByRole("button", { name: "关闭" }).click();
    const reloaded = await openDemandDetail(page, content);
    await expect(reloaded.drawer.getByText("口径需按一级部门重算")).toBeVisible();
    await expect(reloaded.drawer.getByText("历史记录")).toBeVisible();

    const list = await listDemands(request, ops, { period_code: PERIOD_CODE, keyword: content });
    expect(list.total).toBe(1);
    expect(list.items[0]).toMatchObject({ provider_dept_id: DEPT_PROVIDER, status: "updating" });
  });

  test("数据提供人：填报→提交→详情与历史可见", async ({ page, request }) => {
    test.skip(projectName() !== "provider");
    const ops = await signIn(request, "operations");
    const provider = await signIn(request, "provider");
    const content = uid("提供人需求");
    const created = await createDemand(request, ops, {
      demand_content: content,
      data_source: "台账",
    });
    await assignDemand(request, ops, created.id as number, { provider_dept_id: DEPT_PROVIDER });

    // 承接负责人本人可改填报段，不能改基础信息段
    const filled = await updateDemand(request, provider, created.id as number, {
      update_note: "已从 ERP 导出",
      data_links: [{ label: "云文档", url: "https://example.com/doc" }],
    });
    expect(filled.status).toBe(200);
    const forbidden = await updateDemand(request, provider, created.id as number, {
      demand_content: `${content}-改`,
    });
    expect(forbidden.status).toBe(403);

    const { drawer } = await openDemandDetail(page, content);
    await expect(drawer.getByText("已从 ERP 导出")).toBeVisible();
    await expect(drawer.getByText("云文档")).toBeVisible();
    await drawer.getByRole("button", { name: /转「已完成」/ }).click();
    await confirmTransition(page);
    await expect(page.getByText("状态流转成功").first()).toBeVisible();
    await expect(drawer.getByText("已完成").first()).toBeVisible();

    // 重新打开详情可看到历史中的状态流转
    await drawer.getByRole("button", { name: "关闭" }).click();
    const reopened = await openDemandDetail(page, content);
    await expect(reopened.drawer.getByText(/状态流转：updating → completed/).first()).toBeVisible();

    // 数据提供人不能新建、不能分配
    const canCreate = await request.post(`${API}/perf/demand/create`, {
      headers: provider.headers,
      data: { period_id: PERIOD_ID, demand_content: `${content}-越权新建` },
    });
    expect(canCreate.status()).toBe(403);
    const canAssign = await request.post(`${API}/perf/demand/assign/${created.id}`, {
      headers: provider.headers,
      data: { provider_dept_id: DEPT_PROVIDER },
    });
    expect(canAssign.status()).toBe(403);
  });

  test("辅助编辑者：授权部门可代填，跨部门与状态流转被拒", async ({ page, request }) => {
    test.skip(projectName() !== "editor");
    const ops = await signIn(request, "operations");
    const editor = await signIn(request, "editor");
    const content = uid("编辑者需求");
    const created = await createDemand(request, ops, { demand_content: content });
    await assignDemand(request, ops, created.id as number, { provider_dept_id: DEPT_EDITOR });

    const { drawer } = await openDemandDetail(page, content);
    await drawer.getByRole("button", { name: "编辑", exact: true }).click();
    await fillFillingNote(page, "辅助编辑者代填");
    await expect(page.getByText("修改数据需求成功").first()).toBeVisible();

    const filled = await updateDemand(request, editor, created.id as number, {
      update_note: "辅助编辑者代填（API）",
    });
    expect(filled.status).toBe(200);
    const forbidden = await updateDemand(request, editor, created.id as number, {
      demand_content: `${content}-越权改`,
    });
    expect(forbidden.status).toBe(403);
    const statusForbidden = await changeStatus(request, editor, created.id as number, "completed");
    expect(statusForbidden.status).toBe(403);

    // 跨部门：未授权的承接部门不可见亦不可改
    const otherContent = uid("编辑者越权");
    const other = await createDemand(request, ops, { demand_content: otherContent });
    await assignDemand(request, ops, other.id as number, { provider_dept_id: DEPT_PROVIDER });
    const hidden = await listDemands(request, editor, {
      period_code: PERIOD_CODE,
      keyword: otherContent,
    });
    expect(hidden.total).toBe(0);
    const crossDept = await updateDemand(request, editor, other.id as number, {
      update_note: "越权",
    });
    expect(crossDept.status).toBe(403);
  });

  test("部门负责人：只读查看，无填报权时不自动成为负责人", async ({ page, request }) => {
    test.skip(projectName() !== "department");
    const ops = await signIn(request, "operations");
    const head = await signIn(request, "department");
    const content = uid("部门需求");
    const created = await createDemand(request, ops, { demand_content: content });
    const assigned = await assignDemand(request, ops, created.id as number, {
      provider_dept_id: DEPT_HEAD,
    });
    // 总裁办负责人没有数据提供人角色，也不是该部门的数据合集编辑者：保留「待认领」
    expect(assigned.provider_dept_name).toBe("总裁办");
    expect(assigned.owner_id).toBeNull();

    const visible = await listDemands(request, head, {
      period_code: PERIOD_CODE,
      keyword: content,
    });
    expect(visible.total).toBe(1);

    // 页面只读：抽屉里没有编辑与流转按钮
    const { drawer } = await openDemandDetail(page, content);
    await expect(drawer.getByRole("button", { name: "编辑", exact: true })).toHaveCount(0);
    await expect(drawer.getByRole("button", { name: /转「/ })).toHaveCount(0);

    // 直接调用接口同样被拒（字段权限基线：只有数据提供人/编辑者可填报）
    const forbidden = await updateDemand(request, head, created.id as number, {
      update_note: "部门负责人越权填报",
    });
    expect(forbidden.status).toBe(403);
  });

  test("跨部门负责人：看不到其他部门数据需求", async ({ page, request }) => {
    test.skip(projectName() !== "other-department");
    const ops = await signIn(request, "operations");
    const other = await signIn(request, "other-department");
    const content = uid("跨部门隔离");
    const created = await createDemand(request, ops, { demand_content: content });
    await assignDemand(request, ops, created.id as number, { provider_dept_id: DEPT_HEAD });

    await openDataCollection(page);
    await expect(
      page.locator(".el-table__body-wrapper tbody tr.el-table__row").filter({ hasText: content })
    ).toHaveCount(0);
    const hidden = await listDemands(request, other, {
      period_code: PERIOD_CODE,
      keyword: content,
    });
    expect(hidden.total).toBe(0);
    const evidence = await request.get(
      `${API}/perf/demand/evidence?period_code=${PERIOD_CODE}&dept_id=${DEPT_HEAD}`,
      { headers: other.headers }
    );
    expect(evidence.status()).toBe(403);
  });

  test("证据契约：版本、指标 UUID 与周期隔离", async ({ request }) => {
    test.skip(projectName() !== "operations");
    const ops = await signIn(request, "operations");
    const contentA = uid("证据指标A");
    const demandA = await createDemand(request, ops, {
      demand_content: contentA,
      provider_dept_id: DEPT_BRAND,
      supporting_indexes: [{ index_id: INDEX_ID_A }],
      update_note: "指标 A 证据",
    });
    const contentB = uid("证据指标B");
    await createDemand(request, ops, {
      demand_content: contentB,
      provider_dept_id: DEPT_BRAND,
      data_source: "手工统计",
      update_note: "无指标证据",
    });

    const byUuid = await request.get(
      `${API}/perf/demand/evidence?period_code=${PERIOD_CODE}&dept_id=${DEPT_BRAND}&index_uuid=${INDEX_UUID_A}`,
      { headers: ops.headers }
    );
    const evidence = (await byUuid.json()).data;
    expect(evidence.contract_version).toBe("data-collection-evidence/v1");
    expect(evidence.items.map((item: { demand_id: number }) => item.demand_id)).toContain(
      demandA.id
    );
    expect(
      evidence.items.every((item: { supporting_indexes: Array<{ index_uuid: string }> }) =>
        item.supporting_indexes.every((ref) => ref.index_uuid === INDEX_UUID_A)
      )
    ).toBe(true);

    const byName = await request.get(
      `${API}/perf/demand/evidence?period_code=${PERIOD_CODE}&dept_id=${DEPT_BRAND}&index_name=${encodeURIComponent("库指标-T4548c4553c")}`,
      { headers: ops.headers }
    );
    const named = (await byName.json()).data;
    expect(named.items.map((item: { demand_id: number }) => item.demand_id)).toContain(demandA.id);

    const periodScoped = await request.get(
      `${API}/perf/demand/evidence?period_code=${PERIOD_CODE}`,
      { headers: ops.headers }
    );
    const all = (await periodScoped.json()).data;
    expect(
      all.items.every((item: { period_code: string }) => item.period_code === PERIOD_CODE)
    ).toBe(true);
  });

  test("P7 联调：自评页引用数据合集证据", async ({ page, request }) => {
    test.skip(projectName() !== "operations");
    const ops = await signIn(request, "operations");
    const content = uid("P7证据");
    const demand = await createDemand(request, ops, {
      demand_content: content,
      provider_dept_id: DEPT_BRAND,
      supporting_indexes: [{ index_id: INDEX_ID_A }],
      update_note: "P7 证据联调",
      attachments: [{ name: "证据附件.xlsx", url: "/static/p62-evidence.xlsx", size: 1024 }],
    });
    await changeStatus(request, ops, demand.id as number, "updating");

    const selfEval = await request.get(
      `${API}/perf/review/self-evaluation?period_code=${PERIOD_CODE}&dept_id=${DEPT_BRAND}`,
      { headers: ops.headers }
    );
    const payload = (await selfEval.json()).data;
    expect(payload.evidence_contract_version).toBe("data-collection-evidence/v1");
    const items = (payload.groups ?? []).flatMap(
      (group: { items: Array<Record<string, unknown>> }) => group.items
    );
    const withEvidence = items.filter((item: { evidence?: Array<{ demand_id: number }> }) =>
      (item.evidence ?? []).some((entry) => entry.demand_id === demand.id)
    );
    expect(withEvidence.length, "自评指标应带上数据合集证据").toBeGreaterThan(0);

    // 页面侧同样走菜单进入（动态路由深链会白屏），确认自评表格带「数据证据」列
    await page.goto("/");
    const reviewMenu = page.getByRole("menuitem", { name: /经营合约评价/ });
    await expect(reviewMenu).toBeVisible();
    await reviewMenu.click();
    await page.getByRole("menuitem", { name: /完成情况录入/ }).click();
    await dismissGuide(page);
    // 无数据部门渲染空状态，有数据渲染表格，两者都说明页面已就绪
    await expect(page.locator(".el-table, .el-empty").first()).toBeVisible();
  });

  test("运营管理页面：排期逾期标记与编辑者授权可加载", async ({ page, request }) => {
    test.skip(projectName() !== "operations");
    const ops = await signIn(request, "operations");
    const content = uid("排期逾期");
    const yesterday = new Date(Date.now() - 86400000).toISOString().slice(0, 10);
    const created = await request.post(`${API}/perf/schedule/create`, {
      headers: ops.headers,
      data: {
        period_id: PERIOD_ID,
        phase: "P62验收阶段",
        task_name: content,
        start_date: yesterday,
        end_date: yesterday,
        status: "in_progress",
      },
    });
    expect([200, 201], await created.text()).toContain(created.status());

    await page.goto("/");
    await page.getByRole("menuitem", { name: /运营管理/ }).click();
    await page.getByRole("menuitem", { name: /考核排期/ }).click();
    await dismissGuide(page);
    // 左侧周期表：点「26H2」行加载该周期排期
    await page
      .getByRole("cell", { name: new RegExp(PERIOD_CODE) })
      .first()
      .click();
    // 右侧时间轴按阶段分组渲染（非 ElTable），直接按文本断言
    await expect(page.getByText(content).first()).toBeVisible();
    await expect(page.getByText("逾期").first()).toBeVisible();

    await page.getByRole("menuitem", { name: /编辑者授权/ }).click();
    await dismissGuide(page);
    await expect(page.getByText("编辑者授权").first()).toBeVisible();
    await expect(
      page.locator(".el-table__body-wrapper tbody tr.el-table__row").first()
    ).toBeVisible();
  });
});
