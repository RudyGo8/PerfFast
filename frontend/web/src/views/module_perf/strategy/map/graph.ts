import { $t } from "@/locales";
import type {
  PerfStrategyDeptRef,
  PerfStrategyL1,
  PerfStrategyL2,
  PerfStrategyNode,
  PerfStrategyProgressGrade,
  PerfStrategyRiskStatus,
  PerfTrackingBrief,
} from "@/api/module_perf/strategy";

/** 四层战略树的可见节点、连线与画布布局。 */
export function companyName(): string {
  return $t("module_perf.strategy.map.companyName");
}

export const MAP_NODE_SIZES = {
  company: { width: 245, height: 84 },
  strategy: { width: 245, height: 68 },
  level1: { width: 255, height: 64 },
  level2: { width: 260, height: 50 },
} as const;

export type MapLevel = keyof typeof MAP_NODE_SIZES;
export type MapState = PerfStrategyRiskStatus | "not_reported";
export type MapQuarter = "q1" | "q2" | "q3" | "q4";
export type MapRecord = PerfStrategyNode | PerfStrategyL1 | PerfStrategyL2;

export interface MapNodeData {
  id: string;
  level: MapLevel;
  record: MapRecord | null;
  name: string;
  state: MapState | null;
  reported: boolean;
  ownerName: string;
  deptName: string;
  depts: PerfStrategyDeptRef[];
  progressGrade: PerfStrategyProgressGrade | null;
  progressPercent: number | null;
  latestTracking: PerfTrackingBrief | null;
  annualTarget: string | null;
  quarterTargets: Record<MapQuarter, string | null>;
  progressDescs: Record<MapQuarter, string | null>;
  overview: string | null;
  measurementDimension: string | null;
  childrenCount: number;
  collapsed: boolean;
  parentId: string | null;
  width: number;
  height: number;
  /* 以下字段由页面按筛选/选中状态补充 */
  dimmed: boolean;
  chain: boolean;
  matched: boolean;
  active: boolean;
}

export interface MapGraphNode {
  id: string;
  data: MapNodeData;
}

export interface MapGraphEdge {
  id: string;
  source: string;
  target: string;
}

export interface MapGraph {
  nodes: MapGraphNode[];
  edges: MapGraphEdge[];
  nodeMap: Map<string, MapGraphNode>;
  childrenMap: Map<string, string[]>;
}

export interface MapFilters {
  keyword: string;
  risk: MapState | "all";
  progress: PerfStrategyProgressGrade | "all";
  /** 承接部门：按二级策略的承接部门匹配，命中后只高亮祖先路径 */
  dept?: string;
}

export interface MapMatchResult {
  matched: Set<string>;
  ancestors: Set<string>;
  active: boolean;
}

const EMPTY_QUARTERS: Record<MapQuarter, string | null> = {
  q1: null,
  q2: null,
  q3: null,
  q4: null,
};

function quartersOf(l1: PerfStrategyL1 | PerfStrategyL2): Record<MapQuarter, string | null> {
  return {
    q1: l1.q1_target ?? null,
    q2: l1.q2_target ?? null,
    q3: l1.q3_target ?? null,
    q4: l1.q4_target ?? null,
  };
}

function progressDescsOf(l1: PerfStrategyL1): Record<MapQuarter, string | null> {
  return {
    q1: l1.q1_progress_desc ?? null,
    q2: l1.q2_progress_desc ?? null,
    q3: l1.q3_progress_desc ?? null,
    q4: l1.q4_progress_desc ?? null,
  };
}

function hostDeptNames(depts: PerfStrategyDeptRef[]): string {
  return depts
    .filter((dept) => dept.relation === "host")
    .map((dept) => dept.dept_name)
    .join("、");
}

export function l1State(l1: PerfStrategyL1): MapState {
  return l1.latest_tracking ? l1.risk_status : "not_reported";
}

/** 可用于展开的全部节点：全部战略与一级策略。 */
export function expandableIds(tree: PerfStrategyNode[]): Set<string> {
  const ids = new Set<string>();
  tree.forEach((theme) => {
    ids.add(`strategy-${theme.id}`);
    (theme.children ?? []).forEach((l1) => ids.add(`level1-${l1.id}`));
  });
  return ids;
}

/** 原型首屏展开全部分支，画布只渲染视口内的节点。 */
export const defaultExpandedIds = expandableIds;

/** 战略节点风险取已填报下级中的最高严重度；全部未填报时不伪造「正常」。 */
export function strategyState(theme: PerfStrategyNode): MapState {
  return (theme.children ?? []).some((l1) => l1.latest_tracking)
    ? theme.risk_status
    : "not_reported";
}

function companyNode(count: number): MapGraphNode {
  const size = MAP_NODE_SIZES.company;
  return {
    id: "company",
    data: {
      id: "company",
      level: "company",
      record: null,
      name: companyName(),
      state: null,
      reported: false,
      ownerName: "",
      deptName: "",
      depts: [],
      progressGrade: null,
      progressPercent: null,
      latestTracking: null,
      annualTarget: null,
      quarterTargets: EMPTY_QUARTERS,
      progressDescs: EMPTY_QUARTERS,
      overview: null,
      measurementDimension: null,
      childrenCount: count,
      collapsed: false,
      parentId: null,
      width: size.width,
      height: size.height,
      dimmed: false,
      chain: false,
      matched: false,
      active: false,
    },
  };
}

function baseNode(
  id: string,
  level: Exclude<MapLevel, "company">,
  record: MapRecord,
  parentId: string,
  overrides: Partial<MapNodeData>
): MapGraphNode {
  const size = MAP_NODE_SIZES[level];
  return {
    id,
    data: {
      id,
      level,
      record,
      name: record.name,
      state: null,
      reported: false,
      ownerName: "",
      deptName: "",
      depts: [],
      progressGrade: null,
      progressPercent: null,
      latestTracking: null,
      annualTarget: null,
      quarterTargets: EMPTY_QUARTERS,
      progressDescs: EMPTY_QUARTERS,
      overview: null,
      measurementDimension: null,
      childrenCount: 0,
      collapsed: false,
      parentId,
      width: size.width,
      height: size.height,
      dimmed: false,
      chain: false,
      matched: false,
      active: false,
      ...overrides,
    },
  };
}

/** 只构建可见分支，季度与全年视图按各自的内容计算高度。 */
export function buildMapGraph(
  tree: PerfStrategyNode[],
  expanded: Set<string>,
  annual = false
): MapGraph {
  const nodes: MapGraphNode[] = [];
  const edges: MapGraphEdge[] = [];
  if (!tree.length) {
    return { nodes, edges, nodeMap: new Map(), childrenMap: new Map() };
  }
  nodes.push(companyNode(tree.length));
  const link = (source: string, target: string) =>
    edges.push({ id: `${source}->${target}`, source, target });

  tree.forEach((theme) => {
    const strategyId = `strategy-${theme.id}`;
    const l1s = theme.children ?? [];
    const reported = l1s.some((l1) => l1.latest_tracking);
    nodes.push(
      baseNode(strategyId, "strategy", theme, "company", {
        state: strategyState(theme),
        reported,
        ownerName: theme.leader_name || "",
        progressGrade: reported ? theme.progress_grade : null,
        progressPercent: reported ? theme.progress_percent : null,
        overview: theme.overview ?? null,
        childrenCount: l1s.length,
        collapsed: l1s.length > 0 && !expanded.has(strategyId),
      })
    );
    link("company", strategyId);
    if (!expanded.has(strategyId)) return;

    l1s.forEach((l1) => {
      const l1Id = `level1-${l1.id}`;
      const l2s = l1.children ?? [];
      const l1Reported = !!l1.latest_tracking;
      nodes.push(
        baseNode(l1Id, "level1", l1, strategyId, {
          state: l1State(l1),
          reported: l1Reported,
          ownerName: l1.owner_name || "",
          progressGrade: l1Reported ? l1.progress_grade : null,
          progressPercent: l1Reported ? l1.progress_percent : null,
          latestTracking: l1.latest_tracking ?? null,
          annualTarget: l1.annual_target ?? null,
          quarterTargets: quartersOf(l1),
          progressDescs: progressDescsOf(l1),
          measurementDimension: l1.measurement_dimension ?? null,
          childrenCount: l2s.length,
          collapsed: l2s.length > 0 && !expanded.has(l1Id),
        })
      );
      link(strategyId, l1Id);
      if (!expanded.has(l1Id)) return;

      l2s.forEach((l2) => {
        const l2Id = `level2-${l2.id}`;
        const depts = l2.depts ?? [];
        nodes.push(
          baseNode(l2Id, "level2", l2, l1Id, {
            deptName: hostDeptNames(depts) || l2.dept_name || "",
            depts,
            annualTarget: l2.annual_target ?? null,
            quarterTargets: quartersOf(l2),
            measurementDimension: l2.measurement_dimension ?? null,
          })
        );
        link(l1Id, l2Id);
      });
    });
  });

  for (const { data } of nodes) {
    if (data.level === "company") continue;
    const lines = Math.max(1, Math.ceil(data.name.length / 15));
    const base = annual ? 50 : MAP_NODE_SIZES[data.level].height;
    data.height = base + lines * (data.level === "level2" ? 16 : 17);
  }
  const nodeMap = new Map(nodes.map((node) => [node.id, node]));
  const childrenMap = new Map<string, string[]>();
  edges.forEach((edge) => {
    const list = childrenMap.get(edge.source) ?? [];
    list.push(edge.target);
    childrenMap.set(edge.source, list);
  });
  return { nodes, edges, nodeMap, childrenMap };
}

/** 保持接口顺序，父节点中心对齐整个可见子树。手动拖动只覆盖对应节点。 */
export function layoutMapGraph(
  graph: MapGraph,
  overrides: Record<string, { x: number; y: number }> = {}
): Record<string, { x: number; y: number }> {
  const positions: Record<string, { x: number; y: number }> = {};
  const gap = 18;
  function place(id: string, x: number, top: number): number {
    const { width, height } = graph.nodeMap.get(id)!.data;
    let childrenHeight = 0;
    for (const child of graph.childrenMap.get(id) ?? []) {
      if (childrenHeight) childrenHeight += gap;
      childrenHeight += place(child, x + width + 105, top + childrenHeight);
    }
    const span = Math.max(height, childrenHeight);
    positions[id] = overrides[id] ?? { x, y: top + (span - height) / 2 };
    return span;
  }
  if (graph.nodeMap.has("company")) {
    const span = place("company", 0, 0);
    // 超长树的几何中心可能落在两棵子树之间。仅校正根节点，避免首屏整列空白。
    if (!overrides.company && span > 1200) {
      const center = span / 2;
      const themes = graph.childrenMap.get("company") ?? [];
      const centers = themes.map((id) => positions[id]!.y + graph.nodeMap.get(id)!.data.height / 2);
      const nearest = centers.sort((a, b) => Math.abs(a - center) - Math.abs(b - center))[0];
      if (nearest !== undefined && Math.abs(nearest - center) > 155) {
        positions.company!.y =
          nearest - Math.sign(nearest - center) * 100 - MAP_NODE_SIZES.company.height / 2;
      }
    }
  }
  return positions;
}

/**
 * 筛选命中集合（1211 口径）：
 * - 承接部门只匹配二级策略，命中后高亮其一级策略与战略主题祖先；
 * - 风险/进度只匹配一级策略，主题只作为祖先高亮，不参与命中；
 * - 关键词可命中任意层级，命中后高亮完整祖先路径；
 * - 多条件为 AND：二级策略要同时满足所属一级策略的风险/进度条件。
 */
export function matchMapTree(tree: PerfStrategyNode[], filters: MapFilters): MapMatchResult {
  const matched = new Set<string>();
  const ancestors = new Set<string>();
  const keyword = filters.keyword.trim().toLowerCase();
  const dept = (filters.dept ?? "").trim();
  const active = !!keyword || filters.risk !== "all" || filters.progress !== "all" || !!dept;
  if (!active) return { matched, ancestors, active };

  const hit = (text: string) => !keyword || text.toLowerCase().includes(keyword);
  const riskHit = (state: MapState | null) =>
    filters.risk === "all" || (state !== null && state === filters.risk);
  const progressHit = (grade: PerfStrategyProgressGrade | null) =>
    filters.progress === "all" || (grade !== null && grade === filters.progress);
  const deptHit = (l2: PerfStrategyL2) =>
    !dept ||
    [
      l2.dept_name ?? "",
      ...(l2.depts ?? []).filter((item) => item.relation === "host").map((item) => item.dept_name),
    ]
      .join(" ")
      .includes(dept);
  const mark = (id: string, parents: string[]) => {
    matched.add(id);
    parents.forEach((parent) => ancestors.add(parent));
  };

  tree.forEach((theme) => {
    const strategyId = `strategy-${theme.id}`;
    const l1s = theme.children ?? [];
    // 主题只由关键词命中；部门/风险/进度都不改判主题，避免把不同风险的一级策略一起点亮。
    if (!dept && keyword && hit(`${theme.name} ${theme.leader_name ?? ""}`)) {
      mark(strategyId, ["company"]);
    }

    l1s.forEach((l1) => {
      const l1Id = `level1-${l1.id}`;
      const l1StateValue = l1State(l1);
      const l1Grade = l1.latest_tracking ? l1.progress_grade : null;
      const l2s = l1.children ?? [];
      const branchOk = riskHit(l1StateValue) && progressHit(l1Grade);
      const l1DeptText = l2s
        .flatMap((l2) => [l2.dept_name ?? "", ...(l2.depts ?? []).map((item) => item.dept_name)])
        .join(" ");
      // 部门筛选生效时，一级策略只作为祖先被点亮，不单独命中。
      if (
        !dept &&
        branchOk &&
        hit(
          `${l1.name} ${l1.owner_name ?? ""} ${l1.leader_name ?? ""} ${l1.measurement_dimension ?? ""} ${l1DeptText}`
        )
      ) {
        mark(l1Id, [strategyId, "company"]);
      }

      // 没有部门与关键词时只命中一级策略，二级策略由分支高亮覆盖，避免虚增命中数。
      if (!dept && !keyword) return;
      l2s.forEach((l2) => {
        if (!branchOk || !deptHit(l2)) return;
        const l2Id = `level2-${l2.id}`;
        const text = `${l2.name} ${l2.dept_name ?? ""} ${(l2.depts ?? []).map((item) => item.dept_name).join(" ")} ${l2.measurement_dimension ?? ""}`;
        if (!hit(text)) return;
        mark(l2Id, [l1Id, strategyId, "company"]);
      });
    });
  });

  return { matched, ancestors, active };
}
