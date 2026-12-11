/**
 * 评价域周期 / 部门下拉选项（自评、初评、得分评审、述职、互评、汇总共用）。
 *
 * 数据来自 `/perf/review/options`：周期全量 + 当前用户可访问部门。
 * 默认周期取后端标记的当前周期（`is_current`），无当前周期时回退列表首个；默认部门取首个。
 */
import PerfReviewAPI, {
  type PerfReviewDeptOption,
  type PerfReviewPeriodOption,
} from "@/api/module_perf/review";

export function useReviewOptions() {
  const periods = ref<PerfReviewPeriodOption[]>([]);
  const depts = ref<PerfReviewDeptOption[]>([]);
  const loading = ref(false);
  const loaded = ref(false);

  async function loadOptions() {
    if (loading.value) return;
    loading.value = true;
    try {
      const res = await PerfReviewAPI.options();
      periods.value = res.data.data?.periods ?? [];
      depts.value = res.data.data?.depts ?? [];
      loaded.value = true;
    } finally {
      loading.value = false;
    }
  }

  function defaultPeriodCode(): string {
    return (
      periods.value.find((item) => item.is_current)?.period_code ??
      periods.value[0]?.period_code ??
      ""
    );
  }

  function deptName(deptId?: number | null): string {
    if (!deptId) return "—";
    return depts.value.find((item) => item.id === deptId)?.name ?? `#${deptId}`;
  }

  /** 完整周期名（带编码），用于宽度充足的上下文栏/工具栏。 */
  function periodLabel(item: PerfReviewPeriodOption): string {
    return `${item.name || item.period_code} (${item.period_code})`;
  }

  /** 紧凑周期名（26H2 · 下半年），用于左侧窄筛选栏。 */
  function periodShortLabel(item: PerfReviewPeriodOption): string {
    const shortName = item.name.replace(/^\d{4}年/, "") || item.name;
    return `${item.period_code} · ${shortName}`;
  }

  return {
    periods,
    depts,
    loading,
    loaded,
    loadOptions,
    defaultPeriodCode,
    deptName,
    periodLabel,
    periodShortLabel,
  };
}
