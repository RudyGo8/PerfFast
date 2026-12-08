<!--
  统一流程详情抽屉（P2.5）：业务摘要 + 当前活动节点 + 审批轨迹 + 后端判定的可执行动作。

  - 抽屉只读，审批在原业务入口处理；
  - 敏感业务明细不在本抽屉展开，通过「打开业务页面」回原模块按各自数据权限查看；
  - 轨迹按轮次分组，支持并行分支（显示 branch_key）与会签/或签节点名称。
-->
<template>
  <FaDrawer v-model="visible" :title="t('module_perf.workflowInbox.detailTitle')" size="860px">
    <ElSkeleton v-if="loading" :rows="8" animated />
    <template v-else-if="detail">
      <div class="flex flex-wrap items-center gap-2">
        <b class="text-base">{{ detail.item.title }}</b>
        <ElTag size="small" type="info" effect="plain">{{ detail.item.biz_type_label }}</ElTag>
        <ElTag size="small" :type="statusTagType(detail.item.status)">
          {{ detail.item.status_label }}
        </ElTag>
        <span v-if="detail.definition_name" class="text-xs text-(--el-text-color-secondary)">
          {{ detail.definition_name }}
        </span>
      </div>

      <div v-if="detail.actions.length" class="mt-3 flex flex-wrap items-center gap-2">
        <ElTooltip
          v-for="action in detail.actions"
          :key="action.action"
          :content="action.reason || action.label"
          :disabled="action.enabled"
          placement="top"
        >
          <span>
            <ElButton
              :type="action.action === 'reject' ? 'danger' : 'primary'"
              :disabled="!action.enabled"
            >
              {{ action.label }}
            </ElButton>
          </span>
        </ElTooltip>
      </div>

      <ElDescriptions class="mt-4" :column="2" border size="small">
        <ElDescriptionsItem v-for="field in detail.summary" :key="field.label" :label="field.label">
          {{ field.value }}
        </ElDescriptionsItem>
      </ElDescriptions>

      <div class="mt-5 mb-2 font-medium">{{ t("module_perf.workflowInbox.activeNodes") }}</div>
      <div v-if="detail.active_nodes.length" class="flex flex-col gap-2">
        <div
          v-for="node in detail.active_nodes"
          :key="`${node.node_key}-${node.branch_key || ''}`"
          class="flex flex-wrap items-center gap-2 rounded-md border border-(--el-border-color-lighter) p-2"
        >
          <ElTag size="small" type="primary" effect="plain">{{ node.node_name || "—" }}</ElTag>
          <span v-if="node.approve_mode" class="text-xs text-(--el-text-color-secondary)">
            {{ approveModeLabel(node.approve_mode) }}
          </span>
          <span v-if="node.branch_key" class="text-xs text-(--el-text-color-secondary)">
            {{ t("module_perf.workflowInbox.branch") }}：{{ node.branch_key }}
          </span>
          <span class="text-xs">
            {{ t("module_perf.workflowInbox.handlers") }}：{{ node.handlers.join("、") || "—" }}
          </span>
        </div>
      </div>
      <p v-else class="text-sm text-(--el-text-color-secondary)">
        {{ t("module_perf.workflowInbox.noActiveNode") }}
      </p>

      <div class="mt-5 mb-2 font-medium">{{ t("module_perf.workflowInbox.timeline") }}</div>
      <ElEmpty
        v-if="!rounds.length"
        :image-size="60"
        :description="t('module_perf.workflowInbox.emptyTimeline')"
      />
      <div v-for="round in rounds" :key="round.roundNo" class="mt-3">
        <div class="mb-2 text-sm font-medium">
          {{ t("module_perf.workflowInbox.round", { round: round.roundNo }) }}
        </div>
        <ElTimeline>
          <ElTimelineItem
            v-for="(entry, index) in round.entries"
            :key="`${entry.round_no}-${entry.node_key}-${index}`"
            :type="timelineType(entry.state)"
            :timestamp="entry.acted_at || '—'"
            placement="top"
          >
            <div class="flex flex-wrap items-center gap-2">
              <b>{{ entry.node_name || entry.node_key || "—" }}</b>
              <ElTag size="small" :type="timelineType(entry.state)" effect="plain">
                {{ entry.action_label }}
              </ElTag>
              <span v-if="entry.branch_key" class="text-xs text-(--el-text-color-secondary)">
                {{ entry.branch_key }}
              </span>
            </div>
            <div class="mt-1 text-sm">
              {{ t("module_perf.workflowInbox.operator") }}：{{ entry.operator_name || "—" }}
            </div>
            <div v-if="entry.comment" class="mt-1 text-sm text-(--el-text-color-regular)">
              {{ t("module_perf.workflowInbox.comment") }}：{{ entry.comment }}
            </div>
          </ElTimelineItem>
        </ElTimeline>
      </div>
    </template>

    <template #footer>
      <ElButton
        v-if="detail?.item.detail_path || detail?.actionable_contract"
        type="primary"
        plain
        @click="openBusiness"
      >
        {{
          t(
            detail.actionable_contract
              ? "module_perf.workflowInbox.processTask"
              : "module_perf.workflowInbox.openBusiness"
          )
        }}
      </ElButton>
      <ElButton @click="visible = false">{{ t("module_perf.workflowInbox.close") }}</ElButton>
    </template>
  </FaDrawer>
</template>

<script setup lang="ts">
import { computed } from "vue";
import { useI18n } from "vue-i18n";
import { useRouter } from "vue-router";
import type { PerfInboxDetail, PerfInboxTimelineEntry } from "@/api/module_perf/inbox";

defineOptions({ name: "PerfWorkflowInboxDetailDrawer", inheritAttrs: false });

const props = defineProps<{ detail?: PerfInboxDetail | null; loading?: boolean }>();
const emit = defineEmits<{ openContractTask: [detail: PerfInboxDetail] }>();
const visible = defineModel<boolean>({ default: false });
const { t } = useI18n();
const router = useRouter();

const detail = computed(() => props.detail ?? null);
const rounds = computed(() => {
  const grouped = new Map<number, PerfInboxTimelineEntry[]>();
  for (const entry of detail.value?.timeline ?? []) {
    const list = grouped.get(entry.round_no) ?? [];
    list.push(entry);
    grouped.set(entry.round_no, list);
  }
  return [...grouped.entries()]
    .sort(([left], [right]) => left - right)
    .map(([roundNo, entries]) => ({ roundNo, entries }));
});

function statusTagType(status: string) {
  if (status === "rejected") return "danger";
  if (["approved", "finalized", "ceo_approved", "both_signed", "cc"].includes(status))
    return "success";
  if (status.startsWith("pending")) return "warning";
  return "info";
}

function timelineType(state: PerfInboxTimelineEntry["state"]) {
  if (state === "rejected") return "danger";
  if (state === "current") return "primary";
  return "success";
}

function approveModeLabel(mode: string) {
  const labels: Record<string, string> = {
    SINGLE: t("module_perf.workflowInbox.modeSingle"),
    ANY: t("module_perf.workflowInbox.modeAny"),
    ALL: t("module_perf.workflowInbox.modeAll"),
  };
  return labels[mode] ?? mode;
}

function openBusiness() {
  if (detail.value?.actionable_contract) {
    emit("openContractTask", detail.value);
    return;
  }
  const path = detail.value?.item.detail_path;
  if (!path) return;
  void router.push({
    path,
    query: {
      id: detail.value.item.biz_id,
      period_code: detail.value.item.period_code ?? undefined,
    },
  });
}
</script>
