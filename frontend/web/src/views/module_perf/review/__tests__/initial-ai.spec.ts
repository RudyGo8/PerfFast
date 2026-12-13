import ElementPlus from "element-plus";
import { flushPromises, mount } from "@vue/test-utils";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { createI18n } from "vue-i18n";

import zh from "@/locales/langs/zh.json";
import InitialReview from "../initial/index.vue";

const { listInitialReview, statsInitialReview, review, initialOpinion, confirmAction, perm } =
  vi.hoisted(() => ({
    listInitialReview: vi.fn(),
    statsInitialReview: vi.fn(),
    review: vi.fn(),
    initialOpinion: vi.fn(),
    confirmAction: vi.fn(),
    perm: { value: true },
  }));

vi.mock("vue-router", async (importOriginal) => ({
  ...(await importOriginal<typeof import("vue-router")>()),
  useRoute: () => ({ query: {}, meta: {} }),
}));
vi.mock("@/hooks/core/useConfirm", () => ({ confirmAction }));
vi.mock("@/components/ai-agent/context", () => ({
  useAgentBusinessContext: () => undefined,
}));
vi.mock("@/api/module_perf/field_perm", () => ({
  usePerfFieldPermissions: () => ({
    loadFieldPermissions: vi.fn().mockResolvedValue(undefined),
    fieldEditable: () => true,
  }),
}));
vi.mock("../useReviewOptions", () => ({
  useReviewOptions: () => ({
    periods: {
      value: [{ id: 1, period_code: "26H2", name: "2026年下半年", is_current: true }],
    },
    loading: { value: false },
    loadOptions: vi.fn().mockResolvedValue(undefined),
    defaultPeriodCode: () => "26H2",
    periodShortLabel: (item: { period_code: string }) => item.period_code,
  }),
}));
vi.mock("@/utils/checkPerm", () => ({ checkPerm: () => perm.value }));
vi.mock("@/api/module_perf/review", () => ({
  default: {
    listInitialReview,
    statsInitialReview,
    approveInitialReview: vi.fn(),
    rejectInitialReview: vi.fn(),
    updateInitialReview: vi.fn(),
    submitInitialCalibration: vi.fn(),
  },
  PERF_REVIEW_API_READY: true,
}));
vi.mock("@/api/module_perf/evaluation-ai", () => ({
  default: { review, initialOpinion },
}));
vi.mock("@/components/forms/fa-search-bar/index.vue", () => ({
  default: {
    name: "FaSearchBar",
    template: `<div><slot name="period" /><slot name="status" /><slot name="keyword" /><slot name="actions" /></div>`,
  },
}));
vi.mock("@/components/cards/fa-card/index.vue", () => ({
  default: { name: "FaCard", template: "<div><slot /></div>" },
}));
vi.mock("@/components/cards/fa-stats-card/index.vue", () => ({
  default: { name: "FaStatsCard", template: "<div />" },
}));
vi.mock("@/components/actions/fa-summary-bar/index.vue", () => ({
  default: {
    name: "FaSummaryBar",
    template: `<div><slot /><slot name="actions" /></div>`,
  },
}));
vi.mock("@/components/modal/fa-dialog/index.vue", () => ({
  default: {
    name: "FaDialog",
    template: `<div><slot /><slot name="footer" /></div>`,
  },
}));
vi.mock("@/components/modal/fa-drawer/index.vue", () => ({
  default: { name: "FaDrawer", template: "<div><slot /></div>" },
}));
vi.mock("../components/evaluation-review-dialog.vue", () => ({
  default: { name: "PerfEvaluationReviewDialog", template: "<div />" },
}));

function group(overrides: Record<string, unknown> = {}) {
  return {
    audit_id: 1,
    dept_id: 11,
    dept_name: "室内BU",
    period_code: "26H2",
    contract_no: "C-26H2-001",
    party_b_name: "乙方",
    emt_name: "EMT",
    submit_time: "2026-12-01T10:00:00",
    audit_status: "pending",
    audit_comment: "",
    items: [
      {
        contract_target_id: 101,
        index_code: "I-101",
        index_name: "研发交付率",
        index_category: "业务指标",
        attribute: "权重指标",
        weight: 40,
        annual_target: "95%",
        actual_value: "90%",
        attachments: [],
        review_score: 80,
        review_note: "",
      },
    ],
    ...overrides,
  };
}

function reviewResult(overrides: Record<string, unknown> = {}) {
  return {
    summary: { pass: 2, warn: 0, fail: 0, total: 2 },
    rules: [],
    ...overrides,
  };
}

function mountPage() {
  return mount(InitialReview, {
    global: {
      plugins: [ElementPlus, createI18n({ legacy: false, locale: "zh", messages: { zh } })],
      stubs: {
        FaMatrixTable: { template: "<div><slot /></div>" },
        FaInfoTip: true,
      },
    },
  });
}

function buttonByText(wrapper: ReturnType<typeof mountPage>, text: string) {
  return wrapper.findAll("button").find((node) => node.text().includes(text));
}

describe("initial review inline AI assist", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    perm.value = true;
    listInitialReview.mockResolvedValue({ data: { data: [group()] } });
    statsInitialReview.mockResolvedValue({
      data: { data: { pending: 1, audit_passed_pending_submit: 0, rejected: 0 } },
    });
    review.mockResolvedValue({ data: { data: reviewResult() } });
    initialOpinion.mockResolvedValue({
      data: {
        data: {
          opinion: "AI 生成的总初审意见",
          basis: ["指标 1 条、权重合计 100%"],
          model: "fast-model",
          warnings: [],
        },
      },
    });
    confirmAction.mockResolvedValue(undefined);
  });

  it("is collapsed by default and expands on demand", async () => {
    const wrapper = mountPage();
    await flushPromises();

    const body = () => wrapper.get(".ai-box-body").element as HTMLElement;
    expect(wrapper.get(".ai-box-trigger").attributes("aria-expanded")).toBe("false");
    expect(body().style.display).toBe("none");

    await wrapper.get(".ai-box-trigger").trigger("click");
    await flushPromises();
    expect(wrapper.get(".ai-box-trigger").attributes("aria-expanded")).toBe("true");
    expect(body().style.display).not.toBe("none");
    expect(wrapper.get(".ai-box").text()).toContain("已核查");
  });

  it("fills the local audit comment and supports undo", async () => {
    listInitialReview.mockResolvedValue({
      data: { data: [group({ audit_comment: "原初审意见" })] },
    });
    const wrapper = mountPage();
    await flushPromises();

    const generate = buttonByText(wrapper, "生成初审意见");
    expect(generate).toBeTruthy();
    await generate!.trigger("click");
    await flushPromises();

    expect(confirmAction).toHaveBeenCalledWith("当前已有总初审意见，AI 生成后将覆盖，是否继续？");
    expect(initialOpinion).toHaveBeenCalledWith({
      period_code: "26H2",
      dept_id: 11,
      scores: [
        {
          contract_target_id: 101,
          index_name: "研发交付率",
          review_score: 80,
          review_note: "",
        },
      ],
    });
    const textarea = wrapper.get(".decision-form textarea");
    expect((textarea.element as HTMLTextAreaElement).value).toBe("AI 生成的总初审意见");
    expect(wrapper.get(".ai-opinion-status").text()).toContain("已填入总初审意见");
    expect(wrapper.text()).toContain("指标 1 条、权重合计 100%");

    await wrapper.get(".ai-opinion-status button").trigger("click");
    expect((wrapper.get(".decision-form textarea").element as HTMLTextAreaElement).value).toBe(
      "原初审意见"
    );
  });

  it("hides generation when the current user cannot score", async () => {
    perm.value = false;
    const wrapper = mountPage();
    await flushPromises();

    expect(buttonByText(wrapper, "生成初审意见")).toBeFalsy();
    expect(buttonByText(wrapper, "重新核查")).toBeTruthy();
  });
});
