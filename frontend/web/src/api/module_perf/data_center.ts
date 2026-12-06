import { request } from "@utils";

const API_PATH = "/perf/data-center";

/** 数据域 key；后端目录固定四个域 */
export type DataDomain = "index_library" | "contract" | "org_performance" | "feishu_org";

export type DataSourceProvider = "internal" | "feishu_push" | "feishu_bitable";

export type DataFreshness = "fresh" | "stale" | "never" | "failed";

export type SnapshotStatus = "completed" | "partial" | "failed";

export type SnapshotTrigger = "manual" | "sync";

export type QualityStatus = "open" | "resolved" | "ignored";

export type QualitySeverity = "high" | "medium" | "low";

export interface DataDomainStatus {
  domain: DataDomain;
  provider: DataSourceProvider;
  sync_mode: "aggregate" | "status";
  route: string;
  source_id?: number | null;
  source_name?: string | null;
  enabled: boolean;
  last_snapshot_at?: string | null;
  last_success_at?: string | null;
  last_error?: string | null;
  latest_batch?: string | null;
  record_count?: number | null;
  freshness: DataFreshness;
  open_issues: number;
  stale_after_hours: number;
}

export interface DataCenterSummary {
  domain_total: number;
  fresh_count: number;
  stale_count: number;
  open_issue_count: number;
  last_sync_at?: string | null;
}

export interface DataCenterStatus {
  summary: DataCenterSummary;
  domains: DataDomainStatus[];
}

export interface DataSnapshotItem extends BaseType {
  domain: DataDomain;
  source_id?: number | null;
  batch_no: string;
  trigger: SnapshotTrigger;
  status: SnapshotStatus;
  captured_at: string;
  record_count: number;
  checksum: string;
  metrics: Record<string, any>;
  diff_json?: Array<{ key: string; before: any; after: any; delta?: number | null }> | null;
  max_business_at?: string | null;
  error?: string | null;
  operator_id?: number | null;
  operator_name?: string;
  duration_ms: number;
}

export interface SnapshotQuery extends PageQuery {
  domain?: DataDomain;
  status?: SnapshotStatus;
  trigger?: SnapshotTrigger;
  keyword?: string;
  start_time?: string;
  end_time?: string;
}

export interface DataSourceItem extends BaseType {
  name: string;
  domain: DataDomain;
  provider: DataSourceProvider;
  is_builtin: boolean;
  source_url?: string;
  base_token?: string | null;
  table_id?: string | null;
  view_id?: string | null;
  field_mapping: Record<string, string>;
  config_json: Record<string, any>;
  sync_interval_seconds: number;
  enabled: boolean;
  is_primary: boolean;
  revision: number;
  last_attempt_at?: string | null;
  last_success_at?: string | null;
  last_error?: string | null;
  note?: string | null;
}

export interface DataSourceForm extends BaseFormType {
  name?: string;
  domain?: DataDomain;
  provider?: DataSourceProvider;
  source_url?: string;
  base_token?: string | null;
  table_id?: string | null;
  view_id?: string | null;
  field_mapping?: Record<string, string>;
  config_json?: Record<string, any>;
  sync_interval_seconds?: number;
  enabled?: boolean;
  is_primary?: boolean;
  note?: string | null;
}

export interface DataSourceQuery extends PageQuery {
  domain?: DataDomain;
  provider?: DataSourceProvider;
  enabled?: boolean;
  keyword?: string;
}

export interface DataSourceValidation {
  valid: boolean;
  record_count: number;
  message: string;
}

export interface QualityIssueItem extends BaseType {
  domain: DataDomain;
  rule_code: string;
  severity: QualitySeverity;
  target_type: string;
  target_id: string;
  target_name?: string | null;
  detail: string;
  status: QualityStatus;
  first_seen_at: string;
  last_seen_at: string;
  resolved_at?: string | null;
  resolved_id?: number | null;
  resolved_name?: string | null;
  resolution_note?: string | null;
}

export interface QualityIssueQuery extends PageQuery {
  domain?: DataDomain;
  rule_code?: string;
  severity?: QualitySeverity;
  status?: QualityStatus;
  keyword?: string;
}

export interface QualitySummary {
  open_count: number;
  high_count: number;
  medium_count: number;
  low_count: number;
  resolved_count: number;
  ignored_count: number;
  by_domain: Partial<Record<DataDomain, number>>;
  last_scan_at?: string | null;
  last_scan_domain?: string | null;
}

export interface QualityScanResult {
  scan_id: number;
  domain: string;
  issue_count: number;
  new_count: number;
  resolved_count: number;
  duration_ms: number;
}

const PerfDataCenterAPI = {
  getStatus() {
    return request<ApiResponse<DataCenterStatus>>({
      url: `${API_PATH}/status`,
      method: "get",
    });
  },

  getSyncHistory(query: SnapshotQuery) {
    return request<ApiResponse<PageResult<DataSnapshotItem>>>({
      url: `${API_PATH}/sync/history`,
      method: "get",
      params: query,
    });
  },

  sync(domain: DataDomain) {
    return request<ApiResponse<DataSnapshotItem>>({
      url: `${API_PATH}/sync`,
      method: "post",
      data: { domain },
    });
  },

  listSnapshots(query: SnapshotQuery) {
    return request<ApiResponse<PageResult<DataSnapshotItem>>>({
      url: `${API_PATH}/snapshots`,
      method: "get",
      params: query,
    });
  },

  getSnapshot(id: number) {
    return request<ApiResponse<DataSnapshotItem>>({
      url: `${API_PATH}/snapshots/${id}`,
      method: "get",
    });
  },

  createSnapshot(domain: DataDomain) {
    return request<ApiResponse<DataSnapshotItem>>({
      url: `${API_PATH}/snapshots`,
      method: "post",
      data: { domain },
    });
  },

  getQualitySummary() {
    return request<ApiResponse<QualitySummary>>({
      url: `${API_PATH}/quality/summary`,
      method: "get",
    });
  },

  listQualityIssues(query: QualityIssueQuery) {
    return request<ApiResponse<PageResult<QualityIssueItem>>>({
      url: `${API_PATH}/quality/issues`,
      method: "get",
      params: query,
    });
  },

  scanQuality(domain?: DataDomain) {
    return request<ApiResponse<QualityScanResult>>({
      url: `${API_PATH}/quality/scan`,
      method: "post",
      data: domain ? { domain } : {},
    });
  },

  resolveIssue(id: number, note = "") {
    return request<ApiResponse<QualityIssueItem>>({
      url: `${API_PATH}/quality/issues/${id}/resolve`,
      method: "post",
      data: { note },
    });
  },

  ignoreIssue(id: number, note = "") {
    return request<ApiResponse<QualityIssueItem>>({
      url: `${API_PATH}/quality/issues/${id}/ignore`,
      method: "post",
      data: { note },
    });
  },

  listSources(query: DataSourceQuery) {
    return request<ApiResponse<PageResult<DataSourceItem>>>({
      url: `${API_PATH}/sources`,
      method: "get",
      params: query,
    });
  },

  createSource(body: DataSourceForm) {
    return request<ApiResponse<DataSourceItem>>({
      url: `${API_PATH}/sources`,
      method: "post",
      data: body,
    });
  },

  updateSource(id: number, body: DataSourceForm) {
    return request<ApiResponse<DataSourceItem>>({
      url: `${API_PATH}/sources/${id}`,
      method: "put",
      data: body,
    });
  },

  deleteSource(id: number) {
    return request<ApiResponse>({
      url: `${API_PATH}/sources/${id}`,
      method: "delete",
    });
  },

  validateSource(id: number) {
    return request<ApiResponse<DataSourceValidation>>({
      url: `${API_PATH}/sources/${id}/validate`,
      method: "post",
    });
  },
};

export default PerfDataCenterAPI;
