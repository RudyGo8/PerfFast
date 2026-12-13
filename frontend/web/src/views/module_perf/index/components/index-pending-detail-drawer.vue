<!--
  待确认指标详情抽屉：完整标准字段 + 来源信息 + AI 查重预检结论。
  底部按权限直达「编辑」「发起收录」，已收录的可查看正式指标。
-->
<template>
  <FaDrawer v-model="visible" :title="t('module_perf.index.pending.detailTitle')" size="720px">
    <template v-if="item">
      <div class="mb-3 flex flex-wrap items-center gap-2">
        <b class="text-base">{{ item.index_name || "—" }}</b>
        <ElTag v-if="item.change_no" size="small" effect="plain">{{ item.change_no }}</ElTag>
        <ElTag v-if="item.code" size="small" effect="plain">{{ item.code }}</ElTag>
        <ElTag size="small" :type="statusTagType">{{ statusText }}</ElTag>
      </div>

      <ElDescriptions :column="1" border size="small">
        <ElDescriptionsItem :label="t('module_perf.index.common.name')">
          {{ item.index_name || "—" }}
        </ElDescriptionsItem>
        <ElDescriptionsItem :label="t('module_perf.index.common.definition')">
          <span class="whitespace-pre-wrap">{{ item.definition || "—" }}</span>
        </ElDescriptionsItem>
        <ElDescriptionsItem :label="t('module_perf.index.common.indexType')">
          {{ item.index_type || "—" }}
        </ElDescriptionsItem>
        <ElDescriptionsItem :label="t('module_perf.index.pending.defaultAttribute')">
          {{ item.attribute || t("module_perf.index.common.notSet") }}
        </ElDescriptionsItem>
        <ElDescriptionsItem :label="t('module_perf.index.pending.recommendedOrg')">
          {{ item.owner_dept_name || t("module_perf.index.pending.orgGeneral") }}
        </ElDescriptionsItem>
        <ElDescriptionsItem :label="t('module_perf.index.pending.dataSource')">
          {{ item.data_source_name || "—" }}
        </ElDescriptionsItem>
        <ElDescriptionsItem :label="t('module_perf.index.pending.sourcePeriod')">
          {{ item.source_period_code || item.source_period_name || "—" }}
        </ElDescriptionsItem>
        <ElDescriptionsItem :label="t('module_perf.index.pending.sourceDept')">
          {{ item.source_dept_name || "—" }}
        </ElDescriptionsItem>
        <ElDescriptionsItem :label="t('module_perf.index.pending.reporter')">
          {{ item.creator_name || "—" }}
        </ElDescriptionsItem>
        <ElDescriptionsItem :label="t('module_perf.index.common.status')">
          <ElTag size="small" :type="statusTagType">{{ statusText }}</ElTag>
        </ElDescriptionsItem>
        <ElDescriptionsItem
          v-if="item.reject_reason"
          :label="t('module_perf.index.pending.rejectReason')"
        >
          <span class="text-(--el-color-danger)">{{ item.reject_reason }}</span>
        </ElDescriptionsItem>
      </ElDescriptions>

      <section class="mt-4">
        <div class="mb-2 flex items-center gap-1 text-sm font-medium">
          <AgentAvatar
            scene="embedded"
            :size="18"
            :state="requestState(ai.loading, !!ai.error, !!ai.result)"
          />
          {{ t("module_perf.index.pending.aiPrecheck") }}
        </div>
        <div v-if="ai.loading" class="text-xs text-(--el-text-color-secondary)">
          {{ t("module_perf.index.pending.aiChecking") }}
        </div>
        <ElAlert v-else-if="ai.error" type="warning" :closable="false" show-icon>
          {{ t("module_perf.index.pending.aiCheckFailed") }}
        </ElAlert>
        <template v-else-if="ai.result">
          <ElAlert v-if="aiIssues.length" type="warning" :closable="false" show-icon>
            <template #title>{{ t("module_perf.index.pending.aiIssueTitle") }}</template>
            <div v-for="line in aiIssues" :key="line" class="text-xs">{{ line }}</div>
          </ElAlert>
          <ElAlert v-else type="success" :closable="false" show-icon>
            {{ t("module_perf.index.pending.aiNoDuplicate") }}
          </ElAlert>
        </template>
      </section>
    </template>

    <template #footer>
      <ElButton @click="visible = false">{{ t("module_perf.index.pending.close") }}</ElButton>
      <ElButton v-if="item?.index_id" @click="emit('view-formal')">
        {{ labels.viewFormalIndex }}
      </ElButton>
      <ElButton v-if="canEdit" @click="emit('edit')">
        {{ t("module_perf.index.common.edit") }}
      </ElButton>
      <ElButton v-if="canSubmit" type="primary" @click="emit('submit')">
        {{ t("module_perf.index.pending.submit") }}
      </ElButton>
    </template>
  </FaDrawer>
</template>

<script setup lang="ts">
import AgentAvatar from "@/components/ai-agent/AgentAvatar.vue";
import { requestState } from "@/components/ai-agent/state";
defineOptions({ name: "PerfIndexPendingDetailDrawer" });

import PerfIndexAPI, {
  type PerfIndexDuplicateResult,
  type PerfPendingIndexItem,
} from "@/api/module_perf/index";
import FaDrawer from "@/components/modal/fa-drawer/index.vue";
import { ElAlert, ElButton, ElDescriptions, ElDescriptionsItem, ElTag } from "element-plus";
import { useIndexFieldLabels } from "./index-labels";

const props = defineProps<{
  modelValue: boolean;
  item: PerfPendingIndexItem | null;
  canEdit?: boolean;
  canSubmit?: boolean;
}>();

const emit = defineEmits<{
  "update:modelValue": [value: boolean];
  edit: [];
  submit: [];
  "view-formal": [];
}>();

const { t } = useI18n();
const labels = useIndexFieldLabels();

const visible = computed({
  get: () => props.modelValue,
  set: (value: boolean) => emit("update:modelValue", value),
});

const statusTagType = computed(() => {
  switch (props.item?.status) {
    case "in_approval":
      return "warning";
    case "approved":
      return "success";
    case "rejected":
      return "danger";
    default:
      return "info";
  }
});
const statusText = computed(() => {
  switch (props.item?.status) {
    case "in_approval":
      return t("module_perf.index.pending.statusInApproval");
    case "approved":
      return t("module_perf.index.pending.statusApproved");
    case "rejected":
      return t("module_perf.index.pending.statusRejected");
    default:
      return t("module_perf.index.pending.statusPending");
  }
});

const ai = ref<{ loading: boolean; error: boolean; result: PerfIndexDuplicateResult | null }>({
  loading: false,
  error: false,
  result: null,
});

const aiIssues = computed(() => {
  const result = ai.value.result;
  if (!result) return [] as string[];
  const lines: string[] = [];
  for (const row of result.applications ?? []) {
    // 候选自身就是一条申请，在途提示只看别人
    if (row.id === props.item?.id) continue;
    lines.push(
      t("module_perf.index.pending.aiInFlightLine", {
        name: row.index_name,
        code: row.change_no,
      })
    );
  }
  for (const row of result.matches ?? []) {
    lines.push(
      t("module_perf.index.pending.aiDuplicateLine", { name: row.name, code: row.code || "—" })
    );
  }
  for (const row of result.semantic_matches ?? []) {
    lines.push(
      t("module_perf.index.pending.aiSemanticLine", {
        name: row.name,
        code: row.code || "—",
        similarity: Math.round((row.similarity ?? 0) * 100),
      })
    );
  }
  return lines;
});

watch(
  [() => props.modelValue, () => props.item?.id],
  async ([show], _, onCleanup) => {
    if (!show || props.item?.id == null) {
      ai.value = { loading: false, error: false, result: null };
      return;
    }
    let current = true;
    onCleanup(() => {
      current = false;
    });
    ai.value = { loading: true, error: false, result: null };
    try {
      const res = await PerfIndexAPI.checkIndexDuplicate(props.item.index_name);
      if (current) ai.value = { loading: false, error: false, result: res.data.data };
    } catch {
      if (current) ai.value = { loading: false, error: true, result: null };
    }
  },
  { immediate: true }
);
</script>
