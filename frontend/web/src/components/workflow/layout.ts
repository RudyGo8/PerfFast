import dagre from "dagre";
import type { XYPosition } from "@vue-flow/core";

export function layoutFlow(
  nodes: { id: string; width: number; height: number }[],
  edges: { source: string; target: string }[],
  direction: "LR" | "TB"
): Record<string, XYPosition> {
  const graph = new dagre.graphlib.Graph();
  graph.setDefaultEdgeLabel(() => ({}));
  graph.setGraph({ rankdir: direction, nodesep: 100, ranksep: 140, marginx: 80, marginy: 80 });
  const ids = new Set(nodes.map(({ id }) => id));
  for (const { id, width, height } of nodes) graph.setNode(id, { width, height });
  for (const { source, target } of edges) {
    if (ids.has(source) && ids.has(target)) graph.setEdge(source, target);
  }
  dagre.layout(graph);
  return Object.fromEntries(
    nodes.map(({ id, width, height }) => {
      const { x, y } = graph.node(id);
      return [id, { x: Math.round(x - width / 2), y: Math.round(y - height / 2) }];
    })
  );
}
