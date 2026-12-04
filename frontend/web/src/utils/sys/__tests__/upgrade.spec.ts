import { ElNotification } from "element-plus";
import { nextTick } from "vue";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

const { getPublishedVersions, logout } = vi.hoisted(() => ({
  getPublishedVersions: vi.fn(),
  logout: vi.fn(),
}));

vi.mock("@/api/module_system/version", () => ({ default: { getPublishedVersions } }));
vi.mock("@stores", () => ({ useUserStore: () => ({ logout }) }));
vi.mock("@utils", async () => ({
  ...(await import("@/utils/storage")),
  Auth: { isLoggedIn: () => true },
}));

import { processUpgrade } from "../index";

/** 当前版本取自 vitest.config.ts 注入的 __APP_INFO__，与运行期取值方式一致 */
const CURRENT = __APP_INFO__.pkg.version;
const PREVIOUS = "0.0.1";
const LEGACY_KEY = `sys-v${PREVIOUS}-user`;

beforeEach(() => {
  vi.clearAllMocks();
  localStorage.clear();
  localStorage.setItem("sys-version", PREVIOUS);
  localStorage.setItem(LEGACY_KEY, "old preferences");
  getPublishedVersions.mockResolvedValue({ data: { data: [] } });
});

afterEach(async () => {
  ElNotification.closeAll();
  await nextTick();
  document.querySelectorAll(".el-notification").forEach((element) => element.remove());
  localStorage.clear();
});

it("公告匹配当前版本并展示标题与正文，不采用列表首条的旧公告", async () => {
  getPublishedVersions.mockResolvedValue({
    data: {
      data: [
        { version: "1.0.0", title: "脚手架历史公告", content: "旧版本内容" },
        {
          version: `v${CURRENT}`,
          title: "本次更新",
          content: "<p>优化<strong>报表展示</strong></p>",
        },
        { version: "99.0.0", title: "未来版本", content: "尚未部署" },
      ],
    },
  });

  await processUpgrade();
  const notice = document.querySelector(".el-notification")!;
  expect(notice.textContent).toContain(CURRENT);
  expect(notice.textContent).toContain("本次更新");
  expect(notice.querySelector("strong")?.textContent).toBe("报表展示");
  expect(notice.textContent).not.toContain("脚手架历史公告");
  expect(notice.textContent).not.toContain("旧版本内容");
  expect(notice.textContent).not.toContain("未来版本");
  expect(localStorage.getItem("sys-version")).toBe(CURRENT);
  expect(localStorage.getItem(LEGACY_KEY)).toBeNull();
});

it.each([
  { versions: [] },
  { versions: [{ version: "1.0.0", title: "旧公告", content: "旧改进" }] },
  { versions: [{ version: CURRENT, title: "", content: "" }] },
])("没有当前版本的公告内容时仅提示版本变化：$versions", async ({ versions }) => {
  getPublishedVersions.mockResolvedValue({ data: { data: versions } });
  await processUpgrade();
  const notice = document.querySelector(".el-notification")!;
  expect(notice.textContent).toContain(`系统已升级到 ${CURRENT} 版本`);
  expect(notice.textContent).not.toContain("旧公告");
  expect(localStorage.getItem("sys-version")).toBe(CURRENT);
});

it.each([PREVIOUS, "0.0.9"])(
  "从 %s 切换上来时，没有旧版本缓存也应提示且只提示一次",
  async (previousVersion) => {
    localStorage.removeItem(LEGACY_KEY);
    localStorage.setItem("sys-version", previousVersion);
    localStorage.setItem("user", '{"name":"tester"}');
    localStorage.setItem("setting", '{"theme":"dark"}');
    await processUpgrade();
    expect(document.querySelector(".el-notification")?.textContent).toContain(
      `系统已升级到 ${CURRENT} 版本`
    );
    expect(localStorage.getItem("sys-version")).toBe(CURRENT);
    expect(localStorage.getItem("user")).toBe('{"name":"tester"}');
    expect(localStorage.getItem("setting")).toBe('{"theme":"dark"}');
    await processUpgrade();
    expect(getPublishedVersions).toHaveBeenCalledOnce();
    expect(document.querySelectorAll(".el-notification")).toHaveLength(1);
  }
);

it("首次访问仅记录版本，不显示升级公告", async () => {
  localStorage.clear();
  await processUpgrade();
  expect(document.querySelector(".el-notification")).toBeNull();
  expect(getPublishedVersions).not.toHaveBeenCalled();
  expect(localStorage.getItem("sys-version")).toBe(CURRENT);
});

it("同版本刷新不显示升级公告", async () => {
  localStorage.setItem("sys-version", CURRENT);
  await processUpgrade();
  expect(document.querySelector(".el-notification")).toBeNull();
  expect(getPublishedVersions).not.toHaveBeenCalled();
  expect(localStorage.getItem(LEGACY_KEY)).toBe("old preferences");
});

it("标题按纯文本显示，更新正文保留安全富文本", async () => {
  getPublishedVersions.mockResolvedValue({
    data: {
      data: [
        {
          version: CURRENT,
          title: '<img src=x onerror="alert(1)">',
          content: '<p>更新说明</p><img src=x onerror="alert(1)"><script>alert(1)</script>',
        },
      ],
    },
  });
  await processUpgrade();
  const notice = document.querySelector(".el-notification")!;
  expect(notice.textContent).toContain('<img src=x onerror="alert(1)">');
  expect(notice.textContent).toContain("更新说明");
  expect(notice.querySelectorAll("img")).toHaveLength(1);
  expect(notice.querySelector("[onerror], script")).toBeNull();
});

it("跨过要求重新登录的版本时仍提示并登出", async () => {
  getPublishedVersions.mockResolvedValue({
    data: { data: [{ version: CURRENT, title: "更新", require_re_login: true }] },
  });
  await processUpgrade();
  expect(document.querySelector(".el-notification")?.textContent).toContain("请重新登录");
  expect(logout).toHaveBeenCalledOnce();
});

it("公告请求失败时保留版本和旧存储，供下次重试", async () => {
  getPublishedVersions.mockRejectedValue(new Error("网络失败"));
  await processUpgrade();
  expect(document.querySelector(".el-notification")).toBeNull();
  expect(localStorage.getItem("sys-version")).toBe(PREVIOUS);
  expect(localStorage.getItem(LEGACY_KEY)).toBe("old preferences");
  expect(logout).not.toHaveBeenCalled();
});
