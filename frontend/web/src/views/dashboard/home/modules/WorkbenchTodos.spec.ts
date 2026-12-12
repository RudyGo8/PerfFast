import { mount } from "@vue/test-utils";
import { expect, it, vi } from "vitest";
import type { PerfDashboardTodoItem, PerfDashboardTodos } from "@/api/module_perf/dashboard";
import WorkbenchTodos from "./WorkbenchTodos.vue";

const getTodos = vi.fn();
vi.mock("@/api/module_perf/dashboard", () => ({
  default: { getTodos: (...args: unknown[]) => getTodos(...args) },
}));
vi.mock("../workbench", () => ({
  useWorkbenchNavigation: () => ({
    openPage: vi.fn(),
    pageByPath: (path: string) => ({ path, name: path }),
  }),
}));
vi.mock("vue-i18n", () => ({ useI18n: () => ({ t: (key: string) => key }) }));

const item = (id: number, category: "approval" | "other"): PerfDashboardTodoItem => ({
  type: "contract",
  title: `待办 ${id}`,
  biz_id: id,
  path: `/todo/${id}`,
  deadline: null,
  category,
});

it("filters the task center by category with a single shared request", async () => {
  const todos: PerfDashboardTodos = {
    total: 3,
    items: [item(1, "approval"), item(2, "other"), item(3, "other")],
  };
  getTodos.mockResolvedValue({ data: { data: todos } });
  const center = mount(WorkbenchTodos, {
    props: { title: "任务中心", todos, pendingApproval: 1 },
    global: {
      stubs: {
        ElButton: { template: "<button><slot /></button>" },
        ElDrawer: true,
        ElSkeleton: true,
        ElAlert: true,
        FaSvgIcon: true,
      },
    },
  });
  try {
    const tabText = () =>
      center.findAll('[role="tab"]').map((tab) => tab.text().replace(/\s+/g, " "));
    expect(tabText()).toEqual([
      "workbench.todoTabAll 3",
      "workbench.todoTabApproval 1",
      "workbench.todoTabOther 2",
    ]);
    expect(center.findAll(".workbench-todo")).toHaveLength(3);

    await center.findAll('[role="tab"]')[1]!.trigger("click");
    await vi.waitFor(() => expect(center.findAll(".workbench-todo")).toHaveLength(1));
    expect(center.get(".workbench-todo__title").text()).toBe("待办 1");

    await center.findAll('[role="tab"]')[2]!.trigger("click");
    expect(center.findAll(".workbench-todo")).toHaveLength(2);
    expect(getTodos).toHaveBeenCalledTimes(1);
  } finally {
    center.unmount();
  }
});
