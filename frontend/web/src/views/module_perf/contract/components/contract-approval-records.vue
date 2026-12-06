<!--
  审批与签署流水：按轮次分组展示。除整体意见外，展示审批节点写入的逐条意见快照，
  驳回重提后同列被覆盖，但历史轮次的逐条意见仍可追溯（对齐 Flowable 的历史任务/评论）。
-->
<template>
  <div class="contract-approval-records">
    <ElEmpty
      v-if="!rounds.length"
      :image-size="50"
      :description="emptyText || t('module_perf.contractApproval.emptyTimeline')"
    />
    <div v-else class="flex flex-col gap-3">
      <div
        v-for="group in rounds"
        :key="group.round"
        class="rounded-md border border-(--el-border-color-lighter) p-3"
      >
        <div class="mb-2 flex items-center justify-between gap-2">
          <b class="text-sm">{{
            t("module_perf.contractApproval.round", { round: group.round })
          }}</b>
          <span class="text-xs text-(--el-text-color-secondary)">
            {{ t("module_perf.contractApproval.recordCount", { count: group.records.length }) }}
          </span>
        </div>
        <ElTimeline>
          <ElTimelineItem
            v-for="record in group.records"
            :key="record.id"
            :timestamp="record.operated_time ?? ''"
            :type="approvalActionTagType(record.action)"
          >
            <div class="text-sm">
              <b>{{ nodeLabel(record.node) }}</b>
              <span class="mx-1">·</span>
              <span>{{ actionLabel(record.action) }}</span>
              <span v-if="record.operator_name" class="ml-2 text-(--el-text-color-secondary)">
                {{ record.operator_name }}
              </span>
            </div>
            <div v-if="record.comment" class="mt-1 text-xs whitespace-pre-wrap">
              {{ record.comment }}
            </div>
            <div
              v-if="record.adjustments?.length"
              class="mt-1 text-xs text-(--el-text-color-secondary)"
            >
              {{
                t("module_perf.contractApproval.adjustSummary", {
                  count: record.adjustments.length,
                })
              }}
            </div>
            <div v-if="showOpinions && record.opinions?.length" class="mt-2 flex flex-col gap-1">
              <div
                v-for="(opinion, index) in record.opinions"
                :key="`${record.id}-${index}`"
                class="rounded bg-(--el-fill-color-light) px-2 py-1 text-xs"
              >
                <span class="font-medium">{{ opinion.index_name || "—" }}</span>
                <span class="mx-1 text-(--el-text-color-secondary)">
                  {{ opinionFieldLabel(opinion.field) }}：
                </span>
                <span class="whitespace-pre-wrap">{{ opinion.value || "—" }}</span>
              </div>
            </div>
          </ElTimelineItem>
        </ElTimeline>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
defineOptions({ name: "PerfContractApprovalRecords" });

import type { PerfContractApprovalRecord } from "@/api/module_perf/contract";
import {
  APPROVAL_ACTION_LABEL_KEYS,
  APPROVAL_NODE_LABEL_KEYS,
  OPINION_COLUMNS,
  approvalActionTagType,
} from "./contract-meta";

const props = withDefaults(
  defineProps<{
    records: PerfContractApprovalRecord[];
    emptyText?: string;
    showOpinions?: boolean;
  }>(),
  { emptyText: "", showOpinions: true }
);

const { t } = useI18n();

const rounds = computed(() => {
  const grouped = new Map<number, PerfContractApprovalRecord[]>();
  for (const record of props.records) {
    const round = record.round ?? 1;
    if (!grouped.has(round)) grouped.set(round, []);
    grouped.get(round)!.push(record);
  }
  return [...grouped.entries()]
    .sort(([left], [right]) => left - right)
    .map(([round, records]) => ({ round, records }));
});

function nodeLabel(node?: string): string {
  const key = node ? APPROVAL_NODE_LABEL_KEYS[node] : undefined;
  return key ? t(key) : (node ?? "—");
}

function actionLabel(action?: string): string {
  const key = action ? APPROVAL_ACTION_LABEL_KEYS[action] : undefined;
  return key ? t(key) : (action ?? "—");
}

function opinionFieldLabel(field?: string): string {
  const column = OPINION_COLUMNS.find((item) => item.field === field);
  return column ? t(column.labelKey) : (field ?? "—");
}
</script>
