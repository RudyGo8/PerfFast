<!--
  指标废弃申请弹窗（指标管理 / 指标库共用）。
  1207 评审：展示历史使用频次提醒，废弃原因必填，随审批单留痕；提交后提示单号并可跳转审批中心。
-->
<template>
  <FaDialog
    v-model="visible"
    :title="item ? t('module_perf.index.labels.wasteTitle', { code: item.code || '—' }) : ''"
    width="600px"
    form-mode="create"
    :confirm-text="labels.wasteSubmit"
    :confirm-loading="wasteLoading"
    @cancel="visible = false"
    @confirm="handleConfirm"
    @close="reset"
  >
    <div v-if="item" class="flex flex-col gap-3">
      <ElAlert type="warning" :closable="false" show-icon>
        <template #title>{{ t("module_perf.index.labels.wasteHint") }}</template>
      </ElAlert>

      <ElDescriptions :column="2" border size="small">
        <ElDescriptionsItem :label="t('module_perf.index.common.name')">
          {{ item.name || "—" }}
        </ElDescriptionsItem>
        <ElDescriptionsItem :label="labels.version">
          v{{ item.version ?? 1 }}.0
        </ElDescriptionsItem>
        <ElDescriptionsItem :label="labels.usageCount">
          {{ item.usage_count ?? 0 }}
        </ElDescriptionsItem>
        <ElDescriptionsItem :label="t('module_perf.index.common.creator')">
          {{ item.creator_name || "—" }}
        </ElDescriptionsItem>
      </ElDescriptions>

      <div>
        <div class="mb-1 text-sm">
          {{ labels.wasteReason }}
          <span class="text-(--el-color-danger)">*</span>
        </div>
        <ElInput
          v-model="reason"
          type="textarea"
          :rows="4"
          maxlength="1000"
          show-word-limit
          :placeholder="labels.wasteReasonPlaceholder"
        />
      </div>
    </div>
  </FaDialog>
</template>

<script setup lang="ts">
defineOptions({ name: "PerfIndexWasteDialog" });

import type { PerfIndexItem } from "@/api/module_perf/index";
import FaDialog from "@/components/modal/fa-dialog/index.vue";
import { ElAlert, ElDescriptions, ElDescriptionsItem, ElInput, ElMessage } from "element-plus";
import { useIndexFieldLabels } from "./index-labels";
import { useIndexWaste } from "./use-index-waste";
import { useSubmitFeedback } from "./use-submit-feedback";

const props = defineProps<{ item?: PerfIndexItem | null }>();
const emit = defineEmits<{ submitted: [] }>();
const visible = defineModel<boolean>({ default: false });

const { t } = useI18n();
const labels = useIndexFieldLabels();
const { wasteLoading, submitWaste } = useIndexWaste();
const { notifySubmitted } = useSubmitFeedback();
const reason = ref("");

function reset() {
  reason.value = "";
}

async function handleConfirm() {
  const item = props.item;
  if (!item?.id) return;
  const text = reason.value.trim();
  if (!text) {
    ElMessage.warning(labels.value.wasteReasonRequired);
    return;
  }
  const changeNo = await submitWaste(item, text);
  if (changeNo === null) return;
  visible.value = false;
  emit("submitted");
  void notifySubmitted(changeNo || undefined);
}
</script>
