import { flushPromises, shallowMount } from "@vue/test-utils";
import { expect, it, vi } from "vitest";
import Approval from "./index.vue";
import PerfContractAPI from "@/api/module_perf/contract";

vi.mock("vue-i18n", () => ({ useI18n: () => ({ t: (key: string) => key }) }));
vi.mock("@stores", () => ({
  useUserStore: () => ({ info: { roles: [{ code: "president_office_ops" }] } }),
}));
vi.mock("@/hooks/core/useAuth", () => ({ useAuth: () => ({ hasAuth: () => true }) }));
vi.mock("@utils", () => ({ formatToDateTime: () => "" }));
vi.mock("@/components/tables/fa-table/index.vue", () => ({ default: {} }));
vi.mock("@/components/modal/fa-dialog/index.vue", () => ({ default: {} }));
vi.mock("../components/contract-ai-brief.vue", () => ({ default: {} }));
vi.mock("../components/contract-target-library-drawer.vue", () => ({ default: {} }));
vi.mock("../components/contract-target-manual-dialog.vue", () => ({ default: {} }));
vi.mock("@/api/module_perf/contract", () => {
  const response = (data: unknown) => ({ data: { data } });
  let items = [11, 22].map((id) => ({
    id,
    approval_status: "pending_review",
    current_node: "coo_submit",
    targets: [],
  }));
  return {
    default: {
      contractOptions: () => response({}),
      approvalStats: () => response({ coo_buffer: items.length }),
      pendingApproval: () => response({ items: [] }),
      cooBuffer: () => response({ items }),
      detailContract: (id: number) => response(items.find((row) => row.id === id)),
      batchSubmitCoo: vi.fn(({ contract_ids }: { contract_ids: number[] }) => {
        items = items.filter((row) => !contract_ids.includes(row.id));
        return response({ submitted: contract_ids, failed: [] });
      }),
    },
  };
});

it("单份提交仅发送当前详情 ID，保留其他勾选项供批量提交", async () => {
  const wrapper = shallowMount(Approval);
  await flushPromises();
  expect(wrapper.find(".coo-actions").exists()).toBe(false);
  await wrapper.get(".tab-btn:nth-child(2)").trigger("click");
  await flushPromises();
  await wrapper.get(".contract-item:last-child input").setValue(true);
  await wrapper.get(".coo-actions button").trigger("click");
  await flushPromises();
  expect(PerfContractAPI.batchSubmitCoo).toHaveBeenCalledWith({ contract_ids: [11] });
  await wrapper.get(".left-batch-bar button").trigger("click");
  await flushPromises();
  expect(PerfContractAPI.batchSubmitCoo).toHaveBeenLastCalledWith({ contract_ids: [22] });
  expect(wrapper.find(".coo-actions").exists()).toBe(false);
  wrapper.unmount();
});
