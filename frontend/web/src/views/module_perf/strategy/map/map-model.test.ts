import { describe, expect, it } from "vitest";
import type { PerfStrategyNode, PerfStrategyTrackingItem } from "@/api/module_perf/strategy";
import {
  buildMap,
  COMPANY_ID,
  indexMap,
  layoutMap,
  NODE_SIZE,
  radialRoute,
  nodePath,
  overallProgress,
  quarterProgress,
  visibleMap,
} from "./map-model";

const tree: PerfStrategyNode[] = [
  {
    id: 8,
    name: "Theme",
    risk_status: "normal",
    progress_grade: "not_started",
    progress_percent: 0,
    children: [
      {
        id: 8,
        strategy_id: 8,
        name: "Initiative",
        risk_status: "normal",
        overall_progress: "not_started",
        progress_grade: "not_started",
        progress_percent: 0,
        latest_tracking: {
          period: "2026年度",
          quarter: "q4",
          risk_status: "risk",
          progress_grade: "steady_progress",
          progress_percent: 60,
        },
        children: [{ id: 8, level1_id: 8, name: "Action", dept_name: "Source department" }],
      },
    ],
  },
];

describe("strategy map model", () => {
  const root = buildMap(tree, "Company");
  const index = indexMap(root);

  it("uses level-specific keys and expands only the requested branch", () => {
    expect(visibleMap(root, new Set()).map((node) => node.id)).toEqual([COMPANY_ID, "theme:8"]);
    const ancestors = nodePath("action:8", index);
    expect([...ancestors]).toEqual(["action:8", "initiative:8", "theme:8", COMPANY_ID]);
    expect(visibleMap(root, ancestors).map((node) => node.id)).toEqual([...ancestors].reverse());
    expect(index.get("action:8")?.departments).toEqual(["Source department"]);
  });

  it("retains the toggled node's exact position after Dagre relayout", () => {
    const collapsed = layoutMap(visibleMap(root, new Set()));
    const expanded = layoutMap(
      visibleMap(root, new Set(["theme:8", "initiative:8"])),
      collapsed,
      "theme:8"
    );
    expect(expanded.get("theme:8")).toEqual(collapsed.get("theme:8"));
    const center = expanded.get(COMPANY_ID)!;
    const distance = (id: string) => {
      const node = index.get(id)!;
      const pos = expanded.get(id)!;
      return Math.hypot(
        (pos.x + NODE_SIZE[node.level].width / 2 - center.x - NODE_SIZE.company.width / 2) / 238,
        (pos.y + NODE_SIZE[node.level].height / 2 - center.y - NODE_SIZE.company.height / 2) / 102
      );
    };
    expect(distance("initiative:8")).toBeGreaterThan(distance("theme:8"));
    expect(distance("action:8")).toBeGreaterThan(distance("initiative:8"));
  });

  it("keeps all cards disjoint with 10 themes, 35 initiatives and 112 actions", () => {
    const themes = Array.from({ length: 10 }, (_, i) => ({
      ...tree[0]!,
      id: i + 1,
      children: Array.from({ length: i < 5 ? 4 : 3 }, (_, j) => ({
        ...tree[0]!.children[0]!,
        id: i * 10 + j,
        children: Array.from({ length: i < 7 && j === 0 ? 4 : 3 }, (_, k) => ({
          ...tree[0]!.children[0]!.children[0]!,
          id: 1000 + i * 100 + j * 10 + k,
        })),
      })),
    }));
    const denseRoot = buildMap(themes, "Company");
    const nodes = visibleMap(denseRoot, new Set(indexMap(denseRoot).keys()));
    expect(nodes).toHaveLength(158);
    const positions = layoutMap(nodes);
    const boxes = nodes.map(({ id, level }) => ({ ...positions.get(id)!, ...NODE_SIZE[level] }));
    const collisions = boxes.flatMap((a, i) =>
      boxes
        .slice(i + 1)
        .filter(
          (b) =>
            a.x < b.x + b.width &&
            b.x < a.x + a.width &&
            a.y < b.y + b.height &&
            b.y < a.y + a.height
        )
    );
    expect(collisions).toEqual([]);
    const track = radialRoute(
      positions.get(COMPANY_ID)!,
      "company",
      positions.get("theme:1")!,
      "strategy"
    );
    expect(Object.values(track).every(Number.isFinite)).toBe(true);
  });

  it("does not substitute latest tracking for overall progress or defaults for absent reports", () => {
    expect(overallProgress(index.get("theme:8")!)).toEqual({
      percent: null,
      grade: null,
      risk: null,
    });
    expect(overallProgress(index.get("initiative:8")!)).toEqual({
      percent: null,
      grade: null,
      risk: null,
    });
    expect(overallProgress(index.get("action:8")!)).toEqual({
      percent: null,
      grade: null,
      risk: null,
    });
    const row: PerfStrategyTrackingItem = {
      strategy_l1_id: 8,
      strategy_l1_name: "Initiative",
      period: "2026年度",
      quarter: "q4",
      progress_grade: "not_started",
      progress_percent: 0,
      risk_status: "normal",
      editable: false,
      recorded: false,
    };
    expect(quarterProgress(row)).toEqual({ percent: null, grade: null, risk: null });
    expect(quarterProgress({ ...row, recorded: true })).toEqual({
      percent: 0,
      grade: "not_started",
      risk: "normal",
    });
  });
});
