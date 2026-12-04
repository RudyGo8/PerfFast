/**
 * 指标废弃（提交删除审批申请）。
 *
 * 指标库与指标管理共用：废弃不会立即删除数据，而是生成一张删除审批单，
 * 审批通过后指标停用（仍可在指标库检索）。
 */
import PerfIndexAPI, { type PerfIndexItem } from "@/api/module_perf/index";
import { useUserStore } from "@stores";
import { ElMessage } from "element-plus";
import { useIndexFieldLabels } from "./index-labels";

export function useIndexWaste() {
  const { t } = useI18n();
  const labels = useIndexFieldLabels();
  const userStore = useUserStore();
  const wasteLoading = ref(false);

  /** 返回是否成功提交（用户取消或失败返回 false） */
  async function submitWaste(row: PerfIndexItem): Promise<boolean> {
    if (row.id == null || wasteLoading.value) return false;
    const direct = userStore.basicInfo.admin_privilege === true;
    wasteLoading.value = true;
    try {
      await confirmAction(
        t(
          direct
            ? "module_perf.index.labels.directWasteConfirm"
            : "module_perf.index.labels.wasteConfirm",
          { name: row.name || "—" }
        )
      );
      const res = await PerfIndexAPI.deleteIndex([Number(row.id)]);
      const count = res.data.data?.count ?? 0;
      if (count > 0)
        ElMessage.success(
          direct ? labels.value.directWasteSuccess : t("module_perf.index.management.deleted")
        );
      else ElMessage.warning(labels.value.wasteSkipped);
      return count > 0;
    } catch {
      // 失败提示由请求拦截器统一给出
      return false;
    } finally {
      wasteLoading.value = false;
    }
  }

  return { wasteLoading, submitWaste };
}
