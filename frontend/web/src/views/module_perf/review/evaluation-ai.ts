import type { EvaluationSelfDraftItem } from "@/api/module_perf/evaluation-ai";
import type { PerfSelfEvalItem } from "@/api/module_perf/review";

/** 采纳只改当前本地草稿；撤销用同一快照恢复，不触碰正式评价记录。 */
export type SelfEvalDraftSnapshot = Pick<
  PerfSelfEvalItem,
  "completion_description" | "next_quarter_plan"
>;

export function snapshotDraft(row: PerfSelfEvalItem): SelfEvalDraftSnapshot {
  return {
    completion_description: row.completion_description ?? "",
    next_quarter_plan: row.next_quarter_plan ?? "",
  };
}

export function applySuggestion(
  row: PerfSelfEvalItem,
  suggestion: EvaluationSelfDraftItem,
  fields: ("description" | "plan")[]
): SelfEvalDraftSnapshot {
  const snapshot = snapshotDraft(row);
  if (fields.includes("description")) {
    row.completion_description = suggestion.proposed_description;
  }
  if (fields.includes("plan")) {
    row.next_quarter_plan = suggestion.proposed_plan;
  }
  return snapshot;
}

export function restoreSnapshot(row: PerfSelfEvalItem, snapshot: SelfEvalDraftSnapshot) {
  row.completion_description = snapshot.completion_description ?? "";
  row.next_quarter_plan = snapshot.next_quarter_plan ?? "";
}

export function suggestionHasUserContent(suggestion: EvaluationSelfDraftItem): boolean {
  return Boolean(suggestion.current_description?.trim());
}

/** 内嵌 AI 智评优先用模型润色文本，模型不可用时回退确定性事实草稿。 */
export function preferredDraftText(suggestion: EvaluationSelfDraftItem): string {
  return ((suggestion.narrative ?? "").trim() || suggestion.proposed_description).trim();
}
