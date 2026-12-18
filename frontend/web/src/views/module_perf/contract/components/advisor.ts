import type { ContractTargetAttribute, PerfContractTargetItem } from "@/api/module_perf/contract";

type Row = Partial<PerfContractTargetItem>;
export const manualTypes = ["财务指标", "业务指标", "团队管理指标"] as const;
export const attributes = ["权重指标", "底限型指标", "红黑榜"] as const;

/** 自主新增非库指标弹窗的 6 个必填字段 */
export interface ManualTargetForm {
  index_type: string;
  index_name: string;
  measure_dimension: string;
  attribute: ContractTargetAttribute;
  annual_target: string;
  data_source_dept: string;
}
export const normalizedName = (value?: string | null) =>
  value?.replace(/\s+/g, "").toLowerCase() ?? "";
const isTeam = (row: Row) =>
  ["团队管理指标", "团队管理与个人成长指标"].includes(row.index_type ?? "");
const weighted = (row: Row) => !row.attribute || row.attribute === "权重指标";
export interface AdoptionPolicy {
  types: readonly string[];
  library: boolean;
  manual: boolean;
  dimension: boolean;
}

/** 整批通过才追加。空权重保留给编制人，不替用户分配。 */
export function adoptionIssue(current: Row[], selected: Row[], policy: AdoptionPolicy) {
  const names = new Set(current.map((row) => normalizedName(row.index_name)));
  const ids = new Set(current.map((row) => String(row.index_library_id || "")).filter(Boolean));
  // 用百分之一为单位计算，避免多项小数相加的浮点误差。
  let total = 0;
  let team = 0;
  for (const row of current.filter(weighted)) {
    const weight = Number(row.weight || 0);
    if (!Number.isFinite(weight) || weight < 0) return "invalidWeight";
    total += Math.round(weight * 100);
    if (isTeam(row)) team += Math.round(weight * 100);
  }
  for (const row of selected) {
    const name = normalizedName(row.index_name);
    const id = String(row.index_library_id || "");
    const library = row.source === "library";
    if (
      !name ||
      (!!row.measure_dimension && !policy.dimension) ||
      (library ? !policy.library || !id : !policy.manual || row.source !== "manual") ||
      !policy.types.includes(row.index_type ?? "") ||
      !manualTypes.some((t) => t === row.index_type)
    )
      return "adoptSkipped";
    if (names.has(name) || (id && ids.has(id))) return "alreadyInDraft";
    names.add(name);
    if (id) ids.add(id);
    if (!row.attribute || !attributes.includes(row.attribute)) return "invalidAttribute";
    const raw = String(row.weight ?? "").trim();
    const weight = Math.round(Number(raw) * 100);
    if (raw && !/^\d+(?:\.\d{1,2})?$/.test(raw)) return "invalidWeight";
    if (!weighted(row)) {
      if (weight !== 0) return "invalidAttribute";
      continue;
    }
    // 每个待填写项至少需要保留一个可填的最小单位，不写回草稿。
    total += raw ? weight : 1;
    if ((raw && weight <= 0) || total > 10000) return "invalidWeight";
    if (isTeam(row)) {
      team += raw ? weight : 1;
      if (team > 1000) return "teamLimit";
    }
  }
  return "";
}
