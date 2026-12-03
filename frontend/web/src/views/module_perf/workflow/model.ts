import type { XYPosition } from "@vue-flow/core";
import type {
  PerfWorkflowValidationIssue,
  WorkflowCondition,
  WorkflowConditionOp,
  WorkflowDefinitionDocument,
  WorkflowEdge,
  WorkflowHandlerMode,
  WorkflowNodeType,
} from "@/api/module_perf/workflow";
import { layoutFlow } from "@/components/workflow/layout";

export const workflowPermissions = {
  query: "module_perf:workflow:query",
  edit: "module_perf:workflow:edit",
  publish: "module_perf:workflow:publish",
  manage: "module_perf:workflow:manage",
};

export const nodeTypes: WorkflowNodeType[] = [
  "START",
  "END",
  "FILL",
  "CONFIRM",
  "APPROVAL",
  "SIGN",
  "CONDITION",
  "PARALLEL",
  "JOIN",
  "CC",
  "SERVICE",
];
export const handlerModes: WorkflowHandlerMode[] = [
  "USER",
  "ROLE",
  "DEPT_ROLE",
  "PERIOD_ROLE",
  "RELATION",
  "SUBMITTER",
  "BIZ_CREATOR",
  "BUSINESS_OWNER",
  "PREVIOUS_ASSIGNEE",
];
export const nodeOperations: Partial<Record<WorkflowNodeType, string[]>> = {
  FILL: ["edit", "submit", "comment"],
  CONFIRM: ["confirm", "reject", "comment"],
  APPROVAL: ["approve", "reject", "comment", "transfer", "add_sign"],
  SIGN: ["sign", "reject", "comment"],
  CC: ["cc"],
};
export const relations = ["dept_head", "emt", "hrbp", "contract_party_a"];
export const conditionContext = [
  "period_id",
  "dept_id",
  "biz_type",
  "biz_id",
  "submitter_id",
  "initiator_id",
  "initiator_role",
  "initiator_dept_id",
  "business_creator_id",
  "business_owner_id",
  "previous_assignee_id",
];
export const conditionOps: WorkflowConditionOp[] = [
  "eq",
  "ne",
  "in",
  "not_in",
  "gt",
  "gte",
  "lt",
  "lte",
  "exists",
  "empty",
];
export const fieldPathPattern = /^[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)*$/;
export const nodeSize = { width: 168, height: 58 };

export type Selection = { kind: "node" | "edge"; key: string };
export interface WorkflowGraph {
  document: WorkflowDefinitionDocument;
  positions: Record<string, XYPosition>;
}

export function layoutDefinition(document: WorkflowDefinitionDocument) {
  return layoutFlow(
    document.nodes.map(({ key }) => ({ id: key, ...nodeSize })),
    document.edges,
    "LR"
  );
}

export function createGraph(
  document: WorkflowDefinitionDocument,
  previous?: WorkflowGraph["positions"]
): WorkflowGraph {
  const positions = layoutDefinition(document);
  if (previous) {
    for (const key of Object.keys(positions)) {
      if (Object.hasOwn(previous, key)) positions[key] = { ...previous[key]! };
    }
  }
  return {
    document: JSON.parse(JSON.stringify(document)) as WorkflowDefinitionDocument,
    positions,
  };
}

export function serializeDefinition(graph: WorkflowGraph) {
  return JSON.stringify(graph.document);
}

export function serializeLayout(graph: WorkflowGraph) {
  return JSON.stringify(
    Object.keys(graph.positions)
      .sort()
      .map((key) => [key, graph.positions[key]?.x, graph.positions[key]?.y])
  );
}

export const unconfiguredConditionField = "context.__configure_field__";

export function newCondition(): WorkflowCondition {
  return { field: unconfiguredConditionField, op: "eq", value: "" };
}

export function freeBranchPriority(edges: WorkflowEdge[], source: string, except?: string) {
  const used = new Set(
    edges
      .filter((edge) => edge.source === source && edge.key !== except && !edge.is_default)
      .map((edge) => edge.priority ?? 0)
  );
  let priority = 0;
  while (used.has(priority)) priority++;
  return priority;
}

export function updateEdge(graph: WorkflowGraph, changed: WorkflowEdge): WorkflowGraph {
  const edges = graph.document.edges.map((edge) => {
    if (edge.key === changed.key) {
      if (changed.is_default) return { ...changed, priority: 9999, condition: null };
      return edge.is_default
        ? { ...changed, priority: freeBranchPriority(graph.document.edges, edge.source, edge.key) }
        : changed;
    }
    if (changed.is_default && edge.source === changed.source && edge.is_default) {
      return {
        ...edge,
        is_default: false,
        priority: freeBranchPriority(graph.document.edges, edge.source, changed.key),
      };
    }
    return edge;
  });
  return { ...graph, document: { ...graph.document, edges } };
}

export function removeElement(graph: WorkflowGraph, selection: Selection): WorkflowGraph {
  const { nodes, edges } = graph.document;
  const { kind, key } = selection;
  if (kind === "edge") {
    return {
      ...graph,
      document: { ...graph.document, edges: edges.filter((edge) => edge.key !== key) },
    };
  }
  const positions = { ...graph.positions };
  delete positions[key];
  return {
    positions,
    document: {
      ...graph.document,
      nodes: nodes
        .filter((node) => node.key !== key)
        .map((node) =>
          node.reject_to === key && !["start", "previous", "submitter"].includes(key)
            ? { ...node, reject_to: null }
            : node
        ),
      edges: edges.filter((edge) => edge.source !== key && edge.target !== key),
    },
  };
}

export function checkGraph(
  document: WorkflowDefinitionDocument,
  message: (key: string) => string
): PerfWorkflowValidationIssue[] {
  const issues: PerfWorkflowValidationIssue[] = [];
  const nodes = new Map(document.nodes.map((node) => [node.key, node]));
  const starts = document.nodes.filter(({ type }) => type === "START");
  if (starts.length !== 1) {
    issues.push({ code: "START_COUNT", message: message("startCount"), node_key: starts[1]?.key });
  }
  if (!document.nodes.some(({ type }) => type === "END")) {
    issues.push({ code: "END_MISSING", message: message("endMissing") });
  }
  for (const edge of document.edges) {
    if (!nodes.has(edge.source) || !nodes.has(edge.target)) {
      issues.push({ code: "EDGE_ENDPOINT", message: message("edgeEndpoint"), edge_key: edge.key });
    }
  }
  return issues;
}
