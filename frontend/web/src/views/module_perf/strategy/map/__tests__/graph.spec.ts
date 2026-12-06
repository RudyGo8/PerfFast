import { describe, expect, it } from "vitest";
import type {
  PerfStrategyL1,
  PerfStrategyL2,
  PerfStrategyNode,
  PerfTrackingBrief,
} from "@/api/module_perf/strategy";
import {
  buildMapGraph,
  defaultExpandedIds,
  layoutMapGraph,
  matchMapTree,
  strategyState,
} from "../graph";

const tracked = (overrides: Partial<PerfTrackingBrief> = {}): PerfTrackingBrief => ({
  period: "2026年度",
  quarter: "q3",
  progress_grade: "steady_progress",
  progress_percent: 60,
  risk_status: "normal",
  ...overrides,
});

function l2(id: number, overrides: Partial<PerfStrategyL2> = {}): PerfStrategyL2 {
  return {
    id,
    level1_id: 10,
    name: `承接 ${id}`,
    depts: [],
    children: [],
    ...overrides,
  } as PerfStrategyL2;
}

function l1(id: number, overrides: Partial<PerfStrategyL1> = {}): PerfStrategyL1 {
  return {
    id,
    strategy_id: 1,
    name: `策略 ${id}`,
    owner_name: "张三",
    progress_grade: "not_started",
    overall_progress: "not_started",
    progress_percent: 0,
    risk_status: "normal",
    children: [],
    ...overrides,
  } as PerfStrategyL1;
}

function theme(id: number, children: PerfStrategyL1[], overrides: Partial<PerfStrategyNode> = {}) {
  return {
    id,
    name: `主题 ${id}`,
    leader_name: "李四",
    progress_grade: "not_started",
    progress_percent: 0,
    risk_status: "normal",
    children,
    ...overrides,
  } as PerfStrategyNode;
}

function tree(): PerfStrategyNode[] {
  return [
    theme(1, [
      l1(10, {
        latest_tracking: tracked(),
        children: [l2(100, { depts: [{ dept_id: 1, dept_name: "运营中心", relation: "host" }] })],
      }),
      l1(11, { children: [l2(101, { depts: [] })] }),
    ]),
    theme(2, [l1(20, { latest_tracking: tracked({ risk_status: "severe" }) })]),
  ];
}

describe("buildMapGraph", () => {
  it("只构建已展开分支，折叠节点保留下级数量", () => {
    const collapsed = buildMapGraph(tree(), new Set());
    expect(collapsed.nodes.map((node) => node.id)).toEqual(["company", "strategy-1", "strategy-2"]);
    expect(collapsed.nodeMap.get("strategy-1")?.data.collapsed).toBe(true);
    expect(collapsed.nodeMap.get("strategy-1")?.data.childrenCount).toBe(2);

    const expanded = buildMapGraph(tree(), new Set(["strategy-1", "level1-10"]));
    expect(expanded.nodeMap.get("level1-10")?.data.collapsed).toBe(false);
    expect(expanded.nodeMap.get("level1-11")?.data.collapsed).toBe(true);
    expect(expanded.nodeMap.get("level2-100")?.data.deptName).toBe("运营中心");
    expect(expanded.nodeMap.get("level2-100")?.data.state).toBeNull();
  });

  it("未填报的战略不伪造正常状态", () => {
    expect(strategyState(tree()[0]!)).toBe("normal");
    expect(strategyState(theme(3, [l1(30)]))).toBe("not_reported");
  });

  it("布局把公司节点与首个战略节点顶部对齐", () => {
    const graph = buildMapGraph(tree(), new Set());
    const positions = layoutMapGraph(graph);
    const company = graph.nodeMap.get("company");
    const strategy = graph.nodeMap.get("strategy-1");
    expect(company && strategy).toBeTruthy();
    expect(positions["company"]!.y).toBe(
      positions["strategy-1"]!.y + Math.round((strategy!.data.height - company!.data.height) / 2)
    );
  });
});

describe("matchMapTree", () => {
  it("关键词命中二级策略时带出完整承接链", () => {
    const result = matchMapTree(tree(), { keyword: "承接 100", risk: "all", progress: "all" });
    expect(result.matched.has("level2-100")).toBe(true);
    expect(result.ancestors.has("level1-10")).toBe(true);
    expect(result.ancestors.has("strategy-1")).toBe(true);
    expect(result.ancestors.has("company")).toBe(true);
  });

  it("风险筛选只命中已填报分支，未填报单独成档", () => {
    const normal = matchMapTree(tree(), { keyword: "", risk: "normal", progress: "all" });
    expect(normal.matched.has("level1-10")).toBe(true);
    expect(normal.matched.has("level1-11")).toBe(false);
    expect(normal.matched.has("strategy-1")).toBe(true);

    const unreported = matchMapTree(tree(), {
      keyword: "",
      risk: "not_reported",
      progress: "all",
    });
    expect(unreported.matched.has("level1-11")).toBe(true);
    expect(unreported.matched.has("level1-10")).toBe(false);
  });

  it("无筛选条件时不产生命中态", () => {
    const result = matchMapTree(tree(), { keyword: " ", risk: "all", progress: "all" });
    expect(result.active).toBe(false);
    expect(result.matched.size).toBe(0);
  });
});

describe("defaultExpandedIds", () => {
  it("展开首个有跟踪数据的战略及其首个已填报一级策略", () => {
    expect([...defaultExpandedIds(tree())]).toEqual(["strategy-1", "level1-10"]);
    expect(defaultExpandedIds([]).size).toBe(0);
  });
});
