import ElementPlus from "element-plus";
import { flushPromises, mount } from "@vue/test-utils";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { reactive } from "vue";
import { createI18n } from "vue-i18n";

import zh from "@/locales/langs/zh.json";
import Knowledge from "../index.vue";

const { listDocuments, upload, getClauses } = vi.hoisted(() => ({
  listDocuments: vi.fn(),
  upload: vi.fn(),
  getClauses: vi.fn(),
}));

vi.mock("@/components/forms/fa-form/index.vue", () => ({ default: { name: "FaForm" } }));
vi.mock("@/components/modal/fa-dialog/index.vue", () => ({ default: { name: "FaDialog" } }));
vi.mock("@/components/tables/fa-table/index.vue", () => ({ default: { name: "FaTable" } }));

vi.mock("@/api/module_ai/knowledge", () => ({
  KnowledgeAPI: {
    list: listDocuments,
    upload,
    clauses: getClauses,
  },
}));

const documents = [
  { document_id: "policy-id", filename: "policy.pdf", file_type: "pdf", clause_count: 4 },
  { document_id: "forecast-id", filename: "forecast.xlsx", file_type: "xlsx", clause_count: 12 },
];

function mountPage() {
  return mount(Knowledge, {
    global: {
      plugins: [ElementPlus, createI18n({ legacy: false, locale: "zh", messages: { zh } })],
      directives: { hasPerm: () => undefined },
      stubs: {
        FaForm: true,
        FaDialog: true,
        // 筛选栏在应用里由 auto-import 注册；单测里用轻量 stub 渲染具名插槽。
        FaSearchBar: {
          template: `<form><slot /><slot name="actions" /></form>`,
        },
        FaTable: {
          props: ["data", "emptyText"],
          template: `<div>
            <template v-for="row in data" :key="row.document_id">
              <slot name="filename" :row="row" />
              <slot name="file_type" :row="row" />
              <slot name="operation" :row="row" />
            </template>
            <span v-if="!data.length">{{ emptyText }}</span>
          </div>`,
        },
      },
    },
  });
}

describe("Knowledge management", () => {
  beforeEach(() => {
    vi.stubGlobal("reactive", reactive);
    vi.clearAllMocks();
    listDocuments.mockResolvedValue({ data: { data: { documents } } });
    getClauses.mockResolvedValue({
      data: { data: { items: [{ clause_id: "c1", seq: 1, text: "Preview text" }], total: 1 } },
    });
    upload.mockResolvedValue({ data: { data: { task_id: "", status: "indexed" } } });
  });

  it("lists documents and opens their previews by document ID", async () => {
    const wrapper = mountPage();
    await flushPromises();

    expect(wrapper.text()).toContain("文档数量");
    expect(wrapper.text()).toContain("切片总数");
    expect(wrapper.text()).toContain("批量上传");
    expect(wrapper.text()).toContain("policy.pdf");
    expect(wrapper.text()).toContain("forecast.xlsx");
    expect(wrapper.text()).toContain("PDF");
    expect(wrapper.text()).toContain("XLSX");

    const previewButton = wrapper.findAll("button").find((button) => button.text() === "查看分块");
    await previewButton!.trigger("click");
    await flushPromises();

    expect(getClauses).toHaveBeenCalledWith("policy-id", 1, 20);
    expect(wrapper.text()).toContain("Preview text");
    wrapper.unmount();
  });

  it("uploads all selected documents and refreshes the list even if one fails", async () => {
    upload.mockRejectedValueOnce(new Error("Invalid file"));
    const wrapper = mountPage();
    await flushPromises();

    const files = [new File(["bad"], "bad.pdf"), new File(["valid"], "policy.txt")];
    const input = wrapper.get("input[type=file]");
    Object.defineProperty(input.element, "files", { value: files });
    await input.trigger("change");
    await flushPromises();

    expect(upload).toHaveBeenCalledTimes(2);
    expect(upload).toHaveBeenLastCalledWith(files[1], {}, { publishNew: true });
    expect(listDocuments).toHaveBeenCalledTimes(2);
    wrapper.unmount();
  });

  it("shows the error when the document list fails", async () => {
    listDocuments.mockRejectedValueOnce(new Error("文档加载失败"));
    const wrapper = mountPage();
    await flushPromises();

    expect(wrapper.text()).toContain("文档加载失败");
    wrapper.unmount();
  });
});
