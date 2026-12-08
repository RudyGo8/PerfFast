import { describe, expect, it, vi } from "vitest";
import type { MenuTable } from "@/api/module_system/menu";
import type { AppRouteRecord } from "@/types/router";
import { MenuProcessor, mergeShellRoutesIntoMenu } from "./MenuProcessor";

const user = vi.hoisted(() => ({
  routeList: [] as MenuTable[],
}));

vi.mock("@stores", () => ({ useUserStore: () => user }));
vi.mock("@/hooks/core/useAppMode", () => ({
  useAppMode: () => ({ isFrontendMode: { value: false }, isMixedMenuMode: { value: false } }),
}));
vi.mock("./routes", () => ({
  ROUTE_COMPONENT_LAYOUT: "/index/index",
  HOME_MENU_META: { title: "menus.home.title", keepAlive: true, fixedTab: true },
}));

describe("backend menu visibility", () => {
  it("后端标记隐藏的菜单不出现在侧栏，路由仍保留", async () => {
    user.routeList = [
      {
        route_name: "System",
        route_path: "/system",
        type: 1,
        children: [
          {
            route_name: "User",
            route_path: "user",
            component_path: "module_system/user/index",
            type: 2,
          },
          {
            route_name: "ModulePerfUser",
            route_path: "/perf-system/user",
            component_path: "module_perf/user/index",
            type: 2,
            hidden: true,
          },
        ],
      },
    ];

    const [system] = await new MenuProcessor().getMenuList();

    const [native, retired] = system?.children ?? [];
    expect(native?.path).toBe("/system/user");
    expect(native?.meta.isHide).toBe(false);
    expect(retired?.path).toBe("/perf-system/user");
    expect(retired?.meta.isHide).toBe(true);
  });
});

describe("shell home menu", () => {
  const menu = (path: string, name: string): AppRouteRecord => ({
    path,
    name,
    meta: { title: name },
  });

  it("首页补在菜单首位并标记 shellRoute", () => {
    const merged = mergeShellRoutesIntoMenu([menu("/system", "System")]);
    expect(merged.map((item) => item.path)).toEqual(["/home", "/system"]);
    expect(merged[0]?.name).toBe("Home");
    expect(merged[0]?.meta?.shellRoute).toBe(true);
  });

  it("后端已配 /home 时不再补", () => {
    const list = [menu("/home", "BackendHome")];
    expect(mergeShellRoutesIntoMenu(list)).toBe(list);
  });

  it("后端已配同名 Home 时不再补", () => {
    const list = [menu("/portal", "Home")];
    expect(mergeShellRoutesIntoMenu(list)).toBe(list);
  });
});
