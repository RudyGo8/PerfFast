import dagre from "dagre";
import type { XYPosition } from "@vue-flow/core";
import type {
  PerfStrategyL1,
  PerfStrategyL2,
  PerfStrategyNode,
  PerfStrategyProgressGrade,
  PerfStrategyRiskStatus,
  PerfStrategyTrackingItem,
} from "@/api/module_perf/strategy";

export const COMPANY_ID = "company";
export const QUARTERS = ["q1", "q2", "q3", "q4"] as const;
export const RISKS = ["normal", "attention", "warning", "risk", "severe", "closed"] as const;
export const GRADES = [
  "not_started",
  "planning",
  "mid_execution",
  "steady_progress",
  "final_stage",
  "completed",
  "exceeded",
] as const;

interface NodeFields {
  id: string;
  parent: string | null;
  name: string;
  owner?: string | null;
  departments: string[];
  children: MapNode[];
}

export type MapNode = NodeFields &
  (
    | { level: "company"; record: null }
    | { level: "strategy"; record: PerfStrategyNode }
    | { level: "level1"; record: PerfStrategyL1 }
    | { level: "level2"; record: PerfStrategyL2 }
  );

export interface NodeProgress {
  percent: number | null;
  grade: PerfStrategyProgressGrade | null;
  risk: PerfStrategyRiskStatus | null;
}

export const NODE_SIZE = {
  company: { width: 174, height: 162 },
  strategy: { width: 215, height: 60 },
  level1: { width: 224, height: 70 },
  level2: { width: 214, height: 66 },
} as const;

const EMPTY_PROGRESS: NodeProgress = { percent: null, grade: null, risk: null };
export const NODE_ICONS = {
  company: "ri:flag-2-fill",
  strategy: "ri:compass-3-line",
  level1: "ri:focus-3-line",
  level2: "ri:file-list-3-line",
};
export function nodeIcon(node: MapNode) {
  return NODE_ICONS[node.level];
}

export function buildMap(tree: PerfStrategyNode[], companyName: string): MapNode {
  return {
    id: COMPANY_ID,
    parent: null,
    level: "company",
    name: companyName,
    record: null,
    departments: [],
    children: tree.flatMap((theme): MapNode[] => {
      if (theme.id == null) return [];
      const themeId = `theme:${theme.id}`;
      return [
        {
          id: themeId,
          parent: COMPANY_ID,
          level: "strategy",
          name: theme.name,
          owner: theme.leader_name,
          record: theme,
          departments: [],
          children: theme.children.flatMap((initiative): MapNode[] => {
            if (initiative.id == null) return [];
            const initiativeId = `initiative:${initiative.id}`;
            return [
              {
                id: initiativeId,
                parent: themeId,
                level: "level1",
                name: initiative.name,
                owner: initiative.owner_name,
                record: initiative,
                departments: [],
                children: initiative.children.flatMap((action): MapNode[] => {
                  if (action.id == null) return [];
                  const mapped = (action.depts ?? [])
                    .filter((dept) => dept.relation === "host")
                    .map((dept) => dept.dept_name);
                  const departments = [
                    ...new Set(mapped.length ? mapped : action.dept_name ? [action.dept_name] : []),
                  ];
                  return [
                    {
                      id: `action:${action.id}`,
                      parent: initiativeId,
                      level: "level2",
                      name: action.name,
                      record: action,
                      departments,
                      children: [],
                    },
                  ];
                }),
              },
            ];
          }),
        },
      ];
    }),
  };
}

export function indexMap(root: MapNode) {
  const index = new Map<string, MapNode>();
  function visit(node: MapNode) {
    index.set(node.id, node);
    node.children.forEach(visit);
  }
  visit(root);
  return index;
}

export function nodePath(id: string | undefined, index: Map<string, MapNode>) {
  const path = new Set<string>();
  let node = id ? index.get(id) : undefined;
  while (node) {
    path.add(node.id);
    node = node.parent ? index.get(node.parent) : undefined;
  }
  return path;
}

export function overallProgress(node: MapNode): NodeProgress {
  if (node.level === "company" || node.level === "level2") return EMPTY_PROGRESS;
  // The legacy model defaults an unassessed overall record to not_started/normal.
  const assessed =
    node.level === "strategy"
      ? node.children.length > 0 &&
        node.children.every(
          (child) => child.level === "level1" && child.record.overall_progress !== "not_started"
        )
      : node.record.overall_progress !== "not_started";
  return {
    percent: assessed ? node.record.progress_percent : null,
    grade: assessed ? node.record.progress_grade : null,
    risk: assessed || node.record.risk_status !== "normal" ? node.record.risk_status : null,
  };
}

export function quarterProgress(record?: PerfStrategyTrackingItem): NodeProgress {
  return record?.recorded
    ? {
        percent: record.progress_percent,
        grade: record.progress_grade,
        risk: record.risk_status,
      }
    : EMPTY_PROGRESS;
}

export function visibleMap(
  root: MapNode,
  expanded: ReadonlySet<string>,
  scope?: ReadonlySet<string>
) {
  const nodes: MapNode[] = [];
  function visit(node: MapNode) {
    if (node.level !== "company" && scope && !scope.has(node.id)) return;
    nodes.push(node);
    if (node.level === "company" || expanded.has(node.id)) node.children.forEach(visit);
  }
  visit(root);
  return nodes;
}

export const MAP_LAYERS = ["strategy", "level1", "level2"] as const;
const ORBIT_X = 238;
const ORBIT_Y = 102;
const ORBIT_GAP = 1.22;
const HALF_CHORD = 0.68;
const TOP = -Math.PI / 2;

export function layoutMap(
  nodes: MapNode[],
  previous: ReadonlyMap<string, XYPosition> = new Map(),
  anchor?: string
) {
  const graph = new dagre.graphlib.Graph();
  graph.setGraph({ rankdir: "TB", ranker: "tight-tree" });
  graph.setDefaultEdgeLabel(() => ({}));
  const ids = new Set(nodes.map(({ id }) => id));
  for (const node of nodes) {
    graph.setNode(node.id, { ...NODE_SIZE[node.level] });
    if (node.parent && ids.has(node.parent)) graph.setEdge(node.parent, node.id);
  }
  dagre.layout(graph);

  const positions = new Map<string, XYPosition>();
  if (!ids.has(COMPANY_ID)) return positions;
  positions.set(COMPANY_ID, { x: -NODE_SIZE.company.width / 2, y: -NODE_SIZE.company.height / 2 });
  const angles = new Map<string, number>();
  const themeCount = nodes.filter(({ level }) => level === "strategy").length;
  let radius = Math.max(
    1.55,
    HALF_CHORD / Math.sin(Math.PI / Math.max(2, Math.min(themeCount, 12)))
  );

  for (const level of MAP_LAYERS) {
    const layer = nodes
      .filter((node) => node.level === level)
      .sort((a, b) => graph.node(a.id).x - graph.node(b.id).x);
    const { width, height } = NODE_SIZE[level];
    for (let start = 0; start < layer.length; radius += ORBIT_GAP) {
      // Work in card-sized coordinates, so even adjacent slots near an ellipse pole do not overlap.
      const capacity = Math.floor(Math.PI / Math.asin(HALF_CHORD / radius) + 1e-8);
      const batch = layer.slice(start, start + capacity);
      const slotCount = level === "strategy" ? batch.length : capacity;
      const slots = Array.from(
        { length: slotCount },
        (_, index) => TOP + (2 * Math.PI * index) / slotCount
      );
      for (const node of batch) {
        const parentAngle = node.parent ? angles.get(node.parent) : undefined;
        let slot = 0;
        if (parentAngle !== undefined) {
          for (let index = 1; index < slots.length; index++) {
            if (Math.cos(slots[index]! - parentAngle) > Math.cos(slots[slot]! - parentAngle))
              slot = index;
          }
        }
        const [angle] = slots.splice(slot, 1);
        angles.set(node.id, angle!);
        positions.set(node.id, {
          x: Math.cos(angle!) * radius * ORBIT_X - width / 2,
          y: Math.sin(angle!) * radius * ORBIT_Y - height / 2,
        });
      }
      start += batch.length;
    }
  }

  const old = anchor ? previous.get(anchor) : undefined;
  const next = anchor ? positions.get(anchor) : undefined;
  if (old && next) {
    const dx = old.x - next.x;
    const dy = old.y - next.y;
    for (const position of positions.values()) {
      position.x += dx;
      position.y += dy;
    }
  }
  return positions;
}

export function radialRoute(
  source: XYPosition,
  sourceLevel: MapNode["level"],
  target: XYPosition,
  targetLevel: MapNode["level"]
) {
  const a = NODE_SIZE[sourceLevel];
  const b = NODE_SIZE[targetLevel];
  const start = { x: source.x + a.width / 2, y: source.y + a.height / 2 };
  const end = { x: target.x + b.width / 2, y: target.y + b.height / 2 };
  const dx = end.x - start.x;
  const dy = end.y - start.y;
  const insetA = Math.min(a.width / 2 / Math.abs(dx), a.height / 2 / Math.abs(dy));
  const insetB = Math.min(b.width / 2 / Math.abs(dx), b.height / 2 / Math.abs(dy));
  return {
    sourceX: start.x + dx * insetA,
    sourceY: start.y + dy * insetA,
    targetX: end.x - dx * insetB,
    targetY: end.y - dy * insetB,
  };
}
