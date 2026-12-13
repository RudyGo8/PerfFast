import ElementPlus from "element-plus";
import { flushPromises, mount } from "@vue/test-utils";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { createI18n } from "vue-i18n";

import zh from "@/locales/langs/zh.json";
import PerfSummary from "../summary/index.vue";

const { listSummary, perm } = vi.hoisted(() => ({
  listSummary: vi.fn(),
  perm: { value: true },
}));

vi.mock("vue-router", async (importOriginal) => ({
  ...(await importOriginal<typeof import("vue-router")>()),
  useRoute: () => ({ query: {}, meta: {} }),
}));
vi.mock("@stores", () => ({
  useUserStore: () => ({
    basicInfo: { id: 1, name: "测试管理员", admin_privilege: true, roles: [] },
  }),
}));
vi.mock("@/utils/checkPerm", () => ({ checkPerm: () => perm.value }));
vi.mock("../useReviewOptions", () => ({
  useReviewOptions: () => ({
    periods: {
      value: [{ id: 1, period_code: "26H2", name: "2026年下半年", is_current: true }],
    },
    loading: { value: false },
    loadOptions: vi.fn().mockResolvedValue(undefined),
    defaultPeriodCode: () => "26H2",
    periodLabel: (item: { name: string; period_code: string }) =>
      `${item.name} (${item.period_code})`,
  }),
}));
vi.mock("@/api/module_perf/review", () => ({
  default: {
    listSummary,
    calibrateSummary: vi.fn(),
    cooReviewSummary: vi.fn(),
    ceoReviewSummary: vi.fn(),
    exportSummary: vi.fn(),
  },
}));
vi.mock("@/views/module_perf/components/insight-ai-drawer.vue", () => ({
  default: {
    name: "PerfInsightAiDrawer",
    props: ["modelValue", "periodCode", "periodName", "orgType", "agentContext", "variant"],
    template: `<div data-test="insight-drawer" :data-open="String(modelValue)" :data-period="periodCode" :data-name="periodName" :data-org="orgType" :data-variant="variant" />`,
  },
}));
vi.mock("@/components/cards/fa-card/index.vue", () => ({
  default: { name: "FaCard", template: "<div><slot /></div>" },
}));
vi.mock("@/components/modal/fa-dialog/index.vue", () => ({
  default: {
    name: "FaDialog",
    template: `<div><slot /><slot name="footer" /></div>`,
  },
}));

function mountPage() {
  return mount(PerfSummary, {
    global: {
      plugins: [ElementPlus, createI18n({ legacy: false, locale: "zh", messages: { zh } })],
      stubs: {
        FaSearchBar: {
          template: `<div><slot name="period" /><slot name="org_type" /><slot name="emt_name" /><slot name="pbc_filter" /><slot name="keyword" /><slot name="actions" /></div>`,
        },
        FaMatrixTable: { template: "<div><slot /></div>" },
        FaStatsCard: true,
        FaInfoTip: true,
      },
    },
  });
}

describe("org performance summary AI insight entry", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    perm.value = true;
    listSummary.mockResolvedValue({
      data: { data: { items: [], has_next: false } },
    });
  });

  it("opens the analytics drawer with the current period and filters", async () => {
    const wrapper = mountPage();
    await flushPromises();

    const entry = wrapper.findAll("button").find((node) => node.text().includes("AI 智析"));
    expect(entry).toBeTruthy();
    await entry!.trigger("click");
    await flushPromises();

    const drawer = wrapper.get('[data-test="insight-drawer"]');
    expect(drawer.attributes("data-open")).toBe("true");
    expect(drawer.attributes("data-period")).toBe("26H2");
    expect(drawer.attributes("data-name")).toBe("2026年下半年");
    expect(drawer.attributes("data-variant")).toBe("insight");
  });

  it("hides the entry without review query permission", async () => {
    perm.value = false;
    const wrapper = mountPage();
    await flushPromises();

    expect(wrapper.findAll("button").some((node) => node.text().includes("AI 智析"))).toBe(false);
  });
});
