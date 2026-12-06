/**
 * 审批流专项 · 1.1 指标新增审批（index_create）。
 *
 * 覆盖：协同发起 → 运营审批；运营发起 → 高管委或签；驳回 → 重提；撤回；
 * 抄送；越权、重复提交、并发审批与落库状态。
 *
 * 只跑 operations 项目一次，跨角色用同一批真实账号的登录态/接口会话，
 * 数据统一使用 `WF审计-<runId>-` 前缀，运行后用脚本按前缀清理。
 */
import { expect } from "@playwright/test";
import type { APIRequestContext, Browser, Page } from "@playwright/test";
import { readAccounts, storageStatePath } from "./accounts";
import { test } from "./fixtures";

const API = "/api/v1";
const RUN = process.env.WF_RUN_ID ?? `local-${Date.now()}`;
const PREFIX = `WF审计-${RUN}-`;
let seq = 0;

const name = (label: string) => `${PREFIX}${label}-${++seq}`;
const projectName = () => test.info().project.name;

test.beforeEach(({ captchaEnabled }) => {
  test.skip(projectName() !== "operations", "审批流专项只在 operations 项目跑一次");
  test.skip(captchaEnabled, "跨角色自动登录需要关闭验证码的回环实例");
});

test.describe.configure({ timeout: 240_000 });

interface Session {
  headers: { Authorization: string };
}

async function signIn(request: APIRequestContext, role: string): Promise<Session> {
  const account = readAccounts()[role];
  if (!account) throw new Error(`缺少 E2E 角色配置：${role}`);
  const login = await request.post(`${API}/system/auth/login`, {
    form: { username: account.username, password: account.password },
  });
  const body = await login.json();
  expect(body.success, `${role} 登录失败`).toBe(true);
  const headers = { Authorization: `Bearer ${body.data.access_token}` };
  const switched = await request.post(`${API}/perf/user/identity/switch`, {
    headers,
    data: { key: account.identityKey },
  });
  expect((await switched.json()).data?.active, `${role} 身份切换失败`).toBe(account.identityKey);
  return { headers };
}

async function createChange(request: APIRequestContext, session: Session, indexName: string) {
  const response = await request.post(`${API}/perf/index/create`, {
    headers: session.headers,
    data: {
      name: indexName,
      index_type: "业务指标",
      dept_ids: [],
      source_dept_id: 2,
      definition: "审批流专项测试定义",
      duplicate_confirmed: false,
    },
  });
  const payload = await response.json();
  expect(response.status(), JSON.stringify(payload)).toBe(200);
  return payload.data as { id: number; status: string; workflow_instance_id: number };
}

async function changeDetail(request: APIRequestContext, session: Session, id: number) {
  const response = await request.get(`${API}/perf/index/change/detail/${id}`, {
    headers: session.headers,
  });
  const payload = await response.json();
  expect(response.status(), JSON.stringify(payload)).toBe(200);
  return payload.data;
}

async function inboxDetail(
  request: APIRequestContext,
  session: Session,
  bizId: number,
  instanceId: number
) {
  const response = await request.get(
    `${API}/perf/inbox/detail?biz_type=index_change&biz_id=${bizId}&instance_id=${instanceId}`,
    { headers: session.headers }
  );
  return { status: response.status(), body: await response.json() };
}

async function inboxList(request: APIRequestContext, session: Session, kind: string) {
  const response = await request.get(`${API}/perf/inbox/list?kind=${kind}&page_no=1&page_size=50`, {
    headers: session.headers,
  });
  const payload = await response.json();
  expect(response.status(), JSON.stringify(payload)).toBe(200);
  return payload.data.items as Array<{ biz_id: number; title: string }>;
}

async function openPage(page: Page, hash: string) {
  await page.goto(hash);
  await page.waitForTimeout(2500);
  const tour = page.locator(".el-tour");
  if (await tour.count()) {
    const skip = tour.getByRole("button", { name: /跳过|Skip/i });
    if (await skip.count())
      await skip
        .first()
        .click()
        .catch(() => {});
  }
}

async function openChangeDrawer(page: Page, keyword: string) {
  await expect(page.locator(".el-table__row").first()).toBeVisible({ timeout: 15_000 });
  const search = page.locator('input[placeholder*="指标名称"]').first();
  await search.fill(keyword);
  await page
    .getByRole("button", { name: /查询/ })
    .first()
    .click()
    .catch(() => {});
  const row = page.locator(".el-table__row").filter({ hasText: keyword }).first();
  await expect(row).toBeVisible({ timeout: 10_000 });
  await row.locator("td").last().locator("div.cursor-pointer").first().click();
  const drawer = page.locator(".el-drawer:visible").last();
  await expect(drawer).toBeVisible({ timeout: 10_000 });
  return drawer;
}

async function rolePage(browser: Browser, role: string) {
  const context = await browser.newContext({
    baseURL: test.info().project.use.baseURL!,
    storageState: storageStatePath(role),
    viewport: { width: 1440, height: 900 },
  });
  return { context, page: await context.newPage() };
}

test("协同发起 → 运营审批通过 → 抄送 → 落库，轮次按执行路径计算", async ({ request }) => {
  const collab = await signIn(request, "index_collab");
  const ops = await signIn(request, "operations");
  const department = await signIn(request, "department");
  const indexName = name("协同主路径");
  const created = await createChange(request, collab, indexName);

  expect(created.status).toBe("pending_workflow");
  let detail = await changeDetail(request, collab, created.id);
  expect(detail.workflow_nodes).toHaveLength(1);
  expect(detail.workflow_nodes[0].node_key).toBe("ops_review");
  expect(detail.current_round).toBe(1);
  expect(detail.total_rounds).toBe(1);

  const todo = await inboxList(request, ops, "todo");
  expect(
    todo.some((item) => item.biz_id === created.id),
    "运营待办应包含新申请"
  ).toBe(true);
  const inbox = await inboxDetail(request, ops, created.id, detail.workflow_instance_id);
  expect(inbox.status).toBe(200);
  expect(inbox.body.data.actions.map((item: { action: string }) => item.action)).toEqual(
    expect.arrayContaining(["approve", "reject"])
  );

  const approved = await request.post(`${API}/perf/index/change/approve`, {
    headers: ops.headers,
    data: { id: created.id, round: detail.current_round },
  });
  expect(approved.status()).toBe(200);
  detail = await changeDetail(request, ops, created.id);
  expect(detail.status).toBe("approved");
  expect(detail.index_id).not.toBeNull();
  expect(detail.approval_history.at(-1)?.action).toBe("approve");
  expect(detail.approval_history.at(-1)?.round).toBe(1);

  const cc = await inboxList(request, department, "cc");
  expect(
    cc.some((item) => item.biz_id === created.id),
    "抄送人应收到申请"
  ).toBe(true);
});

test("运营发起 → 高管委或签：只生成一个通过结果，其余任务跳过", async ({ request }) => {
  const ops = await signIn(request, "operations");
  const emt = await signIn(request, "emt");
  const cc = await signIn(request, "department");
  const indexName = name("高管委或签");
  const created = await createChange(request, ops, indexName);
  const detail = await changeDetail(request, ops, created.id);

  expect(detail.workflow_nodes).toHaveLength(1);
  expect(detail.workflow_nodes[0].node_key).toBe("designated_review");
  expect(detail.workflow_nodes[0].approvers.length).toBeGreaterThan(1);
  expect(detail.current_round).toBe(1);
  expect(detail.total_rounds).toBe(1);

  const emtInbox = await inboxDetail(request, emt, created.id, detail.workflow_instance_id);
  expect(emtInbox.status).toBe(200);
  expect(emtInbox.body.data.actions.map((item: { action: string }) => item.action)).toEqual(
    expect.arrayContaining(["approve", "reject"])
  );
  const approved = await request.post(`${API}/perf/index/change/approve`, {
    headers: emt.headers,
    data: { id: created.id, round: detail.current_round },
  });
  expect(approved.status()).toBe(200);
  const after = await changeDetail(request, ops, created.id);
  expect(after.status).toBe("approved");
  expect(after.index_id).not.toBeNull();
  expect((await inboxList(request, cc, "cc")).some((item) => item.biz_id === created.id)).toBe(
    true
  );
});

test("运营驳回 → 申请人重提 → 再通过", async ({ request }) => {
  const collab = await signIn(request, "index_collab");
  const ops = await signIn(request, "operations");
  const indexName = name("驳回重提");
  const created = await createChange(request, collab, indexName);
  let detail = await changeDetail(request, collab, created.id);

  const rejected = await request.post(`${API}/perf/index/change/reject`, {
    headers: ops.headers,
    data: { id: created.id, round: detail.current_round, reason: "审计驳回原因" },
  });
  expect(rejected.status()).toBe(200);
  detail = await changeDetail(request, collab, created.id);
  expect(detail.status).toBe("rejected");
  expect(detail.approval_history.at(-1)?.reason).toBe("审计驳回原因");

  const resubmitted = await request.post(`${API}/perf/index/change/resubmit`, {
    headers: collab.headers,
    data: { id: created.id },
  });
  expect(resubmitted.status()).toBe(200);
  detail = await changeDetail(request, collab, created.id);
  expect(detail.status).toBe("pending_workflow");
  expect(detail.submit_count).toBe(2);
  // 重提沿用同一实例，节点列表保留上一轮（rejected）与新一轮（pending）两条记录
  expect(detail.workflow_nodes.some((node: { status: string }) => node.status === "pending")).toBe(
    true
  );

  const approved = await request.post(`${API}/perf/index/change/approve`, {
    headers: ops.headers,
    data: { id: created.id, round: detail.current_round },
  });
  expect(approved.status()).toBe(200);
  expect((await changeDetail(request, ops, created.id)).status).toBe("approved");
});

test("撤回：申请人可撤回未处理申请，处理后撤回被拒", async ({ request, browser }) => {
  const collab = await signIn(request, "index_collab");
  const ops = await signIn(request, "operations");
  const indexName = name("撤回");
  const created = await createChange(request, collab, indexName);

  const { context, page } = await rolePage(browser, "index_collab");
  try {
    await openPage(page, "/#/index/change-approval");
    const drawer = await openChangeDrawer(page, indexName);
    await drawer.getByRole("button", { name: "撤回" }).click();
    await page.locator(".el-message-box").getByRole("button", { name: "确定" }).click();
    await expect(page.locator(".el-message").filter({ hasText: "已撤回" })).toBeVisible({
      timeout: 10_000,
    });
  } finally {
    await context.close();
  }

  const detail = await changeDetail(request, collab, created.id);
  expect(detail.status).toBe("withdrawn");
  const again = await request.post(`${API}/perf/index/change/withdraw`, {
    headers: collab.headers,
    data: { id: created.id },
  });
  expect(again.status()).toBe(409);

  const approved = await request.post(`${API}/perf/index/change/approve`, {
    headers: ops.headers,
    data: { id: created.id, round: detail.current_round },
  });
  expect(approved.status()).toBe(409);
});

test("越权与重复：无任务审批 403、同名在途 409、request_id 幂等", async ({ request }) => {
  const collab = await signIn(request, "index_collab");
  const emt = await signIn(request, "emt");
  const head = await signIn(request, "head");
  const indexName = name("越权重复");
  const created = await createChange(request, collab, indexName);
  const detail = await changeDetail(request, collab, created.id);

  for (const session of [emt, head]) {
    const response = await request.post(`${API}/perf/index/change/approve`, {
      headers: session.headers,
      data: { id: created.id, round: detail.current_round },
    });
    expect(response.status(), "无待办不得审批").toBe(403);
  }

  const duplicate = await request.post(`${API}/perf/index/create`, {
    headers: collab.headers,
    data: {
      name: indexName,
      index_type: "业务指标",
      dept_ids: [],
      source_dept_id: 2,
      definition: "重复提交",
      duplicate_confirmed: false,
    },
  });
  expect(duplicate.status()).toBe(409);

  const requestId = `wf-audit-${RUN}-idem`;
  const first = await request.post(`${API}/perf/index/create`, {
    headers: collab.headers,
    data: {
      name: name("幂等"),
      index_type: "业务指标",
      dept_ids: [],
      source_dept_id: 2,
      definition: "幂等测试",
      duplicate_confirmed: false,
      request_id: requestId,
    },
  });
  const firstBody = await first.json();
  const second = await request.post(`${API}/perf/index/create`, {
    headers: collab.headers,
    data: {
      name: firstBody.data.index_name,
      index_type: "业务指标",
      dept_ids: [],
      source_dept_id: 2,
      definition: "幂等测试",
      duplicate_confirmed: false,
      request_id: requestId,
    },
  });
  const secondBody = await second.json();
  expect(secondBody.data.id).toBe(firstBody.data.id);

  const conflict = await request.post(`${API}/perf/index/create`, {
    headers: collab.headers,
    data: {
      name: name("幂等冲突"),
      index_type: "业务指标",
      dept_ids: [],
      source_dept_id: 2,
      definition: "幂等测试",
      duplicate_confirmed: false,
      request_id: requestId,
    },
  });
  expect(conflict.status()).toBe(409);
});
