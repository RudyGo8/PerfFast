<!--
  指标版本历史：时间线 + 字段差异 / 只读快照。
  数据来自 GET /perf/index/versions/{id}，版本行不可修改，仅用于追溯与对比。
-->
<template>
  <div class="index-version-history">
    <div class="mb-2 flex items-center justify-between gap-2">
      <span class="text-sm font-medium">{{ labels.versionHistory }}</span>
      <ElButton link type="primary" :loading="loading" @click="load">
        {{ labels.refresh }}
      </ElButton>
    </div>

    <ElSkeleton v-if="loading && !versions.length" :rows="3" animated />
    <ElResult v-else-if="error" icon="warning" :title="labels.versionLoadFailed" :image-size="60">
      <template #extra>
        <ElButton type="primary" plain @click="load">
          {{ t("module_perf.index.common.retry") }}
        </ElButton>
      </template>
    </ElResult>
    <ElEmpty v-else-if="!versions.length" :image-size="50" :description="labels.noVersion" />
    <ElTimeline v-else>
      <ElTimelineItem
        v-for="record in versions"
        :key="record.id ?? record.version"
        :timestamp="record.effective_from || record.created_time || ''"
        :type="isCurrent(record) ? 'primary' : 'info'"
      >
        <div class="flex flex-wrap items-center gap-2">
          <b class="text-sm">v{{ record.version }}</b>
          <ElTag size="small" :type="changeTypeTag(record.change_type)" effect="plain">
            {{ changeTypeLabel(record.change_type) }}
          </ElTag>
          <ElTag v-if="isCurrent(record)" size="small" type="primary">
            {{ labels.versionCurrent }}
          </ElTag>
        </div>
        <div v-if="record.change_reason" class="text-xs text-(--el-text-color-regular)">
          {{ labels.changeReason }}：{{ record.change_reason }}
        </div>
        <div
          v-if="record.operator_name || record.snapshot?.name"
          class="text-xs text-(--el-text-color-secondary)"
        >
          <span v-if="record.snapshot?.name">{{ record.snapshot.name }}</span>
          <span v-if="record.snapshot?.code"> · {{ record.snapshot.code }}</span>
          <span v-if="record.operator_name">
            · {{ labels.operator }}：{{ record.operator_name }}</span
          >
        </div>
        <ElButton link type="primary" size="small" class="mt-1" @click="openVersion(record)">
          {{ labels.viewVersion }}
        </ElButton>
      </ElTimelineItem>
    </ElTimeline>

    <FaDialog
      v-model="detailVisible"
      :title="detailTitle"
      width="760px"
      form-mode="detail"
      @close="detailVisible = false"
    >
      <template v-if="current">
        <ElDescriptions :column="2" border size="small">
          <ElDescriptionsItem :label="labels.version"> v{{ current.version }} </ElDescriptionsItem>
          <ElDescriptionsItem :label="t('module_perf.index.change.changeType')">
            {{ changeTypeLabel(current.change_type) }}
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="labels.operator">
            {{ current.operator_name || "—" }}
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="labels.effectiveAt">
            {{ current.effective_from || "—" }}
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="labels.changeReason" :span="2">
            {{ current.change_reason || "—" }}
          </ElDescriptionsItem>
        </ElDescriptions>

        <ElTabs v-model="tab" class="mt-3">
          <ElTabPane :label="labels.versionDiffTab" name="diff">
            <ElTable
              v-if="diffRows.length"
              :data="diffRows"
              size="small"
              border
              max-height="360"
              row-key="key"
              :row-class-name="diffRowClass"
            >
              <ElTableColumn :label="labels.versionField" width="130">
                <template #default="{ row }">{{ fieldLabel(row.key) }}</template>
              </ElTableColumn>
              <ElTableColumn :label="labels.versionChangeUpdated" width="80">
                <template #default="{ row }">
                  <ElTag size="small" :type="changeTagType(row.change)">
                    {{ changeLabel(row.change) }}
                  </ElTag>
                </template>
              </ElTableColumn>
              <ElTableColumn :label="labels.versionBefore" min-width="220">
                <template #default="{ row }">
                  <span class="whitespace-pre-wrap">
                    {{ displayValue(row.key, row.before) }}
                  </span>
                </template>
              </ElTableColumn>
              <ElTableColumn :label="labels.versionAfter" min-width="220">
                <template #default="{ row }">
                  <span class="whitespace-pre-wrap">
                    {{ displayValue(row.key, row.after) }}
                  </span>
                </template>
              </ElTableColumn>
            </ElTable>
            <ElEmpty v-else :image-size="50" :description="labels.versionNoDiff" />
          </ElTabPane>
          <ElTabPane :label="labels.versionSnapshotTab" name="snapshot">
            <ElDescriptions :column="2" border size="small">
              <ElDescriptionsItem
                v-for="item in snapshotRows"
                :key="item.key"
                :label="item.label"
                :span="item.span"
              >
                <span class="whitespace-pre-wrap">{{ item.value }}</span>
              </ElDescriptionsItem>
            </ElDescriptions>
          </ElTabPane>
        </ElTabs>
      </template>
    </FaDialog>
  </div>
</template>

<script setup lang="ts">
defineOptions({ name: "PerfIndexVersionHistory" });

import PerfIndexAPI, { type PerfIndexVersion } from "@/api/module_perf/index";
import FaDialog from "@/components/modal/fa-dialog/index.vue";
import {
  ElButton,
  ElDescriptions,
  ElDescriptionsItem,
  ElEmpty,
  ElResult,
  ElSkeleton,
  ElTable,
  ElTableColumn,
  ElTabPane,
  ElTabs,
  ElTag,
  ElTimeline,
  ElTimelineItem,
} from "element-plus";
import { useIndexFieldLabels, VERSION_FIELD_LABEL_KEYS, type IndexLabelKey } from "./index-labels";
import {
  buildVersionDiff,
  formatVersionValue,
  type VersionDiffItem,
  type VersionFieldChange,
} from "./index-version-diff";

const props = defineProps<{
  indexId: number;
  currentVersion?: number;
}>();

const { t } = useI18n();
const labels = useIndexFieldLabels();
const versions = ref<PerfIndexVersion[]>([]);
const loading = ref(false);
const error = ref(false);
let requestSeq = 0;

const detailVisible = ref(false);
const current = ref<PerfIndexVersion | null>(null);
const tab = ref<"diff" | "snapshot">("diff");

const diffRows = computed<VersionDiffItem[]>(() =>
  current.value ? buildVersionDiff(current.value) : []
);

const detailTitle = computed(() =>
  current.value ? `${labels.value.versionDetailTitle} · v${current.value.version}` : ""
);

const snapshotRows = computed(() => {
  const snapshot = current.value?.snapshot ?? {};
  const rows = Object.entries(snapshot)
    .filter(([key]) => key !== "capturedAt")
    .map(([key, value]) => ({
      key,
      label: fieldLabel(key),
      value: displayValue(key, value),
      span: isLongField(key) ? 2 : 1,
    }));
  const capturedAt = snapshot.capturedAt;
  if (capturedAt) {
    rows.push({
      key: "capturedAt",
      label: labels.value.capturedAt,
      value: formatVersionValue(capturedAt),
      span: 2,
    });
  }
  return rows;
});

async function load() {
  const seq = ++requestSeq;
  loading.value = true;
  error.value = false;
  try {
    const res = await PerfIndexAPI.getIndexVersions(props.indexId);
    if (seq !== requestSeq) return;
    versions.value = res.data.data ?? [];
  } catch {
    if (seq !== requestSeq) return;
    versions.value = [];
    error.value = true;
  } finally {
    if (seq === requestSeq) loading.value = false;
  }
}

onMounted(load);
watch(
  () => props.indexId,
  () => void load()
);

function isCurrent(record: PerfIndexVersion): boolean {
  return record.version === props.currentVersion;
}

function openVersion(record: PerfIndexVersion) {
  current.value = record;
  tab.value = buildVersionDiff(record).length ? "diff" : "snapshot";
  detailVisible.value = true;
}

function changeTypeLabel(type: PerfIndexVersion["change_type"]): string {
  if (type === "create") return t("module_perf.index.change.typeCreate");
  if (type === "update") return t("module_perf.index.change.typeUpdate");
  return t("module_perf.index.change.typeDelete");
}

function changeTypeTag(type: PerfIndexVersion["change_type"]): "success" | "warning" | "danger" {
  if (type === "create") return "success";
  if (type === "update") return "warning";
  return "danger";
}

function changeLabel(change: VersionFieldChange): string {
  if (change === "added") return labels.value.versionChangeAdded;
  if (change === "updated") return labels.value.versionChangeUpdated;
  return labels.value.versionChangeDeleted;
}

function changeTagType(change: VersionFieldChange): "success" | "warning" | "danger" {
  if (change === "added") return "success";
  if (change === "updated") return "warning";
  return "danger";
}

function fieldLabel(key: string): string {
  const mapped = VERSION_FIELD_LABEL_KEYS[key];
  if (!mapped) return key;
  if (mapped in labels.value) return labels.value[mapped as IndexLabelKey];
  return t(`module_perf.index.common.${mapped}`);
}

function displayValue(key: string, value: unknown): string {
  if (key === "status" && value != null && value !== "") {
    return Number(value) === 0
      ? t("module_perf.index.common.enabled")
      : t("module_perf.index.common.disabled");
  }
  if (key === "deptsTruncated" && typeof value === "boolean") {
    return value ? labels.value.yes : labels.value.no;
  }
  return formatVersionValue(value);
}

function isLongField(key: string): boolean {
  return ["definition", "targetRef", "history"].includes(key);
}

function diffRowClass({ row }: { row: VersionDiffItem }) {
  return row.change === "updated" ? "is-changed" : "";
}
</script>
