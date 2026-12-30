import ElementPlus from "element-plus";
import { flushPromises, mount } from "@vue/test-utils";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { createI18n } from "vue-i18n";

import zh from "@/locales/langs/zh.json";
import SelfEvaluation from "../self/index.vue";

const {
  listSelfEvaluation,
  uploadSelfEvaluationAttachment,
  selfDraft,
  confirmAction,
  fieldAllowed,
} = vi.hoisted(() => ({
  listSelfEvaluation: vi.fn(),
  uploadSelfEvaluationAttachment: vi.fn(),
  selfDraft: vi.fn(),
  confirmAction: vi.fn(),
  fieldAllowed: { value: true },
}));

vi.mock("vue-router", async (importOriginal) => ({
  ...(await importOriginal<typeof import("vue-router")>()),
  useRoute: () => ({ query: {} }),
}));
vi.mock("@/hooks/core/useConfirm", () => ({ confirmAction }));
vi.mock("@/components/ai-agent/context", () => ({ useAgentBusinessContext: () => undefined }));
vi.mock("@/api/module_perf/field_perm", () => ({
  usePerfFieldPermissions: () => ({
    loadFieldPermissions: vi.fn().mockResolvedValue(undefined),
    fieldEditable: () => fieldAllowed.value,
  }),
}));
vi.mock("../useReviewOptions", () => ({
  useReviewOptions: () => ({
    periods: {
      value: [{ id: 1, period_code: "26H2", name: "2026年下半年", is_current: true }],
    },
    depts: { value: [{ id: 11, name: "室内BU" }] },
    loading: { value: false },
    loadOptions: vi.fn().mockResolvedValue(undefined),
    defaultPeriodCode: () => "26H2",
    periodLabel: (item: { name: string; period_code: string }) =>
      `${item.name} (${item.period_code})`,
  }),
}));
vi.mock("@/api/module_perf/review", () => ({
  default: {
    listSelfEvaluation,
    saveSelfEvaluation: vi.fn(),
    uploadSelfEvaluation: vi.fn(),
    uploadSelfEvaluationAttachment,
    submitSelfEvaluation: vi.fn(),
  },
  PERF_REVIEW_API_READY: true,
}));
vi.mock("@/api/module_perf/evaluation-ai", () => ({ default: { selfDraft } }));
vi.mock("@/components/modal/fa-drawer/index.vue", () => ({
  default: {
    name: "FaDrawer",
    template: `<div class="drawer-stub"><slot /></div>`,
  },
}));

function item(overrides: Record<string, unknown> = {}) {
  return {
    contract_target_id: 101,
    index_code: "I-101",
    index_name: "研发交付率",
    index_category: "业务指标",
    annual_target: "95%",
    actual_value: "90%",
    weight: 40,
    completion_description: "",
    attachments: [],
    ...overrides,
  };
}

function list(overrides: Record<string, unknown> = {}) {
  return {
    dept_id: 11,
    dept_name: "室内BU",
    period_code: "26H2",
    overall_status: "self_evaluating",
    can_save: true,
    can_submit: true,
    groups: [{ category: "业务指标", items: [item()] }],
    upload_types: [],
    ...overrides,
  };
}

function draft(overrides: Record<string, unknown> = {}) {
  return {
    contract_target_id: 101,
    index_name: "研发交付率",
    annual_target: "95%",
    actual_value: "90%",
    unit: "%",
    weight: "40",
    current_description: "",
    proposed_description: "实际完成值：90%；目标值：95%。",
    proposed_plan: "",
    achievement_rate: "94.74",
    difference: "-5",
    evidence_refs: [7],
    evidence_status: "confirmed",
    missing: [],
    checks: [],
    source: "llm_polished",
    narrative: "本周期完成率 90%，接近目标 95%。",
    ...overrides,
  };
}

function mountPage() {
  return mount(SelfEvaluation, {
    global: {
      plugins: [ElementPlus, createI18n({ legacy: false, locale: "zh", messages: { zh } })],
      stubs: {
        FaSearchBar: {
          template: `<div><slot name="period" /><slot name="dept" /><slot name="actions" /></div>`,
        },
        FaCard: { template: "<div><slot /></div>" },
        FaStatsCard: true,
        FaMatrixTable: { template: "<div><slot /></div>" },
        FaSummaryBar: { template: "<div><slot /><slot name='actions' /></div>" },
        FaInfoTip: true,
      },
    },
  });
}

async function openProof(wrapper: ReturnType<typeof mountPage>) {
  const button = wrapper
    .findAll("button")
    .find((node) => node.text().includes("编辑说明") || node.text().includes("查看佐证"));
  expect(button).toBeTruthy();
  await button!.trigger("click");
  await flushPromises();
}

describe("self-evaluation inline AI draft", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    fieldAllowed.value = true;
    listSelfEvaluation.mockResolvedValue({ data: { data: list() } });
    selfDraft.mockResolvedValue({ data: { data: { items: [draft()], warnings: [] } } });
    confirmAction.mockResolvedValue(undefined);
  });

  it("uploads evidence for the selected target and shows the original filename", async () => {
    const wrapper = mountPage();
    await flushPromises();
    await openProof(wrapper);
    const file = new File(["proof"], "乙方佐证.png", { type: "image/png" });
    const url = "/api/v1/static/upload/file/abc.png";
    uploadSelfEvaluationAttachment.mockResolvedValue({ data: { data: { name: file.name, url } } });
    const input = wrapper.get('input[type="file"]');
    Object.defineProperty(input.element, "files", { value: [file] });
    await input.trigger("change");
    await flushPromises();
    expect(uploadSelfEvaluationAttachment).toHaveBeenCalledWith("26H2", 11, 101, file);
    expect(wrapper.get(".file-pill a").attributes("href")).toBe(url);
    expect(wrapper.get(".file-pill").text()).toContain(file.name);
    wrapper.unmount();
  });

  it("fills the local note with the polished draft and supports undo", async () => {
    const wrapper = mountPage();
    await flushPromises();
    await openProof(wrapper);

    const block = wrapper.get(".self-ai");
    const input = block.get("input");
    await input.setValue("已完成验收");
    const generate = block.findAll("button").find((node) => node.text().includes("AI 生成填充"));
    expect(generate).toBeTruthy();
    await generate!.trigger("click");
    await flushPromises();

    expect(selfDraft).toHaveBeenCalledWith(
      expect.objectContaining({
        period_code: "26H2",
        dept_id: 11,
        target_ids: [101],
        semantic: true,
        note: "已完成验收",
        actual_value: "90%",
      })
    );
    const textarea = wrapper.get("textarea");
    expect((textarea.element as HTMLTextAreaElement).value).toBe(
      "本周期完成率 90%，接近目标 95%。"
    );
    expect(wrapper.get(".self-ai__undo").text()).toContain("已填入");

    await wrapper.get(".self-ai__undo button").trigger("click");
    expect((wrapper.get("textarea").element as HTMLTextAreaElement).value).toBe("");
  });

  it("keeps the note untouched when the actual value is missing", async () => {
    listSelfEvaluation.mockResolvedValue({
      data: {
        data: list({ groups: [{ category: "业务指标", items: [item({ actual_value: "" })] }] }),
      },
    });
    selfDraft.mockResolvedValue({
      data: {
        data: {
          items: [draft({ actual_value: "", missing: ["实际完成值", "数据证据"], narrative: "" })],
          warnings: [],
        },
      },
    });
    const wrapper = mountPage();
    await flushPromises();
    await openProof(wrapper);

    const generate = wrapper
      .get(".self-ai")
      .findAll("button")
      .find((node) => node.text().includes("AI 生成填充"));
    await generate!.trigger("click");
    await flushPromises();

    expect((wrapper.get("textarea").element as HTMLTextAreaElement).value).toBe("");
    expect(wrapper.text()).toContain("当前指标缺少实际完成值");
    expect(wrapper.find(".self-ai__undo").exists()).toBe(false);
  });

  it("hides the entry when the field is not editable", async () => {
    fieldAllowed.value = false;
    const wrapper = mountPage();
    await flushPromises();
    await openProof(wrapper);

    expect(wrapper.find(".self-ai").exists()).toBe(false);
  });

  it("hides the entry when the evaluation is submitted", async () => {
    listSelfEvaluation.mockResolvedValue({
      data: {
        data: list({ overall_status: "submitted", can_save: false, can_submit: false }),
      },
    });
    const wrapper = mountPage();
    await flushPromises();
    await openProof(wrapper);

    expect(wrapper.find(".self-ai").exists()).toBe(false);
  });
});
