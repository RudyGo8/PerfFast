import { mount } from "@vue/test-utils";
import { shallowRef } from "vue";
import { expect, it, vi } from "vitest";
import type { UserInfo } from "@/api/module_system/user";
import WelcomeBanner from "./welcome-banner.vue";

const basicInfo = shallowRef<UserInfo>({});
vi.mock("@stores", () => ({
  useUserStore: () => ({
    get basicInfo() {
      return basicInfo.value;
    },
  }),
}));
vi.mock("vue-i18n", () => ({ useI18n: () => ({ t: (key: string) => key }) }));

it("displays the effective business role returned by the current-user API", async () => {
  basicInfo.value = {
    name: "审批人",
    roles: [
      { name: "普通用户", duty_code: null },
      { name: "COO", duty_code: "coo" },
    ],
  };
  const banner = mount(WelcomeBanner, {
    global: { stubs: { ElTag: { template: "<span><slot /></span>" }, FaSvgIcon: true } },
  });
  try {
    expect(banner.text()).toContain("COO");
    expect(banner.text()).not.toContain("普通用户");
    basicInfo.value = { roles: [{ name: "分管EMT", duty_code: "emt" }] };
    await banner.vm.$nextTick();
    expect(banner.text()).toContain("分管EMT");
    expect(banner.text()).not.toContain("COO");
  } finally {
    banner.unmount();
  }
});
