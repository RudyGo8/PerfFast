/**
 * 绩效业务公共枚举（与 backend/app/modules/perf/constants.py 一一对应，不要改名）。
 */

/** 业务角色码 */
export const PERF_ROLE_CODES = [
  "hrbp",
  "dept_head",
  "editor",
  "emt",
  "contract_party_a",
  "coo",
  "ceo",
  "president_office_ops",
  "data_provider",
  "index_collab",
  "finance",
  "strategy_admin",
] as const;

export type PerfRoleCode = (typeof PERF_ROLE_CODES)[number];

/** 系统角色下拉选项中需要排除的绩效角色编码 */
export const PERF_ROLE_CODE_SET: ReadonlySet<string> = new Set(PERF_ROLE_CODES);

/** 字段权限级别，权重 hidden(0) < read(1) < edit(2) */
export type FieldPermissionLevel = "hidden" | "read" | "edit";

/** 字段权限授权对象类型 */
export type FieldPermissionTargetType = "role" | "user";

/** 编制授权模块码 */
export type EditorAuthModule =
  | "contract"
  | "self_evaluation"
  | "data_collection"
  | "quarterly_tracking";

/** 排期任务状态 */
export type ScheduleStatus = "not_started" | "in_progress" | "completed" | "overdue";

/** 业务对象编码（字段权限） */
export type FieldPermissionObjectCode =
  | "contract_target"
  | "self_evaluation"
  | "score_review"
  | "data_collection"
  | "perf_summary";
