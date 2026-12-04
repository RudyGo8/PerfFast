<!--
  指标查重面板：同名指标 / 在途申请 / 语义相似指标（指标管理与待确认指标库共用）。
  同名命中时需显式勾选确认才能继续新增；命中在途申请时禁止继续提交。
-->
<template>
  <div class="index-duplicate-panel">
    <template v-if="applications.length">
      <ElAlert type="error" :closable="false" show-icon>
        <template #title>{{ labels.inFlightTitle }}</template>
        <div class="text-xs">{{ labels.inFlightHint }}</div>
        <div class="text-xs">{{ labels.inFlightApplicationHint }}</div>
      </ElAlert>
      <ElTable :data="applications" size="small" border max-height="200" row-key="id" class="mt-2">
        <ElTableColumn prop="change_no" :label="labels.changeNo" width="120" />
        <ElTableColumn
          prop="index_name"
          :label="t('module_perf.index.common.name')"
          min-width="150"
          show-overflow-tooltip
        />
        <ElTableColumn :label="t('module_perf.index.common.status')" width="110">
          <template #default="{ row }">
            <ElTag size="small" type="warning">{{ statusLabel(row.status) }}</ElTag>
          </template>
        </ElTableColumn>
        <ElTableColumn
          prop="applicant_name"
          :label="t('module_perf.index.change.applicant')"
          width="100"
        />
        <ElTableColumn
          prop="applied_at"
          :label="t('module_perf.index.change.appliedAt')"
          width="160"
          show-overflow-tooltip
        />
      </ElTable>
    </template>

    <template v-else>
      <template v-if="matches.length">
        <ElAlert type="warning" :closable="false" show-icon>
          <template #title>{{ labels.duplicateTitle }}</template>
          <div class="text-xs">{{ labels.duplicateHint }}</div>
        </ElAlert>
        <ElTable :data="matches" size="small" border max-height="220" row-key="id" class="mt-2">
          <ElTableColumn
            prop="name"
            :label="t('module_perf.index.common.name')"
            min-width="150"
            show-overflow-tooltip
          />
          <ElTableColumn prop="code" :label="labels.code" width="90" />
          <ElTableColumn
            prop="index_type"
            :label="t('module_perf.index.common.indexType')"
            width="110"
          />
          <ElTableColumn
            prop="definition"
            :label="t('module_perf.index.common.definition')"
            min-width="160"
            show-overflow-tooltip
          />
          <ElTableColumn prop="status" :label="t('module_perf.index.common.status')" width="80">
            <template #default="{ row }">
              {{
                row.status === 0
                  ? t("module_perf.index.common.enabled")
                  : t("module_perf.index.common.disabled")
              }}
            </template>
          </ElTableColumn>
          <ElTableColumn
            v-if="changeable"
            :label="t('module_perf.index.common.operation')"
            width="150"
          >
            <template #default="{ row }">
              <ElButton link type="primary" @click="onChangeExisting(row)">
                {{ labels.changeEntry }}
              </ElButton>
            </template>
          </ElTableColumn>
        </ElTable>
        <ElCheckbox
          :model-value="confirmed"
          class="mt-2"
          @update:model-value="emit('update:confirmed', Boolean($event))"
        >
          {{ confirmLabel }}
        </ElCheckbox>
      </template>

      <template v-if="semanticMatches.length">
        <ElAlert type="info" :closable="false" show-icon class="mt-2">
          <template #title>{{ labels.semanticTitle }}</template>
          <div class="text-xs">{{ labels.semanticHint }}</div>
        </ElAlert>
        <ElTable
          :data="semanticMatches"
          size="small"
          border
          max-height="200"
          row-key="id"
          class="mt-2"
        >
          <ElTableColumn
            prop="name"
            :label="t('module_perf.index.common.name')"
            min-width="150"
            show-overflow-tooltip
          />
          <ElTableColumn prop="code" :label="labels.code" width="90" />
          <ElTableColumn
            prop="index_type"
            :label="t('module_perf.index.common.indexType')"
            width="110"
          />
          <ElTableColumn
            prop="definition"
            :label="t('module_perf.index.common.definition')"
            min-width="160"
            show-overflow-tooltip
          />
          <ElTableColumn
            v-if="changeable"
            :label="t('module_perf.index.common.operation')"
            width="150"
          >
            <template #default="{ row }">
              <ElButton link type="primary" @click="onChangeExisting(row)">
                {{ labels.changeEntry }}
              </ElButton>
            </template>
          </ElTableColumn>
        </ElTable>
      </template>
    </template>
  </div>
</template>

<script setup lang="ts">
defineOptions({ name: "PerfIndexDuplicatePanel" });

import type {
  PerfIndexDuplicateApplication,
  PerfIndexDuplicateMatch,
} from "@/api/module_perf/index";
import { ElAlert, ElButton, ElCheckbox, ElTable, ElTableColumn, ElTag } from "element-plus";
import { useIndexFieldLabels } from "./index-labels";

withDefaults(
  defineProps<{
    matches: PerfIndexDuplicateMatch[];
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

/** ElTable 插槽行类型为 DefaultRow，这里收敛回查重条目 */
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
