/** 数据中心四页共用的域/状态/指标/规则文案映射。 */
import type {
  DataDomain,
  DataFreshness,
  QualitySeverity,
  QualityStatus,
  SnapshotStatus,
  SnapshotTrigger,
} from "@/api/module_perf/data_center";

export const DATA_DOMAIN_KEYS: DataDomain[] = [
  "index_library",
  "contract",
  "org_performance",
  "feishu_org",
];

export const DATA_DOMAIN_ROUTES: Record<DataDomain, string> = {
  index_library: "/index/library",
  contract: "/contract/summary",
  org_performance: "/review/summary",
  feishu_org: "/perf-system/feishu-dept",
};

export const QUALITY_RULE_CODES = [
  "index_missing_required",
  "index_duplicate_name",
  "index_source_dept_invalid",
  "contract_missing_targets",
  "contract_target_missing_index_ref",
  "summary_calibrated_without_review",
  "summary_without_snapshot",
  "demo_summary_leak",
  "test_dept_leak",
  "feishu_member_count_missing",
  "feishu_sync_stale",
] as const;

export function useDataCenterLabels() {
  const { t } = useI18n();

  const domainOptions = computed(() =>
    DATA_DOMAIN_KEYS.map((value) => ({
      value,
      label: t(`module_perf.dataCenter.domains.${value}`),
    }))
  );

  const domainLabel = (domain: string) => {
    const key = `module_perf.dataCenter.domains.${domain}`;
    const label = t(key);
    return label === key ? domain : label;
  };
  const providerLabel = (provider: string) => t(`module_perf.dataCenter.providers.${provider}`);
  const freshnessLabel = (status: DataFreshness) => t(`module_perf.dataCenter.freshness.${status}`);
  const snapshotStatusLabel = (status: SnapshotStatus) =>
    t(`module_perf.dataCenter.snapshotStatus.${status}`);
  const triggerLabel = (trigger: SnapshotTrigger) => t(`module_perf.dataCenter.trigger.${trigger}`);
  const qualityStatusLabel = (status: QualityStatus) =>
    t(`module_perf.dataCenter.qualityStatus.${status}`);
  const severityLabel = (severity: QualitySeverity) =>
    t(`module_perf.dataCenter.severity.${severity}`);
  const ruleLabel = (code: string) => {
    const key = `module_perf.dataCenter.rules.${code}`;
    const label = t(key);
    return label === key ? code : label;
  };
  const metricLabel = (key: string) => {
    const labelKey = `module_perf.dataCenter.metrics.${key}`;
    const label = t(labelKey);
    return label === labelKey ? key : label;
  };

  const freshnessTagType = (status: DataFreshness) =>
    status === "fresh"
      ? "success"
      : status === "failed"
        ? "danger"
        : status === "stale"
          ? "warning"
          : "info";
  const snapshotTagType = (status: SnapshotStatus) =>
    status === "completed" ? "success" : status === "partial" ? "warning" : "danger";
  const severityTagType = (severity: QualitySeverity) =>
    severity === "high" ? "danger" : severity === "medium" ? "warning" : "info";
  const qualityTagType = (status: QualityStatus) =>
    status === "open" ? "warning" : status === "resolved" ? "success" : "info";

  return {
    domainOptions,
    domainLabel,
    providerLabel,
    freshnessLabel,
    snapshotStatusLabel,
    triggerLabel,
    qualityStatusLabel,
    severityLabel,
    ruleLabel,
    metricLabel,
    freshnessTagType,
    snapshotTagType,
    severityTagType,
    qualityTagType,
  };
}

/** 指标 key 的展示层级：by_* 作为分组标题，其余作为普通值。 */
export function metricEntries(metrics: Record<string, any>) {
  const groups: Array<{ key: string; value: Record<string, number> }> = [];
  const scalars: Array<{ key: string; value: any }> = [];
  for (const [key, value] of Object.entries(metrics)) {
    if (value && typeof value === "object" && !Array.isArray(value)) groups.push({ key, value });
    else scalars.push({ key, value });
  }
  return { groups, scalars };
}

export function shortChecksum(checksum?: string | null): string {
  if (!checksum) return "—";
  return checksum.length > 12 ? `${checksum.slice(0, 12)}…` : checksum;
}
