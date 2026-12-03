import { describe, expect, it, vi } from "vitest";
import { checkPerm } from "@/utils/checkPerm";

const user = vi.hoisted(() => ({
  basicInfo: { is_superuser: false, roles: [{ code: "SUPER_ADMIN" }] },
  prems: ["module_system:user:query"],
}));

vi.mock("@stores", () => ({ useUserStore: () => user }));

describe("management buttons", () => {
  it("uses the same explicit grant checks as AuthPermission", () => {
    expect(checkPerm("module_system:user:query")).toBe(true);
    expect(checkPerm("module_system:user:delete")).toBe(false);
  });
});
