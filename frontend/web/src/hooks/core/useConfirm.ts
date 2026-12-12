/**
 * 确认弹窗 —— 封装 ElMessageBox.confirm 常用配置
 */

import { ElMessageBox } from "element-plus";
import { $t } from "@/locales";

/** 删除确认 */
export async function confirmDelete(message = $t("shared.hooks.msg.deleteConfirm")): Promise<void> {
  await ElMessageBox.confirm(message, $t("shared.hooks.msg.warning"), {
    confirmButtonText: $t("common.confirm"),
    cancelButtonText: $t("common.cancel"),
    type: "warning",
  });
}

/** 批量删除确认 */
export async function confirmBatchDelete(count: number, names?: string[]): Promise<void> {
  const detail = names?.length
    ? $t("shared.hooks.msg.batchDeleteDetail", {
        names: names.slice(0, 5).join($t("shared.hooks.msg.nameSeparator")),
        more: names.length > 5 ? $t("shared.hooks.msg.batchDeleteMore", { count }) : "",
      })
    : "";
  await ElMessageBox.confirm(
    $t("shared.hooks.msg.batchDeleteConfirm", { count, detail }),
    $t("shared.hooks.msg.batchDeleteTitle"),
    {
      confirmButtonText: $t("common.confirm"),
      cancelButtonText: $t("common.cancel"),
      type: "warning",
    }
  );
}

/** 状态切换确认 */
export async function confirmToggleStatus(value: "enable" | "disable"): Promise<void> {
  await ElMessageBox.confirm(
    $t("shared.hooks.msg.toggleConfirm", {
      action: value === "enable" ? $t("shared.hooks.msg.enable") : $t("shared.hooks.msg.disable"),
    }),
    $t("shared.hooks.msg.warning"),
    {
      confirmButtonText: $t("common.confirm"),
      cancelButtonText: $t("common.cancel"),
      type: "warning",
    }
  );
}

/** 通用确认 */
export async function confirmAction(
  message: string,
  title = $t("shared.hooks.msg.warning")
): Promise<void> {
  await ElMessageBox.confirm(message, title, {
    confirmButtonText: $t("common.confirm"),
    cancelButtonText: $t("common.cancel"),
    type: "warning",
  });
}
