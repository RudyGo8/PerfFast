<!-- 数据快照详情：聚合指标 + 与上一快照的差异 + 校验和。 -->
<template>
  <FaDrawer
    v-model="visible"
    :title="t('module_perf.dataCenter.snapshot.detailTitle')"
    size="820px"
  >
    <template v-if="snapshot">
      <ElDescriptions :column="2" border size="small" class="mb-4">
        <ElDescriptionsItem :label="t('module_perf.dataCenter.snapshot.colBatch')">
          {{ snapshot.batch_no }}
        </ElDescriptionsItem>
        <ElDescriptionsItem :label="t('module_perf.dataCenter.snapshot.colDomain')">
          {{ domainLabel(snapshot.domain) }}
        </ElDescriptionsItem>
        <ElDescriptionsItem :label="t('module_perf.dataCenter.snapshot.colTime')">
          {{ formatDateTime(snapshot.captured_at) }}
        </ElDescriptionsItem>
        <ElDescriptionsItem :label="t('module_perf.dataCenter.snapshot.colTrigger')">
          {{ triggerLabel(snapshot.trigger) }}
        </ElDescriptionsItem>
        <ElDescriptionsItem :label="t('module_perf.dataCenter.snapshot.colCount')">
          {{ snapshot.record_count }}
        </ElDescriptionsItem>
        <ElDescriptionsItem :label="t('module_perf.dataCenter.snapshot.colStatus')">
          <ElTag :type="snapshotTagType(snapshot.status)" size="small">
            {{ snapshotStatusLabel(snapshot.status) }}
          </ElTag>
        </ElDescriptionsItem>
        <ElDescriptionsItem :label="t('module_perf.dataCenter.snapshot.colOperator')">
          {{ snapshot.operator_name || "—" }}
        </ElDescriptionsItem>
        <ElDescriptionsItem :label="t('module_perf.dataCenter.snapshot.duration')">
          {{ snapshot.duration_ms }} ms
        </ElDescriptionsItem>
        <ElDescriptionsItem :label="t('module_perf.dataCenter.snapshot.checksum')" :span="2">
          <code class="break-all text-caption">{{ snapshot.checksum || "—" }}</code>
        </ElDescriptionsItem>
      </ElDescriptions>

      <ElAlert
        v-if="snapshot.error"
        :title="snapshot.error"
        type="warning"
        :closable="false"
        class="mb-4"
      />

      <section class="mb-5">
        <h3 class="m-0 mb-2 text-h3 font-semibold">
          {{ t("module_perf.dataCenter.snapshot.metrics") }}
        </h3>
        <ElEmpty
          v-if="!scalars.length && !groups.length"
          :image-size="56"
          :description="t('module_perf.dataCenter.snapshot.noMetrics')"
        />
        <ElDescriptions v-if="scalars.length" :column="2" border size="small" class="mb-3">
          <ElDescriptionsItem
            v-for="item in scalars"
            :key="item.key"
            :label="metricLabel(item.key)"
          >
            {{ formatMetricValue(item.key, item.value) }}
          </ElDescriptionsItem>
        </ElDescriptions>
        <div v-for="group in groups" :key="group.key" class="mb-3">
          <div class="mb-1 text-body font-medium">{{ metricLabel(group.key) }}</div>
          <FaTable
            disable-row-drag
            empty-height="auto"
            height="auto"
            :data="groupRows(group.value)"
            size="small"
            border
          >
            <ElTableColumn
              prop="name"
              :label="t('module_perf.dataCenter.snapshot.metrics')"
              min-width="180"
            />
            <ElTableColumn
              prop="count"
              :label="t('module_perf.dataCenter.snapshot.colCount')"
              width="120"
              align="right"
            />
          </FaTable>
        </div>
      </section>

      <section>
        <h3 class="m-0 mb-2 text-h3 font-semibold">
          {{ t("module_perf.dataCenter.snapshot.diff") }}
        </h3>
        <ElEmpty
          v-if="!snapshot.diff_json?.length"
          :image-size="56"
          :description="t('module_perf.dataCenter.snapshot.diffEmpty')"
        />
        <FaTable
          disable-row-drag
          empty-height="auto"
          height="auto"
          v-else
          :data="snapshot.diff_json"
          size="small"
          border
        >
          <ElTableColumn
            prop="key"
            :label="t('module_perf.dataCenter.snapshot.metrics')"
            min-width="220"
          />
          <ElTableColumn
            prop="before"
            :label="t('module_perf.dataCenter.snapshot.before')"
            width="140"
            align="right"
          />
          <ElTableColumn
            prop="after"
            :label="t('module_perf.dataCenter.snapshot.after')"
            width="140"
            align="right"
          />
          <ElTableColumn
            prop="delta"
            :label="t('module_perf.dataCenter.snapshot.delta')"
            width="120"
            align="right"
          >
            <template #default="{ row }">{{ row.delta == null ? "—" : row.delta }}</template>
          </ElTableColumn>
        </FaTable>
      </section>
    </template>
  </FaDrawer>
</template>

<script setup lang="ts">
defineOptions({ name: "PerfDataSnapshotDetailDrawer" });

import type { DataSnapshotItem } from "@/api/module_perf/data_center";
import FaDrawer from "@/components/modal/fa-drawer/index.vue";
import { formatToDateTime } from "@utils";
import { useDataCenterLabels, metricEntries } from "./data-center-labels";

const props = defineProps<{ snapshot: DataSnapshotItem | null }>();
const visible = defineModel<boolean>({ default: false });
const { t } = useI18n();
const { domainLabel, triggerLabel, snapshotStatusLabel, snapshotTagType, metricLabel } =
  useDataCenterLabels();

const entries = computed(() => metricEntries(props.snapshot?.metrics ?? {}));
const scalars = computed(() => entries.value.scalars);
const groups = computed(() => entries.value.groups);

function groupRows(value: Record<string, number>) {
  return Object.entries(value).map(([name, count]) => ({ name, count }));
}
function formatDateTime(value?: string | null) {
  return value ? formatToDateTime(value) : "—";
}
function formatMetricValue(key: string, value: any) {
  if (value == null || value === "") return "—";
  if (typeof value === "string" && /(^|_)at$/.test(key) && !Number.isNaN(Date.parse(value))) {
    return formatToDateTime(value);
  }
  return value;
}
</script>
