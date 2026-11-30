/**
 * 评价域周期 / 部门下拉选项（自评、初评、得分评审、述职、互评、汇总共用）。
 *
 * 数据来自 `/perf/review/options`：周期全量 + 当前用户可访问部门。
 * 默认周期优先 `26H1`（当前演示数据所在周期），否则取列表首个；默认部门取首个。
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
      periods.value.find((item) => item.period_code === "26H1")?.period_code ??
      periods.value[0]?.period_code ??
      ""
    );
  }

  function deptName(deptId?: number | null): string {
    if (!deptId) return "—";
    return depts.value.find((item) => item.id === deptId)?.name ?? `#${deptId}`;
  }

  return { periods, depts, loading, loaded, loadOptions, defaultPeriodCode, deptName };
}
