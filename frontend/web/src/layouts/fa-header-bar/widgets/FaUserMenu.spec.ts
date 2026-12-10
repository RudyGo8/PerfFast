import { mount } from "@vue/test-utils";
import { storeToRefs } from "pinia";
import { computed, ref } from "vue";
import { afterEach, expect, it, vi } from "vitest";
import FaUserMenu from "./FaUserMenu.vue";

vi.mock("@stores", () => ({
  useUserStore: () => ({ info: ref({ name: "测试用户" }) }),
}));
vi.mock("@utils", () => ({ mittBus: { emit: vi.fn() } }));
vi.mock("vue-router", () => ({ useRouter: () => ({ push: vi.fn() }) }));
vi.mock("vue-i18n", () => ({ useI18n: () => ({ t: (key: string) => key }) }));

afterEach(() => vi.unstubAllGlobals());

it("keeps the user menu available without an identity selector", () => {
  vi.stubGlobal("ref", ref);
  vi.stubGlobal("computed", computed);
  vi.stubGlobal("storeToRefs", storeToRefs);
  const wrapper = mount(FaUserMenu, {
    global: {
      mocks: { $t: (key: string) => key },
      stubs: {
        ElPopover: { template: "<div><slot /></div>" },
        FaSvgIcon: true,
      },
    },
  });
  expect(wrapper.text()).toContain("测试用户");
  expect(wrapper.find(".identity-panel").exists()).toBe(false);
  wrapper.unmount();
});
