import { request } from "@utils";

export const MAPPING_FIELDS = [
  "type",
  "system",
  "department",
  "bp",
  "dept_head",
  "dept_head_employee_no",
  "emt",
  "contract_party_a",
] as const;

export const MAPPING_ROLES = ["hrbp", "dept_head", "emt", "contract_party_a"] as const;

export type MappingField = (typeof MAPPING_FIELDS)[number];
export type MappingRole = (typeof MAPPING_ROLES)[number];
export type MappingRow = Record<MappingField, string> & {
  user_ids?: Partial<Record<MappingRole, number>>;
  identities?: Partial<Record<MappingRole, string>>;
};

export interface MappingUserOption {
  id: number;
  name: string;
  employee_no?: string | null;
}

export interface MappingGrant {
  dept_id: number;
  department: string;
  user_id: number;
  user_name: string;
  role_code: MappingRole;
}

export interface MappingPeriod {
  status?: number;
  id: number;
  period_code: string;
  name: string;
  is_current?: boolean;
}

export interface MappingResult {
  rows: MappingRow[];
  grants: MappingGrant[];
  can_write?: boolean;
  /** 该周期是否已确认过人员映射；已确认但责任字段全空时 grants 为空 */
  confirmed?: boolean;
}

export interface MappingPreview extends MappingResult {
  added: MappingGrant[];
  removed: MappingGrant[];
  issues: { row: number; field: string; code: string; message: string }[];
  preview_token: string;
  can_confirm: boolean;
}

const API_PATH = "/perf/org-mapping";

export const OrgMappingAPI = {
  periods() {
    return request<ApiResponse<MappingPeriod[]>>({ url: `${API_PATH}/periods`, method: "get" });
  },
  userOptions() {
    return request<ApiResponse<MappingUserOption[]>>({
      url: `${API_PATH}/user-options`,
      method: "get",
    });
  },
  list(period: number) {
    return request<ApiResponse<MappingResult>>({ url: `${API_PATH}/${period}`, method: "get" });
  },
  importPreview(period: number, file: File) {
    const data = new FormData();
    data.append("file", file);
    return request<ApiResponse<MappingPreview>>({
      url: `${API_PATH}/${period}/import-preview`,
      method: "post",
      data,
    });
  },
  preview(period: number, rows: MappingRow[]) {
    return request<ApiResponse<MappingPreview>>({
      url: `${API_PATH}/${period}/preview`,
      method: "post",
      data: { rows },
    });
  },
  confirm(period: number, preview: MappingPreview) {
    return request<ApiResponse<MappingResult>>({
      url: `${API_PATH}/${period}/confirm`,
      method: "post",
      data: { rows: preview.rows, preview_token: preview.preview_token },
    });
  },
};
