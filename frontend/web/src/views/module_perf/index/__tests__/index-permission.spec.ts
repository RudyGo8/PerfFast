import { describe, expect, it } from "vitest";
import { canManagePendingCandidates } from "../components/index-permission";

describe("canManagePendingCandidates", () => {
  it("管理员身份生效时可维护", () => {
    expect(
      canManagePendingCandidates({ admin_privilege: true, roles: [{ code: "SUPER_ADMIN" }] })
    ).toBe(true);
  });

  it("当前身份是总裁办运营时可维护", () => {
    expect(
      canManagePendingCandidates({
        admin_privilege: false,
        roles: [{ code: "president_office_ops" }],
      })
    ).toBe(true);
  });

  it("管理员账号切到业务身份后不凭 SUPER_ADMIN 放行", () => {
    expect(
      canManagePendingCandidates({ admin_privilege: false, roles: [{ code: "SUPER_ADMIN" }] })
    ).toBe(false);
  });

  it("普通业务角色与空身份只读", () => {
    expect(
      canManagePendingCandidates({ admin_privilege: false, roles: [{ code: "dept_head" }] })
    ).toBe(false);
    expect(canManagePendingCandidates(undefined)).toBe(false);
    expect(canManagePendingCandidates({ admin_privilege: false, roles: [] })).toBe(false);
  });
});
