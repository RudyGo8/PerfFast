import { request } from "@utils";

const API_PATH = "/perf/profile";

/** 档案作用域：personal 个人 / dept 部门 */
export type PerfProfileScope = "personal" | "dept";

/** 档案状态：active 生效 / expired 已过期 / archived 已失效 */
export type PerfProfileStatus = "active" | "expired" | "archived";

/** 档案结构化字段（个人与部门共用，未填写的字段留空） */
export interface PerfProfileContent {
  /** 岗位职责 / 部门职责 */
  duty: string;
  /** 工作目标 / 关键业务目标 */
  goals: string;
  /** 业务关注方向 */
  focus: string;
  /** 历史工作经验 */
  experience: string;
  /** 核心业务流程 */
  processes: string;
  /** 战略承接 */
  strategy: string;
}

export interface PerfProfile {
  id: number;
  profile_id: string;
  scope_type: PerfProfileScope;
  owner_id: number;
  dept_id: number | null;
  title: string;
  summary: string;
  content: PerfProfileContent;
  status: PerfProfileStatus;
  version: number;
  is_current: boolean;
  effective_date: string | null;
  expires_at: string | null;
  required_permissions: string[];
  document_ids: string[];
  created_by: number;
  created_time: string | null;
  updated_time: string | null;
}

export interface PerfProfileQuery {
  page_no: number;
  page_size: number;
  scope_type?: PerfProfileScope;
  status?: PerfProfileStatus;
  keyword?: string;
}

export interface PerfProfileCreateBody {
  scope_type: PerfProfileScope;
  dept_id?: number;
  owner_id?: number;
  title: string;
  summary?: string;
  content: PerfProfileContent;
  effective_date?: string;
  expires_at?: string;
  required_permissions?: string[];
  document_ids?: string[];
}

export interface PerfProfileUpdateBody {
  title?: string;
  summary?: string;
  content?: PerfProfileContent;
  status?: PerfProfileStatus;
  effective_date?: string;
  expires_at?: string;
  required_permissions?: string[];
  document_ids?: string[];
}

export const PerfProfileAPI = {
  list(query: PerfProfileQuery) {
    return request<ApiResponse<PageResult<PerfProfile>>>({
      url: `${API_PATH}/list`,
      method: "get",
      params: query,
    });
  },

  detail(profileId: string) {
    return request<ApiResponse<PerfProfile>>({
      url: `${API_PATH}/detail/${profileId}`,
      method: "get",
    });
  },

  create(body: PerfProfileCreateBody) {
    return request<ApiResponse<PerfProfile>>({
      url: `${API_PATH}/create`,
      method: "post",
      data: body,
    });
  },

  update(profileId: string, body: PerfProfileUpdateBody) {
    return request<ApiResponse<PerfProfile>>({
      url: `${API_PATH}/${profileId}`,
      method: "put",
      data: body,
    });
  },

  archive(profileId: string) {
    return request<ApiResponse<PerfProfile>>({
      url: `${API_PATH}/${profileId}/archive`,
      method: "post",
    });
  },

  deleteProfile(profileId: string) {
    return request<ApiResponse<{ profile_id: string }>>({
      url: `${API_PATH}/${profileId}`,
      method: "delete",
    });
  },

  attach(profileId: string, documentId: string) {
    return request<ApiResponse<PerfProfile>>({
      url: `${API_PATH}/${profileId}/attach`,
      method: "post",
      data: { document_id: documentId },
    });
  },

  detach(profileId: string, documentId: string) {
    return request<ApiResponse<PerfProfile>>({
      url: `${API_PATH}/${profileId}/detach`,
      method: "post",
      data: { document_id: documentId },
    });
  },
};

export default PerfProfileAPI;
