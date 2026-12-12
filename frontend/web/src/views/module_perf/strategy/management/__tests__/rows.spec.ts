import { describe, expect, it } from "vitest";
import type { PerfStrategyL1, PerfStrategyL2, PerfStrategyNode } from "@/api/module_perf/strategy";
import {
  countRows,
  filterRows,
  flattenTree,
  parseTreeKey,
  scopeLevel1,
  scopeLevel2,
  toL2Row,
  toTreeOptions,
} from "../rows";

function l2(
  id: number,
  name: string,
  level1Id: number,
  overrides: Partial<PerfStrategyL2> = {}
): PerfStrategyL2 {
  return { id, level1_id: level1Id, name, depts: [], ...overrides } as PerfStrategyL2;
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
    children: [],
    ...overrides,
  } as PerfStrategyL1;
}

function theme(
  id: number,
  name: string,
  children: PerfStrategyL1[],
  overrides: Partial<PerfStrategyNode> = {}
): PerfStrategyNode {
  return {
    id,
    name,
    year: 2026,
    progress_grade: "not_started",
    progress_percent: 0,
    risk_status: "normal",
    children,
    ...overrides,
  } as PerfStrategyNode;
}

/** 完整树：2 个战略 → 3 个一级策略 → 4 个二级策略 */
function tree(): PerfStrategyNode[] {
  return [
    theme(
      1,
      "营收增长",
      [
        l1(10, "大客户突破", {
          code: "L1-26-01",
          owner_name: "于锋",
          annual_target: "1.8 亿",
          q2_target: "8500 万",
          children: [
            l2(101, "TOP50 新签", 10, {
              code: "L2-26-01",
              annual_target: "18 家",
              q2_target: "9 家",
              synced_periods: ["26H1"],
              index: {
                id: 1,
                uuid: "i1",
                version: 1,
                code: "STR-2601",
                name: "新签",
                usable: true,
              },
              depts: [
                { dept_id: 1, dept_name: "销售中心", relation: "host" },
                { dept_id: 2, dept_name: "财务中心", relation: "contract" },
              ],
            }),
            l2(102, "续约率提升", 10, { code: "L2-26-02", synced_periods: ["26H1", "26H2"] }),
          ],
        }),
        l1(11, "海外拓荒", { code: "L1-26-02", children: [l2(111, "渠道签约", 11)] }),
      ],
      { code: "S-26-01", leader_name: "于锋" }
    ),
    theme(
      2,
      "产品力升级",
      [l1(20, "产品重构", { strategy_id: 2, children: [l2(201, "引擎吞吐", 20)] })],
      { code: "S-26-02" }
    ),
  ];
}

describe("行转换", () => {
  it("完整树摊平成三张表，编号与上级名称来自后端", () => {
    const tables = flattenTree(tree());
    expect(tables.strategies.map((row) => row.code)).toEqual(["S-26-01", "S-26-02"]);
    expect(tables.level1.map((row) => [row.code, row.parent_name])).toEqual([
      ["L1-26-01", "营收增长"],
      ["L1-26-02", "营收增长"],
      [null, "产品力升级"],
    ]);
    expect(tables.level2.map((row) => row.key)).toEqual(["l2:101", "l2:102", "l2:111", "l2:201"]);
    expect(tables.strategies[0]!.child_count).toBe(2);
    expect(tables.level1[0]!.child_count).toBe(2);
  });

  it("一级策略带年度与各季度目标", () => {
    const [first] = flattenTree(tree()).level1;
    expect(first).toMatchObject({
      owner_name: "于锋",
      year: 2026,
      annual_target: "1.8 亿",
      q2_target: "8500 万",
      q1_target: null,
    });
  });

  it("二级策略：承接部门取结构化关系，指标编号与同步状态取后端", () => {
    const [first, second] = flattenTree(tree()).level2;
    expect(first).toMatchObject({
      code: "L2-26-01",
      indicator_code: "STR-2601",
      dept_name: "销售中心",
      annual_target: "18 家",
      q2_target: "9 家",
      synced_periods: ["26H1"],
      parent_name: "大客户突破",
    });
    expect(second!.synced_periods).toEqual(["26H1", "26H2"]);
  });

  it("二级策略：没有承接关系时依次回落到签约部门与展示快照", () => {
    const parent = l1(10, "大客户突破");
    expect(
      toL2Row(
        l2(101, "TOP50 新签", 10, {
          dept_name: "旧快照",
          depts: [{ dept_id: 2, dept_name: "财务中心", relation: "contract" }],
        }),
        parent
      ).dept_name
    ).toBe("财务中心");
    expect(toL2Row(l2(102, "续约率提升", 10, { dept_name: "旧快照" }), parent).dept_name).toBe(
      "旧快照"
    );
    expect(toL2Row(l2(103, "无部门", 10), parent).dept_name).toBeNull();
  });
});

describe("树导航", () => {
  it("树数据为三层：全部年度战略 → 战略 → 一级策略", () => {
    const [root] = toTreeOptions(tree(), "全部 2026 年度战略");
    expect(root!.key).toBe("all");
    expect(root!.children?.map((node) => node.key)).toEqual(["theme:1", "theme:2"]);
    expect(root!.children?.[0]!.children?.map((node) => node.key)).toEqual(["l1:10", "l1:11"]);
  });

  it("节点 key 解析回选中项", () => {
    expect(parseTreeKey("all")).toEqual({ type: "all", id: null });
    expect(parseTreeKey("theme:1")).toEqual({ type: "theme", id: 1 });
    expect(parseTreeKey("l1:10")).toEqual({ type: "l1", id: 10 });
  });

  it("选中战略过滤一级策略与二级策略", () => {
    const tables = flattenTree(tree());
    const selection = { type: "theme", id: 2 } as const;
    expect(scopeLevel1(tables.level1, selection).map((row) => row.id)).toEqual([20]);
    expect(scopeLevel2(tables.level2, tables.level1, selection).map((row) => row.id)).toEqual([
      201,
    ]);
  });

  it("选中一级策略只过滤二级策略", () => {
    const tables = flattenTree(tree());
    const selection = { type: "l1", id: 10 } as const;
    expect(scopeLevel1(tables.level1, selection).map((row) => row.id)).toEqual([10]);
    expect(scopeLevel2(tables.level2, tables.level1, selection).map((row) => row.id)).toEqual([
      101, 102,
    ]);
  });

  it("选中全部时不改变原数组", () => {
    const tables = flattenTree(tree());
    const selection = { type: "all", id: null } as const;
    expect(scopeLevel1(tables.level1, selection)).toBe(tables.level1);
    expect(scopeLevel2(tables.level2, tables.level1, selection)).toBe(tables.level2);
  });
});

describe("展示过滤与统计", () => {
  it("无条件时原样返回同一数组，不触发重建", () => {
    const tables = flattenTree(tree());
    expect(filterRows(tables.level1, "  ")).toBe(tables.level1);
  });

  it("关键词命中编号、名称、主将、上级、部门与指标编号", () => {
    const { level1, level2 } = flattenTree(tree());
    expect(filterRows(level1, "l1-26-02").map((row) => row.id)).toEqual([11]);
    expect(filterRows(level1, "于锋").map((row) => row.id)).toEqual([10]);
    expect(filterRows(level2, "str-2601").map((row) => row.id)).toEqual([101]);
    expect(filterRows(level2, "销售中心").map((row) => row.id)).toEqual([101]);
    expect(filterRows(level2, "大客户突破").map((row) => row.id)).toEqual([101, 102]);
    expect(filterRows(level2, "不存在")).toEqual([]);
  });

  it("统计口径跟随展示结果，同步进度按年度后缀统计", () => {
    const tables = flattenTree(tree());
    expect(countRows(tables, 2026)).toEqual({
      strategies: 2,
      level1: 3,
      level2: 4,
      h1Synced: 2,
      h2Synced: 1,
    });
    const scoped = {
      strategies: tables.strategies,
      level1: scopeLevel1(tables.level1, { type: "theme", id: 1 }),
      level2: scopeLevel2(tables.level2, tables.level1, { type: "theme", id: 1 }),
    };
    expect(countRows(scoped, 2026)).toEqual({
      strategies: 2,
      level1: 2,
      level2: 3,
      h1Synced: 2,
      h2Synced: 1,
    });
    expect(countRows(tables, 2027).h1Synced).toBe(0);
  });
});
