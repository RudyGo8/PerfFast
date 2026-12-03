import { describe, expect, it } from "vitest";
import type { WorkflowDefinitionDocument } from "@/api/module_perf/workflow";
import {
  createGraph,
  removeElement,
  serializeDefinition,
  serializeLayout,
  updateEdge,
} from "./model";

const document: WorkflowDefinitionDocument = {
  schema_version: "1.0",
  variables: [{ name: "amount", type: "number", default: 5 }],
  settings: { max_rounds: 3 },
  nodes: [
    { key: "branch", type: "CONDITION", name: "Branch" },
    {
      key: "review",
      type: "APPROVAL",
      name: "Review",
      handler: { mode: "RELATION", relation: "emt" },
      approve_mode: "SINGLE",
      operations: ["approve", "reject"],
      fields: ["context.amount"],
      config: { future_option: { value: true } },
      reject_to: "branch",
    },
    { key: "end", type: "END", name: "End" },
  ],
  edges: [
    {
      key: "high",
      source: "branch",
      target: "review",
      priority: 5,
      condition: {
        logic: "all",
        conditions: [{ field: "vars.amount", op: "gt", value: 10 }],
      },
    },
    { key: "fallback", source: "branch", target: "end", priority: 9999, is_default: true },
  ],
};

describe("workflow designer document", () => {
  it("round-trips JSON with nested conditions and unknown config without including positions", () => {
    const graph = createGraph(JSON.parse(JSON.stringify(document)));
    graph.positions.branch = { x: 12, y: 34 };
    expect(JSON.parse(serializeDefinition(graph))).toEqual(document);
  });

  it("moves the default, clears its condition and leaves the prior snapshot intact", () => {
    const graph = createGraph(document);
    const next = updateEdge(graph, { ...graph.document.edges[0]!, is_default: true });
    expect(next.document.edges).toMatchObject([
      { is_default: true, priority: 9999, condition: null },
      { is_default: false, priority: 0 },
    ]);
    expect(JSON.parse(serializeDefinition(graph))).toEqual(document);
  });

  it("keeps saved coordinates for nodes present in the loaded version", () => {
    const graph = createGraph(document, {
      branch: { x: 12, y: 34 },
      removed: { x: 52, y: 14 },
    });
    expect(graph.positions.branch).toEqual({ x: 12, y: 34 });
    expect(graph.positions.removed).toBeUndefined();
  });

  it("compares layouts independently of the order of node keys and coordinates", () => {
    const graph = createGraph(document);
    const entries = Object.entries(graph.positions).reverse();
    const reordered = Object.fromEntries(entries.map(([key, { x, y }]) => [key, { y, x }]));
    expect(serializeLayout({ ...graph, positions: reordered })).toEqual(serializeLayout(graph));
  });

  it("chooses a free priority when dropping default status", () => {
    const graph = createGraph({
      ...document,
      edges: [...document.edges, { key: "zero", source: "branch", target: "end", priority: 0 }],
    });
    const next = updateEdge(graph, { ...graph.document.edges[1]!, is_default: false });
    expect(next.document.edges[1]).toMatchObject({ is_default: false, priority: 1 });
  });

  it("removes incident edges and stale reject targets when deleting a node", () => {
    const next = removeElement(createGraph(document), { kind: "node", key: "branch" });
    expect(next.document.edges).toEqual([]);
    expect(next.document.nodes[0]?.reject_to).toBeNull();
  });
});
