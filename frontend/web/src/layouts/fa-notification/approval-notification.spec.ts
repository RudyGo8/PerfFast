import { flushPromises, mount } from "@vue/test-utils";
import { beforeEach, expect, it, vi } from "vitest";
import FaNotification from "./index.vue";

const { warning, push, markRead, user, hasAuth, notices } = vi.hoisted(() => ({
  warning: vi.fn(),
  push: vi.fn(),
  markRead: vi.fn(),
  user: { basicInfo: { roles: [{ duty_code: "coo" }] } },
  hasAuth: vi.fn<(permission: string) => boolean>(),
  notices: { showApproval: true },
}));
vi.mock("element-plus", () => ({ ElMessage: { warning } }));
vi.mock("vue-i18n", () => ({ useI18n: () => ({ t: (key: string) => key }) }));
vi.mock("vue-router", () => ({ useRouter: () => ({ push }) }));
vi.mock("@/hooks/core/useAuth", () => ({ useAuth: () => ({ hasAuth }) }));
vi.mock("@/store/modules/user.store", () => ({ useUserStore: () => user }));
vi.mock("@/store/modules/notice.store", () => ({
  useNoticeStore: () => ({
    noticeList: [],
    approvalNotifications: notices.showApproval
      ? [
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
        ]
      : [],
    markApprovalNotificationRead: markRead,
  }),
}));

beforeEach(() => {
  vi.clearAllMocks();
  hasAuth.mockImplementation((permission) => permission === "module_perf:inbox:query");
  user.basicInfo.roles = [{ duty_code: "coo" }];
  notices.showApproval = true;
});

function renderNotifications() {
  return mount(FaNotification, {
    props: { value: false },
    global: {
      mocks: { $t: (key: string) => key },
      stubs: {
        ElScrollbar: { template: "<div><slot /></div>" },
        ElButton: { template: "<button><slot /></button>" },
        FaSvgIcon: true,
      },
      directives: { ripple: {} },
    },
  });
}

it("offers the approval inbox for an approver even with no unread approvals", async () => {
  notices.showApproval = false;
  const wrapper = renderNotifications();
  try {
    const buttons = wrapper.findAll("button");
    expect(buttons.map((button) => button.text())).toEqual(["notice.viewApprovals"]);
    await wrapper.get("button").trigger("click");
    expect(push).toHaveBeenCalledWith("/workflow/inbox");
  } finally {
    wrapper.unmount();
  }
});

it("shows an announcement management link only when the active identity can use it", async () => {
  notices.showApproval = false;
  hasAuth.mockImplementation((permission) => permission === "module_system:notice:query");
  const wrapper = renderNotifications();
  try {
    const buttons = wrapper.findAll("button");
    expect(buttons.map((button) => button.text())).toEqual(["notice.viewAnnouncements"]);
    await wrapper.get("button").trigger("click");
    expect(push).toHaveBeenCalledWith("/system/notice");
  } finally {
    wrapper.unmount();
  }
});

it("keeps the notification unread until the matching identity opens the exact approval", async () => {
  const wrapper = renderNotifications();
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
