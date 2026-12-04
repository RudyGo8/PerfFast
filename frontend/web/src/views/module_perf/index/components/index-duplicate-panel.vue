<!--
  指标查重面板：同名指标 / 在途申请 / 语义相似指标（指标管理与待确认指标库共用）。
  同名命中时需显式勾选确认才能继续新增；命中在途申请时禁止继续提交。
-->
<template>
  <div class="index-duplicate-panel">
    <template v-if="hasInFlight">
      <ElAlert type="error" :closable="false" show-icon>
        <template #title>{{ labels.inFlightTitle }}</template>
        <div class="text-xs">{{ labels.inFlightHint }}</div>
        <div v-if="applications.length" class="text-xs">{{ labels.inFlightApplicationHint }}</div>
      </ElAlert>
      <FaTable
        v-if="applications.length"
        :data="applications"
        :columns="applicationColumns"
        size="small"
        border
        height="auto"
        max-height="200"
        row-key="id"
        disable-row-drag
        class="mt-2"
      >
        <template #status="{ row }">
          <ElTag size="small" type="warning">{{ statusLabel(row.status) }}</ElTag>
        </template>
      </FaTable>
    </template>

    <template v-else>
      <template v-for="group in matchGroups" :key="group.title">
        <ElAlert :type="group.type" :closable="false" show-icon class="mt-2">
          <template #title>{{ group.title }}</template>
          <div class="text-xs">{{ group.hint }}</div>
        </ElAlert>
        <FaTable
          :data="group.rows"
          :columns="group.columns"
          size="small"
          border
          height="auto"
          max-height="220"
          row-key="id"
          disable-row-drag
          class="mt-2"
        >
          <template #status="{ row }">
            {{
              t(
                row.status === 0
                  ? "module_perf.index.common.enabled"
                  : "module_perf.index.common.disabled"
              )
            }}
          </template>
          <template #operation="{ row }">
            <ElButton
              link
              type="primary"
              :disabled="row.status === 1"
              @click="onChangeExisting(row)"
            >
              {{ labels.changeEntry }}
            </ElButton>
          </template>
        </FaTable>
      </template>
      <ElCheckbox
        v-if="matches.length || semanticMatches.length"
        :model-value="confirmed"
        class="mt-2"
        @update:model-value="emit('update:confirmed', Boolean($event))"
      >
        {{ confirmLabel }}
      </ElCheckbox>
    </template>
  </div>
</template>

<script setup lang="ts">
defineOptions({ name: "PerfIndexDuplicatePanel" });

import type {
  PerfIndexDuplicateApplication,
  PerfIndexDuplicateMatch,
} from "@/api/module_perf/index";
import FaTable from "@/components/tables/fa-table/index.vue";
import type { ColumnOption } from "@/types/component";
import { ElAlert, ElButton, ElCheckbox, ElTag } from "element-plus";
import { useIndexFieldLabels } from "./index-labels";

const props = withDefaults(
  defineProps<{
    matches: PerfIndexDuplicateMatch[];
    hasInFlight: boolean;
    applications: PerfIndexDuplicateApplication[];
    semanticMatches?: PerfIndexDuplicateMatch[];
    confirmed: boolean;
    confirmLabel: string;
    /** 是否展示「对已有指标发起变更」入口（需 edit 权限） */
    changeable?: boolean;
  }>(),
  { semanticMatches: () => [], changeable: false }
);

const emit = defineEmits<{
  "update:confirmed": [value: boolean];
  "change-existing": [row: PerfIndexDuplicateMatch];
}>();

const { t } = useI18n();
const labels = useIndexFieldLabels();

const applicationColumns = computed<ColumnOption[]>(() => [
  { prop: "change_no", label: labels.value.changeNo, width: 120 },
  {
    prop: "index_name",
    label: t("module_perf.index.common.name"),
    minWidth: 150,
    showOverflowTooltip: true,
  },
  { prop: "status", label: t("module_perf.index.common.status"), width: 110, useSlot: true },
  { prop: "applicant_name", label: t("module_perf.index.change.applicant"), width: 100 },
  {
    prop: "applied_at",
    label: t("module_perf.index.change.appliedAt"),
    width: 160,
    showOverflowTooltip: true,
  },
]);

const matchGroups = computed(() => {
  const commonColumns: ColumnOption[] = [
    {
      prop: "name",
      label: t("module_perf.index.common.name"),
      minWidth: 150,
      showOverflowTooltip: true,
    },
    { prop: "code", label: labels.value.code, width: 90 },
    { prop: "index_type", label: t("module_perf.index.common.indexType"), width: 110 },
    {
      prop: "definition",
      label: t("module_perf.index.common.definition"),
      minWidth: 160,
      showOverflowTooltip: true,
    },
  ];
  const operation: ColumnOption[] = props.changeable
    ? [
        {
          prop: "operation",
          label: t("module_perf.index.common.operation"),
          width: 90,
          useSlot: true,
        },
      ]
    : [];
  const status: ColumnOption = {
    prop: "status",
    label: t("module_perf.index.common.status"),
    width: 80,
    useSlot: true,
  };
  return [
    {
      rows: props.matches,
      title: labels.value.duplicateTitle,
      hint: labels.value.duplicateHint,
      type: "warning" as const,
      columns: [...commonColumns, status, ...operation],
    },
    {
      rows: props.semanticMatches,
      title: labels.value.semanticTitle,
      hint: labels.value.semanticHint,
      type: "info" as const,
      columns: [...commonColumns, ...operation],
    },
  ].filter((group) => group.rows.length > 0);
});

function onChangeExisting(row: unknown) {
  emit("change-existing", row as PerfIndexDuplicateMatch);
}

function statusLabel(status: string): string {
  const map: Record<string, string> = {
    pending_ops: t("module_perf.index.change.statusPendingOps"),
    pending_emt: t("module_perf.index.change.statusPendingEmt"),
    pending_coo: t("module_perf.index.change.statusPendingCoo"),
    pending_workflow: t("module_perf.index.change.statusPendingWorkflow"),
    approved: t("module_perf.index.change.statusApproved"),
    rejected: t("module_perf.index.change.statusRejected"),
    withdrawn: t("module_perf.index.change.statusWithdrawn"),
  };
  return map[status] ?? status;
}
</script>

<style scoped lang="scss">
.index-duplicate-panel {
  margin-top: 8px;
}
</style>
