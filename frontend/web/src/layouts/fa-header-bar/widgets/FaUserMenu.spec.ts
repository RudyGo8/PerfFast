import { flushPromises, mount } from "@vue/test-utils";
import { storeToRefs } from "pinia";
import { computed, onMounted, ref } from "vue";
import { afterEach, describe, expect, it, vi } from "vitest";
import PerfIdentityAPI, { type PerfIdentityList } from "@/api/module_perf/identity";
import FaUserMenu from "./FaUserMenu.vue";

vi.mock("@/api/module_perf/identity", () => ({
  default: { options: vi.fn(), switch: vi.fn() },
}));
vi.mock("@stores", () => ({ useUserStore: () => ({ info: ref({ name: "超级管理员" }) }) }));
vi.mock("@utils", () => ({ mittBus: { emit: vi.fn() } }));
vi.mock("vue-router", () => ({ useRouter: () => ({ push: vi.fn() }) }));
vi.mock("vue-i18n", () => ({ useI18n: () => ({ t: (key: string) => key }) }));

const admin = {
  key: "admin:system_admin:0",
  kind: "admin",
  role_code: "system_admin",
  role_name: "系统管理员",
  label: "系统管理员（全部数据）",
} as const;

afterEach(() => {
  vi.clearAllMocks();
  vi.unstubAllGlobals();
});

async function renderMenu(data: PerfIdentityList) {
  // Vitest does not run Vite's auto-import transform.
  vi.stubGlobal("ref", ref);
  vi.stubGlobal("computed", computed);
  vi.stubGlobal("onMounted", onMounted);
  vi.stubGlobal("storeToRefs", storeToRefs);
  vi.mocked(PerfIdentityAPI.options).mockResolvedValue({
    data: { data },
  } as Awaited<ReturnType<typeof PerfIdentityAPI.options>>);
  const wrapper = mount(FaUserMenu, {
    global: {
      mocks: { $t: (key: string) => key },
      stubs: {
        ElPopover: { template: "<div><slot /></div>" },
        ElSelect: { template: '<div data-test="identity-select"><slot /></div>' },
        ElOption: true,
        FaSvgIcon: true,
      },
    },
  });
  await flushPromises();
  return wrapper;
}

describe("FaUserMenu identity display", () => {
  it("shows the only administrator identity without writing to the session", async () => {
    const menu = await renderMenu({
      items: [admin],
      active: null,
      default_key: admin.key,
      stale: false,
    });

    expect(menu.find(".identity-panel__current").text()).toBe(admin.label);
    expect(menu.find("[data-test=identity-select]").exists()).toBe(false);
    expect(menu.text()).not.toContain("未切换");
    expect(PerfIdentityAPI.switch).not.toHaveBeenCalled();
    menu.unmount();
  });

  it("leaves the identity selector available when the previous identity has expired", async () => {
    const menu = await renderMenu({
      items: [admin],
      active: null,
      default_key: admin.key,
      stale: true,
    });

    expect(menu.find("[data-test=identity-select]").exists()).toBe(true);
    expect(menu.text()).toContain("身份已失效，请重新选择");
    expect(PerfIdentityAPI.switch).not.toHaveBeenCalled();
    menu.unmount();
  });
});
