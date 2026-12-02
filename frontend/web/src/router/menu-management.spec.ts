import { describe, expect, it, vi } from "vitest";
import type { MenuTable } from "@/api/module_system/menu";
import { MenuProcessor } from "./MenuProcessor";

const user = vi.hoisted(() => ({
  basicInfo: { is_superuser: false },
  routeList: [] as MenuTable[],
}));

vi.mock("@stores", () => ({ useUserStore: () => user }));
vi.mock("@/hooks/core/useAppMode", () => ({
  useAppMode: () => ({ isFrontendMode: { value: false }, isMixedMenuMode: { value: false } }),
}));
vi.mock("./routes", () => ({ ROUTE_COMPONENT_LAYOUT: "/index/index" }));

const nativeUser: MenuTable = {
  route_name: "User",
  route_path: "user",
  component_path: "module_system/user/index",
  type: 2,
};
const legacyUser: MenuTable = {
  route_name: "ModulePerfUser",
  route_path: "/perf-system/user",
  component_path: "module_perf/user/index",
  type: 2,
};

describe("system management navigation", () => {
  it.each([
    { isSuperuser: true, canonical: nativeUser, isHidden: true },
    { isSuperuser: true, canonical: { ...nativeUser, hidden: true }, isHidden: false },
    { isSuperuser: false, canonical: undefined, isHidden: false },
    { isSuperuser: false, canonical: nativeUser, isHidden: false },
  ])(
    "maintains authorized legacy navigation for $isSuperuser / $canonical",
    async ({ isSuperuser, canonical, isHidden }) => {
      user.basicInfo.is_superuser = isSuperuser;
      user.routeList = [
        {
          route_name: "System",
          route_path: "/system",
          type: 1,
          children: canonical ? [canonical, legacyUser] : [legacyUser],
        },
      ];
      const [system] = await new MenuProcessor().getMenuList();
      const fallback = system?.children?.find((item) => item.name === legacyUser.route_name);
      expect(fallback?.path).toBe("/perf-system/user");
      expect(fallback?.meta.isHide).toBe(isHidden);
    }
  );
});
