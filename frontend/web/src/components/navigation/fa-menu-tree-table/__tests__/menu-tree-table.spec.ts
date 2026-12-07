import { mount } from "@vue/test-utils";
import { nextTick } from "vue";
import { describe, expect, it, vi } from "vitest";
import ElementPlus from "element-plus";

import FaMenuTreeTable from "../index.vue";

// 真实 @utils 会经 barrel 导入 src/config/setting.ts，它在模块顶层调用 jsdom 没有的
// window.matchMedia；本用例不关心图标解析，直接替换掉这条导入链。
vi.mock("@utils", () => ({
  elementMenuIconToEpIconify: (icon: string) => icon,
  isElementPlusStoredIcon: () => false,
  resolveElementPlusIconComponent: () => null,
  resolveIconForFaSvgIcon: () => "",
}));

interface Node {
  id: number;
  type: number;
  name: string;
  children?: Node[];
}

const sys: Node = { id: 1, type: 1, name: "系统管理", children: [] };
const perfSystem: Node = { id: 18, type: 1, name: "系统管理（遗留空目录）", children: [] };
const workbench: Node = { id: 2, type: 2, name: "工作台", children: [] };
const user: Node = {
  id: 3,
  type: 2,
  name: "用户管理",
  children: [
    { id: 4, type: 3, name: "新增" },
    { id: 5, type: 3, name: "编辑" },
  ],
};

async function render(menuTree: Node[], checkedIds: number[]) {
  const wrapper = mount(FaMenuTreeTable, {
    props: { menuTree, checkedIds },
    global: { plugins: [ElementPlus] },
    attachTo: document.body,
  });
  await nextTick();
  await nextTick();
  return wrapper;
}

interface TreeHandle {
  getNode: (id: number) => {
    checked: boolean;
    indeterminate: boolean;
    setChecked: (value: boolean, deep: boolean) => void;
  };
}

const tree = (wrapper: ReturnType<typeof mount>) =>
  (wrapper.vm as unknown as { treeRef: TreeHandle }).treeRef;

describe("FaMenuTreeTable 授权回显与保存", () => {
  it("已授权但没有子节点的菜单保持勾选，保存时不会丢失", async () => {
    const wrapper = await render([workbench], [2]);

    expect(tree(wrapper).getNode(2).checked).toBe(true);
    expect(wrapper.vm.getCheckedIds()).toEqual([2]);
    wrapper.unmount();
  });

  it("已授权的空目录保持勾选，保存时一并提交", async () => {
    const wrapper = await render([sys, perfSystem], [1, 18]);

    expect(tree(wrapper).getNode(1).checked).toBe(true);
    expect(tree(wrapper).getNode(18).checked).toBe(true);
    expect(wrapper.vm.getCheckedIds().sort()).toEqual([1, 18]);
    wrapper.unmount();
  });

  it("未授权的空目录不勾选，勾选后可以保存", async () => {
    const wrapper = await render([sys, perfSystem], []);

    expect(wrapper.vm.getCheckedIds()).toEqual([]);

    tree(wrapper).getNode(18).setChecked(true, false);
    await nextTick();

    expect(wrapper.vm.getCheckedIds()).toEqual([18]);
    wrapper.unmount();
  });

  it("部分按钮授权时菜单为半选，保存时带上菜单与已选按钮", async () => {
    const wrapper = await render([user], [3, 4]);

    const menu = tree(wrapper).getNode(3);
    expect(menu.checked).toBe(false);
    expect(menu.indeterminate).toBe(true);
    expect(wrapper.vm.getCheckedIds().sort()).toEqual([3, 4]);
    wrapper.unmount();
  });

  it("按钮全部授权时菜单为全选，保存时带上菜单与全部按钮", async () => {
    const wrapper = await render([user], [3, 4, 5]);

    const menu = tree(wrapper).getNode(3);
    expect(menu.checked).toBe(true);
    expect(menu.indeterminate).toBe(false);
    expect(wrapper.vm.getCheckedIds().sort()).toEqual([3, 4, 5]);
    wrapper.unmount();
  });

  it("未授权的菜单与按钮都不勾选", async () => {
    const wrapper = await render([user], []);

    const menu = tree(wrapper).getNode(3);
    expect(menu.checked).toBe(false);
    expect(menu.indeterminate).toBe(false);
    expect(wrapper.vm.getCheckedIds()).toEqual([]);
    wrapper.unmount();
  });
});
