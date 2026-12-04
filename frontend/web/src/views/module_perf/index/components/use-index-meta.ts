/**
 * 指标域下拉选项（指标管理 / 指标库 / 待确认指标库共用）。
 *
 * `/perf/index/meta` 返回类型、属性、分类与一级部门；三个页面与编辑弹窗共用同一份缓存，
 * 并发调用合并为一次请求，避免同一会话内重复拉取。
 */
import PerfIndexAPI, { type PerfIndexAttribute, type PerfIndexMeta } from "@/api/module_perf/index";

/** 指标类型为库内锁定字段：后端接口失败时仍可按标准 4 类录入 */
export const INDEX_TYPE_FALLBACK = ["战略指标", "财务指标", "业务指标", "团队管理指标"] as const;
export const INDEX_ATTRIBUTE_FALLBACK: PerfIndexAttribute[] = ["底限型", "权重指标", "红黑榜"];

const meta = ref<PerfIndexMeta>({ types: [], attributes: [], categories: [], depts: [] });
const loading = ref(false);
const error = ref<string | null>(null);

let loaded = false;
let inflight: Promise<void> | null = null;

export function useIndexMeta() {
  /** 筛选项：类型带计数，表单选项不带计数 */
  const typeFilterOptions = computed(() => {
    const items = meta.value.types.length
      ? meta.value.types
      : INDEX_TYPE_FALLBACK.map((label) => ({ label, count: 0 }));
    return items.map((item) => ({ label: `${item.label} (${item.count})`, value: item.label }));
  });
  const typeOptions = computed(() => {
    const labels = meta.value.types.length
      ? meta.value.types.map((item) => item.label)
      : [...INDEX_TYPE_FALLBACK];
    return labels.map((label) => ({ label, value: label }));
  });
  const attributeOptions = computed(() => {
    const items = meta.value.attributes.length ? meta.value.attributes : INDEX_ATTRIBUTE_FALLBACK;
    return items.map((item) => ({ label: item, value: item }));
  });
  const categoryOptions = computed(() =>
    meta.value.categories.map((item) => ({ label: item.label, value: item.label }))
  );
  const categoryFilterOptions = computed(() =>
    meta.value.categories.map((item) => ({
      label: `${item.label} (${item.count})`,
      value: item.label,
    }))
  );
  const deptOptions = computed(() =>
    meta.value.depts.map((item) => ({ label: item.label, value: item.value }))
  );

  async function load(force = false): Promise<void> {
    if (inflight) return inflight;
    if (loaded && !force) return;
    loading.value = true;
    error.value = null;
    inflight = (async () => {
      try {
        const res = await PerfIndexAPI.getIndexMeta();
        meta.value = res.data.data;
        loaded = true;
      } catch {
        error.value = "meta";
      } finally {
        loading.value = false;
        inflight = null;
      }
    })();
    return inflight;
  }

  return {
    meta,
    loading,
    error,
    typeOptions,
    typeFilterOptions,
    attributeOptions,
    categoryOptions,
    categoryFilterOptions,
    deptOptions,
    load,
    reload: () => load(true),
  };
}
