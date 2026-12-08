import { createPinia, setActivePinia } from "pinia";
import { beforeEach, expect, it, vi } from "vitest";
import PerfInboxAPI from "@/api/module_perf/inbox";
import { useNoticeStore } from "../notice.store";

vi.mock("@stores", () => ({ store: null }));
vi.mock("@/api/module_system/notice", () => ({ default: {} }));
vi.mock("@/api/module_perf/inbox", () => ({
  default: { approvalNotifications: vi.fn(), markApprovalNotificationRead: vi.fn() },
}));

beforeEach(() => {
  setActivePinia(createPinia());
  vi.resetAllMocks();
});

it("adds pending approval notifications to the bell count and acknowledges them on the server", async () => {
  vi.mocked(PerfInboxAPI.approvalNotifications).mockResolvedValue({
    data: {
      data: {
        unread: 3,
        items: [
          {
            id: 1,
            title: "经营合约",
            node_name: "分管EMT审批",
            role_code: "emt",
            biz_type: "contract",
            biz_id: 2,
            instance_id: 3,
            created_at: "2026-12-08 17:00:00",
          },
        ],
      },
    },
  } as Awaited<ReturnType<typeof PerfInboxAPI.approvalNotifications>>);
  const store = useNoticeStore();
  store.total = 2;
  await store.getApprovalNotifications();
  expect(store.bellUnread).toBe(5);

  await store.markApprovalNotificationRead(1);
  expect(PerfInboxAPI.markApprovalNotificationRead).toHaveBeenCalledWith(1);
  expect(store.bellUnread).toBe(4);
  expect(store.approvalNotifications).toEqual([]);
});
