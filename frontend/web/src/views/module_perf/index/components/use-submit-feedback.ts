/**
 * 指标申请提交后的统一反馈：提示单号，并提供一键跳转「指标审批中心」。
 * 新增/变更/废弃共用；管理员直通（已生效）不弹此框。
 */
import { ElMessageBox } from "element-plus";

export function useSubmitFeedback() {
  const { t } = useI18n();
  const router = useRouter();

  async function notifySubmitted(changeNo?: string | null) {
    try {
      await ElMessageBox.confirm(
        changeNo
          ? t("module_perf.index.labels.submittedWithNo", { no: changeNo })
          : t("module_perf.index.labels.submitted"),
        t("module_perf.index.labels.submittedTitle"),
        {
          confirmButtonText: t("module_perf.index.labels.goApprovalCenter"),
          cancelButtonText: t("module_perf.index.labels.stayHere"),
          type: "success",
        }
      );
      void router.push("/index/change-approval");
    } catch {
      // 用户选择留在本页
    }
  }

  return { notifySubmitted };
}
