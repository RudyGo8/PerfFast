import { request } from "@utils";

const API_PATH = "/ai/knowledge";

export type KnowledgeScope = "org" | "dept" | "personal";
export type KnowledgeStatus = "draft" | "effective" | "superseded" | "expired";
export type KnowledgeSensitivity = "public" | "internal" | "restricted";

export interface KnowledgeDocument {
  document_id: string;
  title: string;
  filename: string;
  file_type: string;
  file_size: number;
  category: string;
  doc_no: string;
  version_label: string;
  effective_date: string;
  expiry_date: string;
  status: KnowledgeStatus;
  is_current: boolean;
  scope_type: KnowledgeScope;
  scope_ids: number[];
  required_permissions: string[];
  sensitivity: KnowledgeSensitivity;
  parse_status: "pending" | "running" | "indexed" | "failed";
  parse_error: string;
  parse_warnings: string[];
  parser: string;
  page_count: number;
  clause_count: number;
  char_count: number;
  vector_indexed: boolean;
  indexed_at: string;
  superseded_by: string;
  created_by: number;
  created_time: string;
  updated_time: string;
}

export interface KnowledgeDocumentMeta {
  title?: string;
  category?: string;
  doc_no?: string;
  version_label?: string;
  effective_date?: string | null;
  expiry_date?: string | null;
  status?: KnowledgeStatus;
  is_current?: boolean;
  scope_type?: KnowledgeScope;
  scope_ids?: number[];
  required_permissions?: string[];
  sensitivity?: KnowledgeSensitivity;
  supersedes?: string;
}

export interface KnowledgeClause {
  clause_id: string;
  seq: number;
  clause_no: string;
  section_path: string;
  page_number: number;
  location: string;
  text: string;
}

export interface KnowledgeHit {
  document_id: string;
  clause_id: string;
  title: string;
  filename: string;
  category: string;
  version_label: string;
  effective_date: string;
  clause_no: string;
  section_path: string;
  page_number: number;
  location: string;
  text: string;
  score: number;
  indexed_at: string;
}

export interface KnowledgeSearchResult {
  hits: KnowledgeHit[];
  sources: string[];
  conflicts: { category: string; documents: Record<string, unknown>[] }[];
  trace: Record<string, unknown>;
}

export interface KnowledgeUploadResult {
  document_id: string;
  clauses: number;
  warnings: string[];
  vector_indexed: boolean;
  degraded: string;
  task_id: string;
  status: string;
}

export const KnowledgeAPI = {
  /** 制度文档清单（只返回当前身份可见/可管理的文档） */
  list(params: { category?: string; status?: string; keyword?: string } = {}) {
    return request<ApiResponse<{ documents: KnowledgeDocument[] }>>({
      url: `${API_PATH}/documents`,
      method: "get",
      params,
    });
  },

  detail(documentId: string) {
    return request<ApiResponse<KnowledgeDocument>>({
      url: `${API_PATH}/documents/${encodeURIComponent(documentId)}`,
      method: "get",
    });
  },

  clauses(documentId: string, page = 1, size = 30) {
    return request<ApiResponse<{ items: KnowledgeClause[]; total: number }>>({
      url: `${API_PATH}/documents/${encodeURIComponent(documentId)}/clauses`,
      method: "get",
      params: { page, size },
    });
  },

  /** 上传并入库；大文件返回 task_id，需轮询任务进度 */
  upload(file: File, meta: KnowledgeDocumentMeta, { publishNew = false } = {}) {
    const form = new FormData();
    form.append("file", file);
    form.append("meta", JSON.stringify(meta));
    if (publishNew) form.append("publish_new", "true");
    return request<ApiResponse<KnowledgeUploadResult>>({
      url: `${API_PATH}/documents`,
      method: "post",
      data: form,
      headers: { "Content-Type": "multipart/form-data" },
    });
  },

  update(documentId: string, meta: KnowledgeDocumentMeta) {
    return request<ApiResponse<KnowledgeDocument>>({
      url: `${API_PATH}/documents/${encodeURIComponent(documentId)}`,
      method: "put",
      data: meta,
    });
  },

  reindex(documentId: string) {
    return request<ApiResponse<KnowledgeUploadResult>>({
      url: `${API_PATH}/documents/${encodeURIComponent(documentId)}/reindex`,
      method: "post",
    });
  },

  remove(documentId: string) {
    return request<ApiResponse<{ document_id: string; deleted: boolean }>>({
      url: `${API_PATH}/documents/${encodeURIComponent(documentId)}`,
      method: "delete",
    });
  },

  task(taskId: string) {
    return request<
      ApiResponse<{ task_id: string; document_id: string; status: string; error: string }>
    >({
      url: `${API_PATH}/tasks/${encodeURIComponent(taskId)}`,
      method: "get",
    });
  },

  /** 制度原文检索（与 AI 智汇共用同一套权限过滤） */
  search(data: { query: string; top_k?: number; category?: string }) {
    return request<ApiResponse<KnowledgeSearchResult>>({
      url: `${API_PATH}/search`,
      method: "post",
      data,
    });
  },
};
