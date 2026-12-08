import { describe, expect, it } from "vitest";
import type { PerfStrategyL1, PerfStrategyL2, PerfStrategyNode } from "@/api/module_perf/strategy";
import {
  countRows,
  filterRows,
  isReported,
  toL1Row,
  toL2Row,
  toRow,
  type ManageRow,
} from "../rows";

/** 断言用：取第 n 个子节点（测试数据里一定存在） */
const child = (row: ManageRow | undefined, index = 0): ManageRow => row!.children![index]!;

function l2(id: number, name: string, overrides: Partial<PerfStrategyL2> = {}): PerfStrategyL2 {
  return { id, level1_id: 1, name, depts: [], ...overrides } as PerfStrategyL2;
}

function l1(id: number, name: string, overrides: Partial<PerfStrategyL1> = {}): PerfStrategyL1 {
  return {
    id,
    strategy_id: 1,
    name,
    overall_progress: "not_started",
    progress_grade: "not_started",
    progress_percent: 0,
    risk_status: "normal",
    reported: true,
    children: [],
    ...overrides,
  } as PerfStrategyL1;
}

function theme(
  children: PerfStrategyL1[],
  overrides: Partial<PerfStrategyNode> = {}
): PerfStrategyNode {
  return {
    id: 1,
    name: "战略主题",
    progress_grade: "not_started",
    progress_percent: 0,
    risk_status: "normal",
    children,
    ...overrides,
  } as PerfStrategyNode;
}

/** 完整树：主题 → 2 个一级策略（各 2 个二级策略） */
function fullTree(): PerfStrategyNode {
  return theme([
    l1(10, "数字化转型", {
      risk_status: "risk",
      children: [l2(101, "数据中台"), l2(102, "智能决策")],
    }),
    l1(20, "组织升级", {
      reported: false,
      risk_status: "normal",
      children: [l2(201, "人才盘点")],
    }),
  ]);
}

/** 两层树：同一棵树去掉二级策略，带后端统计的下属数量 */
function lazyTree(): PerfStrategyNode {
  const full = fullTree();
  return theme(
    full.children.map((node) => ({ ...node, children: [], child_count: node.children.length })),
    { risk_status: "risk" }
  );
}

describe("行转换", () => {
  it("懒加载：一级策略是懒节点，下属数量取后端统计", () => {
    const [first, second] = toRow(lazyTree(), true).children!;
    expect(first!.key).toBe("l1:10");
    expect(first!.children).toBeUndefined();
    expect(first!.hasChildren).toBe(true);
    expect(first!.childCount).toBe(2);
    expect(second!.childCount).toBe(1);
  });

  it("懒加载：没有下属的一级策略不标记为可展开", () => {
    const row = toL1Row(l1(30, "空策略", { child_count: 0 }), true);
    expect(row.hasChildren).toBe(false);
    expect(row.childCount).toBe(0);
  });

  it("完整树：子节点全部来自 children，不再标记懒节点", () => {
    const [first] = toRow(fullTree(), false).children!;
    expect(first!.hasChildren).toBe(false);
    expect(first!.children?.map((row) => row.key)).toEqual(["l2:101", "l2:102"]);
    expect(first!.childCount).toBe(2);
  });

  it("二级策略：承接部门取主办部门名称，缺失时回落到展示快照", () => {
    const row = toL2Row(
      l2(101, "数据中台", {
        dept_name: "旧快照",
        depts: [
          { dept_id: 1, dept_name: "研发中心", relation: "host" },
          { dept_id: 2, dept_name: "财务部", relation: "contract" },
          { dept_id: 3, dept_name: "运营中心", relation: "host" },
        ],
      })
    );
    expect(row.dept_name).toBe("研发中心、运营中心");
    expect(toL2Row(l2(102, "智能决策", { dept_name: "旧快照" })).dept_name).toBe("旧快照");
  });

  it("填报状态：未填报的一级策略按未填报处理", () => {
    expect(isReported(toL1Row(l1(20, "组织升级", { reported: false }), true))).toBe(false);
    expect(isReported(toL1Row(l1(10, "数字化转型", { reported: true }), true))).toBe(true);
  });
});

describe("展示过滤", () => {
  it("无条件时原样返回同一数组，不触发重建", () => {
    const rows = toRow(fullTree(), false).children!;
    expect(filterRows(rows, "")).toBe(rows);
  });

  it("关键词命中二级策略时保留其祖先链", () => {
    const rows = filterRows(toRow(fullTree(), false).children!, "中台");
    expect(rows).toHaveLength(1);
    expect(rows[0]!.key).toBe("l1:10");
    expect(rows[0]!.children?.map((row) => row.name)).toEqual(["数据中台"]);
  });

  it("关键词命中一级策略时保留其全部二级策略", () => {
    const rows = filterRows(toRow(fullTree(), false).children!, "数字化");
    expect(rows[0]!.children?.map((row) => row.name)).toEqual(["数据中台", "智能决策"]);
  });

  it("关键词命中战略主题时保留整棵子树", () => {
    const rows = filterRows([toRow(fullTree(), false)], "战略主题");
    expect(rows[0]!.children).toHaveLength(2);
    expect(child(rows[0], 1).children).toHaveLength(1);
  });

  it("风险过滤：一级策略按自身风险保留，战略主题在有保留子节点时保留", () => {
    const rows = filterRows([toRow(fullTree(), false)], "", "risk");
    expect(rows).toHaveLength(1);
    expect(rows[0]!.children?.map((row) => row.key)).toEqual(["l1:10"]);
    expect(filterRows([toRow(fullTree(), false)], "", "normal")).toEqual([]);
  });

  it("风险过滤：未填报的一级策略归入未填报", () => {
    const rows = filterRows(toRow(fullTree(), false).children!, "", "not_reported");
    expect(rows.map((row) => row.key)).toEqual(["l1:20"]);
  });

  it("懒加载行过滤后仍是懒节点，下属数量沿用后端统计", () => {
    const rows = filterRows([toRow(lazyTree(), true)], "", "risk");
    expect(rows[0]!.children).toHaveLength(1);
    const kept = child(rows[0]);
    expect(kept.children).toBeUndefined();
    expect(kept.hasChildren).toBe(true);
    expect(kept.childCount).toBe(2);
  });
});

describe("统计口径", () => {
  it("懒加载：二级策略数取后端统计，无需展开", () => {
    expect(countRows([toRow(lazyTree(), true)])).toEqual({ themes: 1, l1: 2, l2: 3 });
  });

  it("完整树：二级策略数取实际子节点数，与懒加载口径一致", () => {
    expect(countRows([toRow(fullTree(), false)])).toEqual({ themes: 1, l1: 2, l2: 3 });
  });

  it("关键词过滤后统计跟随展示结果", () => {
    const rows = filterRows([toRow(fullTree(), false)], "中台");
    expect(countRows(rows)).toEqual({ themes: 1, l1: 1, l2: 1 });
  });

  it("风险过滤后统计跟随展示结果，懒加载与完整树一致", () => {
    const full = countRows(filterRows([toRow(fullTree(), false)], "", "risk"));
    const lazy = countRows(filterRows([toRow(lazyTree(), true)], "", "risk"));
    expect(full).toEqual({ themes: 1, l1: 1, l2: 2 });
    expect(lazy).toEqual(full);
  });
});
