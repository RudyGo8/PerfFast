import { describe, expect, it } from "vitest";
import type { EvaluationSelfDraftItem } from "@/api/module_perf/evaluation-ai";
import type { PerfSelfEvalItem } from "@/api/module_perf/review";
import {
  applySuggestion,
  preferredDraftText,
  restoreSnapshot,
  snapshotDraft,
} from "../evaluation-ai";

function row(): PerfSelfEvalItem {
  return {
    contract_target_id: 101,
    index_name: "研发交付率",
    completion_description: "用户原说明",
    next_quarter_plan: "用户原计划",
  };
}

function suggestion(): EvaluationSelfDraftItem {
  return {
    contract_target_id: 101,
    index_name: "研发交付率",
    annual_target: "95%",
    actual_value: "96%",
    unit: "%",
    weight: "40",
    current_description: "用户原说明",
    proposed_description: "实际完成值：96%；目标值：95%。",
    proposed_plan: "目标已达成，请补充后续巩固措施。",
    achievement_rate: "101.05",
    difference: "1",
    evidence_refs: [7],
    evidence_status: "confirmed",
    missing: [],
    checks: [],
    source: "deterministic",
    narrative: "",
  };
}

describe("evaluation ai adoption", () => {
  it("adopts only the selected field and restores it on undo", () => {
    const item = row();
    const before = snapshotDraft(item);
    applySuggestion(item, suggestion(), ["description"]);
    expect(item.completion_description).toBe("实际完成值：96%；目标值：95%。");
    expect(item.next_quarter_plan).toBe("用户原计划");
    restoreSnapshot(item, before);
    expect(item.completion_description).toBe("用户原说明");
    expect(item.next_quarter_plan).toBe("用户原计划");
  });

  it("prefers polished narrative and falls back to the deterministic draft", () => {
    const item = suggestion();
    expect(preferredDraftText(item)).toBe("实际完成值：96%；目标值：95%。");
    item.narrative = "  实际完成 96%，高于目标 95%。  ";
    expect(preferredDraftText(item)).toBe("实际完成 96%，高于目标 95%。");
    item.narrative = "   ";
    expect(preferredDraftText(item)).toBe("实际完成值：96%；目标值：95%。");
  });

  it("adopts both fields and keeps a snapshot before overwriting", () => {
    const item = row();
    const before = applySuggestion(item, suggestion(), ["description", "plan"]);
    expect(before.completion_description).toBe("用户原说明");
    expect(item.next_quarter_plan).toBe("目标已达成，请补充后续巩固措施。");
    restoreSnapshot(item, before);
    expect(item.next_quarter_plan).toBe("用户原计划");
  });
});
