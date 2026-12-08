import { flushPromises, mount } from "@vue/test-utils";
import { beforeEach, expect, it, vi } from "vitest";
import FaNotification from "./index.vue";

const { warning, push, markRead, user } = vi.hoisted(() => ({
  warning: vi.fn(),
  push: vi.fn(),
  markRead: vi.fn(),
  user: { basicInfo: { roles: [{ duty_code: "coo" }] } },
}));
vi.mock("element-plus", () => ({ ElMessage: { warning } }));
vi.mock("vue-i18n", () => ({ useI18n: () => ({ t: (key: string) => key }) }));
vi.mock("vue-router", () => ({ useRouter: () => ({ push }) }));
vi.mock("@/store/modules/user.store", () => ({ useUserStore: () => user }));
vi.mock("@/store/modules/notice.store", () => ({
  useNoticeStore: () => ({
    noticeList: [],
    approvalNotifications: [
      {
        id: 4,
        title: "经营合约",
        node_name: "分管EMT审批",
        role_code: "emt",
        biz_type: "contract",
        biz_id: 23,
        instance_id: 66,
        created_at: "2026-12-08 17:00:00",
      },
    ],
    markApprovalNotificationRead: markRead,
  }),
}));

beforeEach(() => {
  vi.clearAllMocks();
  user.basicInfo.roles = [{ duty_code: "coo" }];
});

it("keeps the notification unread until the matching identity opens the exact approval", async () => {
  const wrapper = mount(FaNotification, {
    props: { value: false },
    global: {
      mocks: { $t: (key: string) => key },
      stubs: { ElScrollbar: { template: "<div><slot /></div>" }, ElButton: true, FaSvgIcon: true },
      directives: { ripple: {} },
    },
  });
  try {
    const approval = wrapper.get("button");
    await approval.trigger("click");
    expect(warning).toHaveBeenCalledOnce();
    expect(markRead).not.toHaveBeenCalled();
    expect(push).not.toHaveBeenCalled();

    user.basicInfo.roles = [{ duty_code: "emt" }];
    await approval.trigger("click");
    await flushPromises();
    expect(markRead).toHaveBeenCalledWith(4);
    expect(push).toHaveBeenCalledWith({
      path: "/workflow/inbox",
      query: { approvalType: "contract", approvalId: "23", approvalInstance: "66" },
    });
    expect(wrapper.emitted("update:value")).toEqual([[false]]);
  } finally {
    wrapper.unmount();
  }
});
