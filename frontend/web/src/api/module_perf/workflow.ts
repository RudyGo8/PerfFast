import { request } from "@utils";

const API_PATH = "/perf/workflow";

/** 节点类型，与后端 `workflow_constants.NODE_TYPES` 一致 */
export type WorkflowNodeType =
  | "START"
  | "END"
  | "FILL"
  | "CONFIRM"
  | "APPROVAL"
  | "SIGN"
  | "CONDITION"
  | "PARALLEL"
  | "JOIN"
  | "CC"
  | "SERVICE";

/** SINGLE=单人；ANY=或签；ALL=会签 */
export type WorkflowApproveMode = "SINGLE" | "ANY" | "ALL";
export type WorkflowHandlerMode =
  | "USER"
  | "ROLE"
  | "DEPT_ROLE"
  | "PERIOD_ROLE"
  | "RELATION"
  | "SUBMITTER"
  | "BIZ_CREATOR"
  | "BUSINESS_OWNER"
  | "PREVIOUS_ASSIGNEE";
export type WorkflowDefinitionStatus = "draft" | "enabled" | "disabled";
export type WorkflowVersionStatus = "draft" | "published" | "archived";
export type WorkflowConditionOp =
  | "eq"
  | "ne"
  | "in"
  | "not_in"
  | "gt"
  | "gte"
  | "lt"
  | "lte"
  | "exists"
  | "empty";

/** 动态处理人规则：结构化配置，不执行表达式 */
export interface WorkflowHandlerRule {
  mode: WorkflowHandlerMode;
  user_ids?: number[];
  role_codes?: string[];
  relation?: string | null;
}

/** 条件叶子/条件组：禁止任意代码 */
export interface WorkflowCondition {
  field: string;
  op: WorkflowConditionOp;
  value?: unknown;
}

export interface WorkflowConditionGroup {
  logic: "all" | "any";
  conditions: Array<WorkflowCondition | WorkflowConditionGroup>;
}

export interface WorkflowVariable {
  name: string;
  type: "string" | "number" | "integer" | "boolean" | "date" | "datetime" | "enum";
  required?: boolean;
  default?: unknown;
  enum_values?: string[] | null;
}

export interface WorkflowNode {
  key: string;
  type: WorkflowNodeType;
  name: string;
  description?: string | null;
  handler?: WorkflowHandlerRule | null;
  approve_mode?: WorkflowApproveMode | null;
  reject_to?: string | null;
  skip_duplicate?: boolean;
  operations?: string[];
  fields?: string[];
  config?: Record<string, unknown>;
}

export interface WorkflowEdge {
  key: string;
  source: string;
  target: string;
  condition?: WorkflowCondition | WorkflowConditionGroup | null;
  is_default?: boolean;
  label?: string | null;
  priority?: number;
}

export interface WorkflowSettings {
  resubmit_policy?: "allow" | "deny";
  max_rounds?: number | null;
}

/** 流程定义文档（后端 `WorkflowDefinitionDocument`） */
export interface WorkflowDefinitionDocument {
  schema_version?: string;
  variables?: WorkflowVariable[];
  nodes: WorkflowNode[];
  edges: WorkflowEdge[];
  settings?: WorkflowSettings;
}

export type WorkflowVersionLayout = Record<string, { x: number; y: number }>;

export interface PerfWorkflowDefinition extends BaseType {
  code?: string;
  name?: string;
  biz_type?: string;
  description?: string | null;
  status?: WorkflowDefinitionStatus;
  latest_version_no?: number | null;
  published_version_no?: number | null;
}

export interface PerfWorkflowVersion extends BaseType {
  definition_id?: number;
  version_no?: number;
  status?: WorkflowVersionStatus;
  version_slot?: "draft" | "published" | null;
  schema_version?: string;
  definition_json?: WorkflowDefinitionDocument;
  layout_json?: WorkflowVersionLayout | null;
  checksum?: string | null;
  remark?: string | null;
  validation_result?: PerfWorkflowValidationResult | null;
  published_at?: string | null;
  published_id?: number | null;
  published_name?: string | null;
}

export interface PerfWorkflowVersionSummary extends BaseType {
  definition_id?: number;
  version_no?: number;
  status?: WorkflowVersionStatus;
  version_slot?: "draft" | "published" | null;
  schema_version?: string;
  checksum?: string | null;
  remark?: string | null;
  published_at?: string | null;
  published_id?: number | null;
  published_name?: string | null;
}

export interface PerfWorkflowDefinitionDetail extends PerfWorkflowDefinition {
  versions?: PerfWorkflowVersionSummary[];
}

export interface PerfWorkflowValidationIssue {
  code: string;
  message: string;
  node_key?: string | null;
  edge_key?: string | null;
}

export interface PerfWorkflowValidationResult {
  errors: PerfWorkflowValidationIssue[];
  warnings: PerfWorkflowValidationIssue[];
  publishable: boolean;
  issues?: PerfWorkflowValidationIssue[];
}

export interface PerfWorkflowDefinitionQuery extends PageQuery {
  code?: string;
  name?: string;
  biz_type?: string;
  status?: WorkflowDefinitionStatus;
}

export interface PerfWorkflowDefinitionForm extends BaseFormType {
  code?: string;
  name?: string;
  biz_type?: string;
  description?: string | null;
  definition_json?: WorkflowDefinitionDocument;
}

export interface PerfWorkflowVersionForm {
  definition_json: WorkflowDefinitionDocument;
  layout_json?: WorkflowVersionLayout | null;
  remark?: string | null;
}

const PerfWorkflowAPI = {
  listServiceKeys() {
    return request<ApiResponse<string[]>>({
      url: `${API_PATH}/service-keys`,
      method: "get",
    });
  },

  listDefinitions(query: PerfWorkflowDefinitionQuery) {
    return request<ApiResponse<PageResult<PerfWorkflowDefinition>>>({
      url: `${API_PATH}/definition/list`,
      method: "get",
      params: query,
    });
  },

  createDefinition(body: PerfWorkflowDefinitionForm) {
    return request<ApiResponse<PerfWorkflowDefinitionDetail>>({
      url: `${API_PATH}/definition/create`,
      method: "post",
      data: body,
    });
  },

  updateDefinition(id: number, body: Pick<PerfWorkflowDefinitionForm, "name" | "description">) {
    return request<ApiResponse<PerfWorkflowDefinitionDetail>>({
      url: `${API_PATH}/definition/update/${id}`,
      method: "put",
      data: body,
    });
  },

  getDefinition(id: number) {
    return request<ApiResponse<PerfWorkflowDefinitionDetail>>({
      url: `${API_PATH}/definition/${id}`,
      method: "get",
    });
  },

  listVersions(definitionId: number) {
    return request<ApiResponse<PerfWorkflowVersionSummary[]>>({
      url: `${API_PATH}/definition/${definitionId}/versions`,
      method: "get",
    });
  },

  createVersion(definitionId: number, remark?: string) {
    return request<ApiResponse<PerfWorkflowVersion>>({
      url: `${API_PATH}/definition/${definitionId}/versions`,
      method: "post",
      data: { remark },
    });
  },

  getVersion(id: number) {
    return request<ApiResponse<PerfWorkflowVersion>>({
      url: `${API_PATH}/version/${id}`,
      method: "get",
    });
  },

  saveDraft(id: number, body: PerfWorkflowVersionForm) {
    return request<ApiResponse<PerfWorkflowVersion>>({
      url: `${API_PATH}/version/${id}`,
      method: "put",
      data: body,
    });
  },

  validateVersion(id: number) {
    return request<ApiResponse<PerfWorkflowValidationResult>>({
      url: `${API_PATH}/version/${id}/validate`,
      method: "post",
    });
  },

  publishVersion(id: number) {
    return request<ApiResponse<PerfWorkflowVersion>>({
      url: `${API_PATH}/version/${id}/publish`,
      method: "post",
    });
  },

  enableDefinition(id: number) {
    return request<ApiResponse<PerfWorkflowDefinition>>({
      url: `${API_PATH}/definition/${id}/enable`,
      method: "post",
    });
  },

  disableDefinition(id: number) {
    return request<ApiResponse<PerfWorkflowDefinition>>({
      url: `${API_PATH}/definition/${id}/disable`,
      method: "post",
    });
  },
};

export default PerfWorkflowAPI;
