import { request } from "@utils";

const MEMORY_PATH = "/ai/memory";

export type MemoryKind = "episodic" | "semantic" | "procedural";
export type MemoryScope = "personal" | "dept" | "org";
export type MemoryStatus =
  | "candidate"
  | "active"
  | "stale"
  | "expired"
  | "superseded"
  | "revoked"
  | "rejected";

export interface MemoryItem {
  id: number;
  memory_id: string;
  kind: MemoryKind;
  scope: MemoryScope;
  owner_id: number;
  dept_id?: number | null;
  title: string;
  content: string;
  structured: Record<string, unknown>;
  identity: Record<string, unknown>;
  source_type: string;
  source_ref: Record<string, unknown>;
  source_version: string;
  trust_level: string;
  status: MemoryStatus;
  required_permissions: string[];
  confirmed_by?: number | null;
  confirmed_at?: string | null;
  expires_at?: string | null;
  version: number;
  superseded_by?: string | null;
  keywords: string;
  use_count: number;
  last_used_at?: string | null;
  audit: Record<string, unknown>[];
  created_time: string;
  updated_time: string;
}

export interface MemoryQuery {
  page_no?: number;
  page_size?: number;
  kind?: MemoryKind;
  scope?: MemoryScope;
  status?: MemoryStatus;
  keyword?: string;
}

export interface MemoryForm {
  title: string;
  content: string;
}

export interface MemoryStats {
  total: number;
  candidate: number;
  active: number;
  by_scope: Record<string, number>;
  by_kind: Record<string, number>;
}

const AiMemoryAPI = {
  list(query: MemoryQuery) {
    return request<ApiResponse<PageResult<MemoryItem>>>({
      url: `${MEMORY_PATH}/list`,
      method: "get",
      params: query,
    });
  },
  detail(memoryId: string) {
    return request<ApiResponse<MemoryItem>>({
      url: `${MEMORY_PATH}/detail/${memoryId}`,
      method: "get",
    });
  },
  stats() {
    return request<ApiResponse<MemoryStats>>({
      url: `${MEMORY_PATH}/stats`,
      method: "get",
    });
  },
  createCandidate(body: {
    content: string;
    title?: string;
    kind?: MemoryKind;
    scope?: MemoryScope;
  }) {
    return request<ApiResponse<MemoryItem>>({
      url: `${MEMORY_PATH}/candidate`,
      method: "post",
      data: body,
    });
  },
  confirm(ids: string[]) {
    return request<ApiResponse<MemoryItem[]>>({
      url: `${MEMORY_PATH}/confirm`,
      method: "post",
      data: { ids },
    });
  },
  revoke(ids: string[], reason = "") {
    return request<ApiResponse<number>>({
      url: `${MEMORY_PATH}/revoke`,
      method: "post",
      data: { ids, reason },
    });
  },
  update(memoryId: string, body: MemoryForm) {
    return request<ApiResponse<MemoryItem>>({
      url: `${MEMORY_PATH}/update/${memoryId}`,
      method: "put",
      data: body,
    });
  },
  remove(ids: string[]) {
    return request<ApiResponse<number>>({
      url: `${MEMORY_PATH}/delete`,
      method: "delete",
      data: { ids },
    });
  },
  expire() {
    return request<ApiResponse<number>>({
      url: `${MEMORY_PATH}/expire`,
      method: "post",
    });
  },
};

export default AiMemoryAPI;
