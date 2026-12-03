import { AxiosError, AxiosHeaders, type AxiosAdapter } from "axios";
import { describe, expect, it, vi } from "vitest";
import { ElMessage } from "element-plus";
import { request } from "./index";

vi.mock("element-plus", () => ({ ElMessage: { error: vi.fn() } }));
vi.mock("@/api/module_system/auth", () => ({ default: {} }));
vi.mock("@/utils/auth", () => ({
  Auth: { getAccessToken: () => null },
  redirectToLogin: vi.fn(),
}));
vi.mock("@/locales", () => ({ $t: (key: string) => key }));

describe("department deletion conflicts", () => {
  it.each([
    { names: ["历史部门"], ids: [1] },
    { names: ["历史部门", "测试部门"], ids: [1, 2] },
  ])("shows the conflict reason for $names", async ({ names, ids }) => {
    vi.mocked(ElMessage.error).mockClear();
    const message = `无法删除部门，${names.join("、")}仍有引用`;
    const adapter: AxiosAdapter = async (config) => {
      throw new AxiosError(
        "Request failed with status code 409",
        "ERR_BAD_REQUEST",
        config,
        undefined,
        {
          status: 409,
          statusText: "Conflict",
          headers: new AxiosHeaders(),
          config,
          data: { code: 409, msg: message },
        }
      );
    };
    await expect(request.delete("/system/dept/delete", { adapter, data: ids })).rejects.toThrow(
      message
    );
    expect(ElMessage.error).toHaveBeenCalledExactlyOnceWith(message);
  });
});
