/**
 * 指标废弃（提交删除审批申请）。
 *
 * 指标库与指标管理共用：废弃不会立即删除数据，而是生成一张删除审批单，
 * 审批通过后指标停用（仍可在指标库检索）。废弃原因必填，随审批单留痕。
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

  /** 提交成功返回申请单号；无权限/失败/被跳过返回 null */
  async function submitWaste(row: PerfIndexItem, reason: string): Promise<string | null> {
    if (row.id == null || wasteLoading.value) return null;
    const direct = userStore.basicInfo.admin_privilege === true;
    wasteLoading.value = true;
    try {
      const res = await PerfIndexAPI.deleteIndex([Number(row.id)], reason.trim());
      const data = res.data.data;
      const count = data?.count ?? 0;
      if (count > 0) {
        ElMessage.success(
          direct ? labels.value.directWasteSuccess : t("module_perf.index.management.deleted")
        );
        return data?.change_nos?.[0] ?? "";
      }
      ElMessage.warning(labels.value.wasteSkipped);
      return null;
    } catch {
      // 失败提示由请求拦截器统一给出
      return null;
    } finally {
      wasteLoading.value = false;
    }
  }

  return { wasteLoading, submitWaste };
}
