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

  it("公司居中对齐可见子树，四层顺序稳定，拖动不改变其他节点位置", () => {
    const graph = buildMapGraph(tree(), defaultExpandedIds(tree()));
    const positions = layoutMapGraph(graph);
    const bottom = (id: string) => positions[id]!.y + graph.nodeMap.get(id)!.data.height;
    const last = Math.max(...graph.nodes.map((node) => bottom(node.id)));
    expect(positions.company!.y + bottom("company")).toBe(last);
    expect(bottom("level2-100") + 18).toBeLessThanOrEqual(positions["level2-101"]!.y);
    expect(positions["level1-10"]!.x).toBe(700);
    const moved = layoutMapGraph(graph, { company: { x: 1, y: 2 } });
    expect(moved).toEqual({ ...positions, company: { x: 1, y: 2 } });
  });

  it("超长树的公司与最近的战略主题能在同一屏看到", () => {
    const themes = [1, 2].map((id) =>
      theme(id, [l1(id, { children: Array.from({ length: 20 }, (_, i) => l2(id * 100 + i)) })])
    );
    const graph = buildMapGraph(themes, defaultExpandedIds(themes));
    const positions = layoutMapGraph(graph);
    const center = (id: string) => positions[id]!.y + graph.nodeMap.get(id)!.data.height / 2;
    const gaps = themes.map((item) => Math.abs(center("company") - center(`strategy-${item.id}`)));
    expect(Math.min(...gaps)).toBeLessThanOrEqual(155);
  });

  it("全年视图缩短战略卡片并保留二级策略高度", () => {
    const expanded = defaultExpandedIds(tree());
    const height = (id: string, annual: boolean) =>
      buildMapGraph(tree(), expanded, annual).nodeMap.get(id)!.data.height;
    expect(height("strategy-1", true)).toBeLessThan(height("strategy-1", false));
    expect(height("level2-100", true)).toBe(height("level2-100", false));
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
    // 风险只匹配一级策略，战略主题只作为祖先高亮，不再参与命中
    expect(normal.matched.has("strategy-1")).toBe(false);
    expect(normal.ancestors.has("strategy-1")).toBe(true);

    const unreported = matchMapTree(tree(), {
      keyword: "",
      risk: "not_reported",
      progress: "all",
    });
    expect(unreported.matched.has("level1-11")).toBe(true);
    expect(unreported.matched.has("level1-10")).toBe(false);
  });

  it("承接部门只匹配二级策略并带出祖先路径", () => {
    const result = matchMapTree(tree(), {
      keyword: "",
      risk: "all",
      progress: "all",
      dept: "运营中心",
    });
    expect(result.active).toBe(true);
    expect(result.matched.has("level2-100")).toBe(true);
    expect(result.matched.has("level1-10")).toBe(false);
    expect(result.ancestors.has("level1-10")).toBe(true);
    expect(result.ancestors.has("strategy-1")).toBe(true);
  });

  it("无筛选条件时不产生命中态", () => {
    const result = matchMapTree(tree(), { keyword: " ", risk: "all", progress: "all" });
    expect(result.active).toBe(false);
    expect(result.matched.size).toBe(0);
  });
});

describe("defaultExpandedIds", () => {
  it("首屏展开所有战略及一级策略", () => {
    expect([...defaultExpandedIds(tree())]).toEqual([
      "strategy-1",
      "level1-10",
      "level1-11",
      "strategy-2",
      "level1-20",
    ]);
    expect(defaultExpandedIds([]).size).toBe(0);
  });
});
