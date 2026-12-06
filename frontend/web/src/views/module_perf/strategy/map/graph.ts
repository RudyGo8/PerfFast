import dagre from "dagre";
import type {
  PerfStrategyDeptRef,
  PerfStrategyL1,
  PerfStrategyL2,
  PerfStrategyNode,
  PerfStrategyProgressGrade,
  PerfStrategyRiskStatus,
  PerfTrackingBrief,
} from "@/api/module_perf/strategy";

/**
 * 战略地图图模型：三级树 → 可见节点/边 → dagre 分层坐标。
 *
 * 布局参数借鉴 G6 compact-box / ECharts tree 的固定节点尺寸 + 同层间距思路：
 * 节点宽高由层级常量决定，布局不依赖 DOM 测量，展开/收起时只重算可见子树。
 */

export const COMPANY_NAME = "青岛迈金智能科技股份有限公司";

/**
 * 固定节点尺寸：同层统一宽高，跨层只保留高度差，保证横向分层严格对齐。
 * 高度已覆盖 2 行标题 + 状态行 + 进度条，避免长标题把节点撑开。
 */
export const MAP_NODE_SIZES = {
  company: { width: 240, height: 104 },
  strategy: { width: 240, height: 104 },
  level1: { width: 240, height: 104 },
  level2: { width: 240, height: 96 },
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

/** 首屏展开首个已填报季度跟踪的战略及其首个已填报一级策略，避免落在测试/空数据分支。 */
export function defaultExpandedIds(tree: PerfStrategyNode[]): Set<string> {
  const ids = new Set<string>();
  if (!tree.length) return ids;
  const theme =
    tree.find((item) => (item.children ?? []).some((l1) => l1.latest_tracking)) ?? tree[0];
  if (!theme) return ids;
  ids.add(`strategy-${theme.id}`);
  const l1 = (theme.children ?? []).find((item) => item.latest_tracking) ?? theme.children?.[0];
  if (l1) ids.add(`level1-${l1.id}`);
  return ids;
}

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
      name: COMPANY_NAME,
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

/**
 * 只构建展开状态允许的节点。展开集合由页面维护：
 * 初始展开首个有跟踪数据的战略及其首个已填报一级策略，其余按需展开。
 */
export function buildMapGraph(tree: PerfStrategyNode[], expanded: Set<string>): MapGraph {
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

  const nodeMap = new Map(nodes.map((node) => [node.id, node]));
  const childrenMap = new Map<string, string[]>();
  edges.forEach((edge) => {
    const list = childrenMap.get(edge.source) ?? [];
    list.push(edge.target);
    childrenMap.set(edge.source, list);
  });
  return { nodes, edges, nodeMap, childrenMap };
}

/** 用 dagre 做 LR 分层；固定节点尺寸，返回值是左上角坐标。 */
export function layoutMapGraph(
  graph: MapGraph,
  overrides: Record<string, { x: number; y: number }> = {}
): Record<string, { x: number; y: number }> {
  if (!graph.nodes.length) return {};
  const layout = new dagre.graphlib.Graph();
  layout.setDefaultEdgeLabel(() => ({}));
  layout.setGraph({
    rankdir: "LR",
    nodesep: 16,
    ranksep: 96,
    edgesep: 12,
    marginx: 24,
    marginy: 24,
  });
  graph.nodes.forEach((node) => {
    layout.setNode(node.id, { width: node.data.width, height: node.data.height });
  });
  graph.edges.forEach((edge) => layout.setEdge(edge.source, edge.target));
  dagre.layout(layout);

  const positions: Record<string, { x: number; y: number }> = {};
  graph.nodes.forEach((node) => {
    const override = overrides[node.id];
    if (override) {
      positions[node.id] = override;
      return;
    }
    const point = layout.node(node.id);
    positions[node.id] = {
      x: Math.round(point.x - node.data.width / 2),
      y: Math.round(point.y - node.data.height / 2),
    };
  });

  // dagre 默认把根节点垂直居中在整列战略之间；地图从顶部开始阅读，
  // 因此把公司节点与首个战略节点顶部对齐，保留一次「公司 → 战略」的扇形承接。
  const company = graph.nodeMap.get("company");
  const companyPosition = positions["company"];
  if (company && companyPosition && !overrides["company"]) {
    const firstStrategy = graph.nodes.find((node) => node.data.level === "strategy");
    const firstPosition = firstStrategy ? positions[firstStrategy.id] : undefined;
    if (firstStrategy && firstPosition) {
      positions["company"] = {
        x: companyPosition.x,
        y: firstPosition.y + Math.round((firstStrategy.data.height - company.data.height) / 2),
      };
    }
  }
  return positions;
}

function nodeHaystack(data: Pick<MapNodeData, "name" | "ownerName" | "deptName">): string {
  return `${data.name} ${data.ownerName} ${data.deptName}`.toLowerCase();
}

/**
 * 筛选命中集合。风险/进度筛选只对「有真实跟踪数据」的战略与一级策略生效；
 * 二级策略没有跟踪字段，只有关键词命中，或命中其所属风险分支时才高亮。
 */
export function matchMapTree(tree: PerfStrategyNode[], filters: MapFilters): MapMatchResult {
  const matched = new Set<string>();
  const ancestors = new Set<string>();
  const keyword = filters.keyword.trim().toLowerCase();
  const active = !!keyword || filters.risk !== "all" || filters.progress !== "all";
  if (!active) return { matched, ancestors, active };

  const hit = (text: string) => !keyword || text.toLowerCase().includes(keyword);
  const riskHit = (state: MapState | null) =>
    filters.risk === "all" || (state !== null && state === filters.risk);
  const progressHit = (grade: PerfStrategyProgressGrade | null) =>
    filters.progress === "all" || (grade !== null && grade === filters.progress);
  const mark = (id: string, parents: string[]) => {
    matched.add(id);
    parents.forEach((parent) => ancestors.add(parent));
  };

  tree.forEach((theme) => {
    const strategyId = `strategy-${theme.id}`;
    const l1s = theme.children ?? [];
    const reported = l1s.some((l1) => l1.latest_tracking);
    const state = strategyState(theme);
    const grade = reported ? theme.progress_grade : null;
    if (
      hit(
        nodeHaystack({
          name: theme.name,
          ownerName: theme.leader_name || "",
          deptName: "",
        })
      ) &&
      riskHit(state) &&
      progressHit(grade)
    ) {
      mark(strategyId, ["company"]);
    }

    l1s.forEach((l1) => {
      const l1Id = `level1-${l1.id}`;
      const l1StateValue = l1State(l1);
      const l1Grade = l1.latest_tracking ? l1.progress_grade : null;
      const l2s = l1.children ?? [];
      const l1DeptText = l2s
        .flatMap((l2) => [l2.dept_name ?? "", ...(l2.depts ?? []).map((dept) => dept.dept_name)])
        .join(" ");
      const l1Hit =
        hit(
          `${l1.name} ${l1.owner_name ?? ""} ${l1.leader_name ?? ""} ${l1.measurement_dimension ?? ""} ${l1DeptText}`
        ) &&
        riskHit(l1StateValue) &&
        progressHit(l1Grade);
      if (l1Hit) mark(l1Id, [strategyId, "company"]);

      // 二级策略没有跟踪字段：风险/进度按所属一级策略分支过滤，本身不产生状态。
      // 没有关键词时只命中一级策略，二级策略由分支高亮覆盖，避免虚增命中数。
      if (!keyword) return;
      const branchOk = riskHit(l1StateValue) && progressHit(l1Grade);
      if (!branchOk) return;
      l2s.forEach((l2) => {
        const l2Id = `level2-${l2.id}`;
        const depts = l2.depts ?? [];
        const text = `${l2.name} ${l2.dept_name ?? ""} ${depts.map((dept) => dept.dept_name).join(" ")} ${l2.measurement_dimension ?? ""}`;
        if (hit(text)) mark(l2Id, [l1Id, strategyId, "company"]);
      });
    });
  });

  return { matched, ancestors, active };
}
