import { flushPromises, mount } from "@vue/test-utils";
import { storeToRefs } from "pinia";
import { computed, defineComponent, onMounted, ref } from "vue";
import { afterEach, describe, expect, it, vi } from "vitest";
import PerfIdentityAPI, { type PerfIdentityList } from "@/api/module_perf/identity";
import FaUserMenu from "./FaUserMenu.vue";

vi.mock("@/api/module_perf/identity", () => ({
  default: { options: vi.fn(), switch: vi.fn() },
}));
const { getUserInfo } = vi.hoisted(() => ({ getUserInfo: vi.fn() }));
vi.mock("@stores", () => ({
  useUserStore: () => ({ info: ref({ name: "超级管理员" }), getUserInfo }),
  useAgentStore: () => ({ reset: vi.fn() }),
}));
vi.mock("@utils", () => ({ mittBus: { emit: vi.fn() } }));
vi.mock("vue-router", () => ({ useRouter: () => ({ push: vi.fn() }) }));
vi.mock("vue-i18n", () => ({ useI18n: () => ({ t: (key: string) => key }) }));

const admin = {
  key: "admin:SUPER_ADMIN:0",
  kind: "admin",
  role_code: "SUPER_ADMIN",
  role_name: "系统管理员",
  label: "系统管理员（全部数据）",
} as const;

const IdentitySelect = defineComponent({
  emits: ["change"],
  props: { teleported: { type: Boolean, default: true } },
  template: '<div data-test="identity-select" :data-teleported="teleported"><slot /></div>',
});

afterEach(() => {
  vi.clearAllMocks();
  vi.unstubAllGlobals();
  vi.useRealTimers();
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
        ElSelect: IdentitySelect,
        ElOption: true,
        FaSvgIcon: true,
      },
    },
  });
  await flushPromises();
  return wrapper;
}

describe("FaUserMenu identity display", () => {
  it("keeps the identity selector inside the popover and refreshes permissions after switching", async () => {
    const emt = {
      key: "role:emt:0",
      kind: "role",
      role_code: "emt",
      role_name: "分管EMT",
      label: "分管EMT",
    } as const;
    const menu = await renderMenu({
      items: [admin, emt],
      active: admin.key,
      default_key: admin.key,
      stale: false,
    });
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
    vi.mocked(PerfIdentityAPI.switch).mockResolvedValue({
      data: {
        data: { items: [admin, emt], active: emt.key, default_key: admin.key, stale: false },
      },
    } as Awaited<ReturnType<typeof PerfIdentityAPI.switch>>);
    try {
      const select = menu.getComponent(IdentitySelect);
      expect(select.attributes("data-teleported")).toBe("false");
      select.vm.$emit("change", emt.key);
      await flushPromises();
      expect(PerfIdentityAPI.switch).toHaveBeenCalledWith(emt.key);
      expect(getUserInfo).toHaveBeenCalledOnce();
      expect(menu.get(".identity-panel__current").text()).toBe(emt.label);
    } finally {
      menu.unmount();
    }
  });

  it("hides the identity panel when the only identity is the administrator", async () => {
    const menu = await renderMenu({
      items: [admin],
      active: null,
      default_key: admin.key,
      stale: false,
    });

    expect(menu.find(".identity-panel").exists()).toBe(false);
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
