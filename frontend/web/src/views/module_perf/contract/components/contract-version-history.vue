<!--
  合约冻结版本历史：时间线 + 版本差异 / 只读快照。
  版本行只追加不修改；差异由后端基于相邻两个不可变快照生成（Frappe Version /
  OpenMetadata changeDescription 口径），首个版本没有前序版本，差异为空。
-->
<template>
  <div class="contract-version-history">
    <div class="mb-2 flex items-center justify-between gap-2">
      <b class="text-sm">{{ t("module_perf.contractVersion.historyTitle") }}</b>
      <ElButton link type="primary" :loading="loading" @click="load">
        {{ t("module_perf.contractVersion.refresh") }}
      </ElButton>
    </div>

    <ElSkeleton v-if="loading && !versions.length" :rows="3" animated />
    <ElResult
      v-else-if="error"
      icon="warning"
      :title="t('module_perf.contractVersion.loadFailed')"
      :image-size="60"
    >
      <template #extra>
        <ElButton type="primary" plain @click="load">
          {{ t("module_perf.pageState.retry") }}
        </ElButton>
      </template>
    </ElResult>
    <ElEmpty
      v-else-if="!versions.length"
      :image-size="50"
      :description="t('module_perf.contractVersion.empty')"
    />
    <ElTimeline v-else>
      <ElTimelineItem
        v-for="version in versions"
        :key="version.id ?? version.version_no"
        :timestamp="version.created_time || ''"
        :type="isCurrent(version) ? 'primary' : 'info'"
      >
        <div class="flex flex-wrap items-center gap-2">
          <b class="text-sm">V{{ version.version_no }}</b>
          <ElTag size="small" type="info" effect="plain">
            {{ versionTypeLabel(version.version_type) }}
          </ElTag>
          <ElTag size="small" :type="originTagType(version.snapshot_origin)" effect="plain">
            {{ originLabel(version.snapshot_origin) }}
          </ElTag>
          <ElTag v-if="isCurrent(version)" size="small" type="primary">
            {{ t("module_perf.contractVersion.current") }}
          </ElTag>
        </div>
        <div v-if="version.reason" class="text-xs text-(--el-text-color-regular)">
          {{ t("module_perf.contractVersion.reason") }}：{{ version.reason }}
        </div>
        <div class="text-xs text-(--el-text-color-secondary)">
          <span v-if="version.operator_name">
            {{ t("module_perf.contractVersion.operator") }}：{{ version.operator_name }}
          </span>
          <span v-if="version.diff" class="ml-2">
            {{ t("module_perf.contractVersion.changeCount", { count: diffCount(version) }) }}
          </span>
        </div>
        <ElButton link type="primary" size="small" class="mt-1" @click="openVersion(version)">
          {{ t("module_perf.contractVersion.viewVersion") }}
        </ElButton>
      </ElTimelineItem>
    </ElTimeline>

    <FaDialog
      v-model="detailVisible"
      :title="detailTitle"
      width="980px"
      form-mode="detail"
      @close="detailVisible = false"
    >
      <template v-if="current">
        <ElDescriptions :column="2" border size="small">
          <ElDescriptionsItem :label="t('module_perf.contractVersion.version')">
            V{{ current.version_no }}
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="t('module_perf.contractVersion.type')">
            {{ versionTypeLabel(current.version_type) }}
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="t('module_perf.contractVersion.origin')">
            {{ originLabel(current.snapshot_origin) }}
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="t('module_perf.contractVersion.operator')">
            {{ current.operator_name || "—" }}
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="t('module_perf.contractVersion.reason')" :span="2">
            {{ current.reason || "—" }}
          </ElDescriptionsItem>
        </ElDescriptions>

        <ElTabs v-model="tab" class="mt-3">
          <ElTabPane :label="t('module_perf.contractVersion.diffTab')" name="diff">
            <ElEmpty
              v-if="!hasDiff"
              :image-size="50"
              :description="t('module_perf.contractVersion.noDiff')"
            />
            <template v-else>
              <b class="text-sm">{{ t("module_perf.contractVersion.headerChanges") }}</b>
              <FaTable
                v-if="fieldRows.length"
                class="mt-2"
                :data="fieldRows"
                :columns="fieldColumns"
                row-key="key"
                border
                size="small"
                :show-table-header="false"
                disable-row-drag
              >
                <template #name="{ row }">{{ fieldLabel(row.name) }}</template>
                <template #change="{ row }">
                  <ElTag size="small" :type="changeTagType(row.change)">
                    {{ changeLabel(row.change) }}
                  </ElTag>
                </template>
                <template #before="{ row }">{{ formatValue(row.before) }}</template>
                <template #after="{ row }">{{ formatValue(row.after) }}</template>
              </FaTable>
              <ElEmpty
                v-else
                :image-size="40"
                :description="t('module_perf.contractVersion.noHeaderChanges')"
              />

              <b class="mt-3 block text-sm">{{ t("module_perf.contractVersion.targetChanges") }}</b>
              <ElEmpty
                v-if="!targetRows.length"
                :image-size="40"
                :description="t('module_perf.contractVersion.noTargetChanges')"
              />
              <div v-else class="mt-2 flex flex-col gap-2">
                <div
                  v-for="row in targetRows"
                  :key="row.key"
                  class="rounded-md border border-(--el-border-color-lighter) p-2"
                >
                  <div class="flex flex-wrap items-center gap-2">
                    <ElTag size="small" :type="changeTagType(row.change)">
                      {{ changeLabel(row.change) }}
                    </ElTag>
                    <span class="text-sm font-medium">{{ row.index_name || "—" }}</span>
                    <span class="text-xs text-(--el-text-color-secondary)">
                      {{ row.index_type || "" }}
                    </span>
                  </div>
                  <div v-if="row.changes?.length" class="mt-1 flex flex-col gap-1">
                    <div v-for="change in row.changes" :key="change.name" class="text-xs">
                      <span class="text-(--el-text-color-secondary)"
                        >{{ targetFieldLabel(change.name) }}：</span
                      >
                      <span class="text-(--el-color-danger)">{{
                        formatValue(change.oldValue)
                      }}</span>
                      <span class="mx-1">→</span>
                      <span class="text-(--el-color-success)">{{
                        formatValue(change.newValue)
                      }}</span>
                    </div>
                  </div>
                </div>
              </div>
            </template>
          </ElTabPane>
          <ElTabPane :label="t('module_perf.contractVersion.snapshotTab')" name="snapshot">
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
            <div class="mt-3">
              <b class="text-sm">{{ t("module_perf.myContract.targetsTitle") }}</b>
              <PerfContractTargetTable
                class="mt-2"
                :targets="snapshotTargets"
                :show-opinions="true"
              />
            </div>
          </ElTabPane>
        </ElTabs>
      </template>
    </FaDialog>
  </div>
</template>

<script setup lang="ts">
defineOptions({ name: "PerfContractVersionHistory" });

import type { ColumnOption } from "@/types/component";
import PerfContractAPI, {
  type PerfContractTargetItem,
  type PerfContractVersion,
  type PerfContractVersionDiff,
  type PerfContractVersionFieldChange,
} from "@/api/module_perf/contract";
import FaDialog from "@/components/modal/fa-dialog/index.vue";
import FaTable from "@/components/tables/fa-table/index.vue";
import PerfContractTargetTable from "./contract-target-table.vue";

const props = defineProps<{
  contractId: number;
  currentVersion?: number;
}>();

const { t } = useI18n();
const versions = ref<PerfContractVersion[]>([]);
const loading = ref(false);
const error = ref(false);
let requestSeq = 0;

const detailVisible = ref(false);
const current = ref<PerfContractVersion | null>(null);
const tab = ref<"diff" | "snapshot">("diff");

const fieldColumns = computed<ColumnOption[]>(() => [
  { prop: "name", label: t("module_perf.contractVersion.field"), width: 170, useSlot: true },
  { prop: "change", label: t("module_perf.contractVersion.change"), width: 80, useSlot: true },
  { prop: "before", label: t("module_perf.contractVersion.before"), minWidth: 220, useSlot: true },
  { prop: "after", label: t("module_perf.contractVersion.after"), minWidth: 220, useSlot: true },
]);

const detailTitle = computed(() =>
  current.value
    ? `${t("module_perf.contractVersion.detailTitle")} · V${current.value.version_no}`
    : ""
);

const diff = computed<PerfContractVersionDiff | null>(() => current.value?.diff ?? null);

const fieldRows = computed(() => {
  const value = diff.value;
  if (!value) return [];
  return [
    ...(value.fieldsAdded ?? []).map((item) => ({
      key: `added-${item.name}`,
      name: item.name,
      change: "added" as const,
      before: undefined,
      after: item.newValue,
    })),
    ...(value.fieldsUpdated ?? []).map((item) => ({
      key: `updated-${item.name}`,
      name: item.name,
      change: "updated" as const,
      before: item.oldValue,
      after: item.newValue,
    })),
    ...(value.fieldsDeleted ?? []).map((item) => ({
      key: `deleted-${item.name}`,
      name: item.name,
      change: "deleted" as const,
      before: item.oldValue,
      after: undefined,
    })),
  ];
});

const targetRows = computed(() => {
  const value = diff.value;
  if (!value) return [];
  return [
    ...(value.targetsAdded ?? []).map((item) => ({
      key: `added-${item.uuid ?? item.id ?? item.index_name}`,
      change: "added" as const,
      index_name: item.index_name,
      index_type: item.index_type,
      changes: [
        {
          name: "weight",
          oldValue: undefined,
          newValue: item.weight,
        } as PerfContractVersionFieldChange,
        {
          name: "cap_score",
          oldValue: undefined,
          newValue: item.cap_score,
        } as PerfContractVersionFieldChange,
      ].filter((change) => change.newValue != null),
    })),
    ...(value.targetsUpdated ?? []).map((item) => ({
      key: `updated-${item.uuid ?? item.id ?? item.index_name}`,
      change: "updated" as const,
      index_name: item.index_name,
      index_type: item.index_type,
      changes: item.changes ?? [],
    })),
    ...(value.targetsRemoved ?? []).map((item) => ({
      key: `removed-${item.uuid ?? item.id ?? item.index_name}`,
      change: "deleted" as const,
      index_name: item.index_name,
      index_type: item.index_type,
      changes: [],
    })),
  ];
});

const hasDiff = computed(() => fieldRows.value.length > 0 || targetRows.value.length > 0);

const snapshotTargets = computed(
  () => (current.value?.snapshot?.targets ?? []) as unknown as PerfContractTargetItem[]
);

const snapshotRows = computed(() => {
  const snapshot = current.value?.snapshot;
  if (!snapshot) return [];
  const rows: Array<{ key: string; label: string; value: string; span: number }> = [
    {
      key: "dept",
      label: t("module_perf.contractSummary.col.dept"),
      value: snapshot.dept_name || "—",
      span: 1,
    },
    {
      key: "period",
      label: t("module_perf.contractSummary.col.period"),
      value: snapshot.period_code || "—",
      span: 1,
    },
    {
      key: "partyB",
      label: t("module_perf.myContract.partyB"),
      value: snapshot.party_b_name || "—",
      span: 1,
    },
    {
      key: "partyA",
      label: t("module_perf.myContract.partyA"),
      value: snapshot.party_a_name || "—",
      span: 1,
    },
    {
      key: "partyBSignedAt",
      label: t("module_perf.contractVersion.partyBSignedAt"),
      value: snapshot.party_b_signed_time || "—",
      span: 1,
    },
    {
      key: "partyASignedAt",
      label: t("module_perf.contractVersion.partyASignedAt"),
      value: snapshot.party_a_signed_time || "—",
      span: 1,
    },
    {
      key: "signedAt",
      label: t("module_perf.myContract.signedAt"),
      value: snapshot.signed_time || "—",
      span: 1,
    },
    {
      key: "frozenAt",
      label: t("module_perf.contractVersion.frozenAt"),
      value: snapshot.frozen_time || "—",
      span: 1,
    },
  ];
  return rows;
});

async function load(): Promise<void> {
  const seq = ++requestSeq;
  loading.value = true;
  error.value = false;
  try {
    const response = await PerfContractAPI.contractVersions(props.contractId);
    if (seq !== requestSeq) return;
    versions.value = response.data.data ?? [];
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
  () => props.contractId,
  () => void load()
);

function isCurrent(version: PerfContractVersion): boolean {
  return version.version_no === props.currentVersion;
}

function openVersion(version: PerfContractVersion): void {
  current.value = version;
  tab.value = version.diff ? "diff" : "snapshot";
  detailVisible.value = true;
}

function diffCount(version: PerfContractVersion): number {
  const value = version.diff;
  if (!value) return 0;
  return (
    (value.fieldsAdded?.length ?? 0) +
    (value.fieldsUpdated?.length ?? 0) +
    (value.fieldsDeleted?.length ?? 0) +
    (value.targetsAdded?.length ?? 0) +
    (value.targetsRemoved?.length ?? 0) +
    (value.targetsUpdated?.length ?? 0)
  );
}

function versionTypeLabel(type?: string): string {
  return type === "amended"
    ? t("module_perf.contractVersion.typeAmended")
    : t("module_perf.contractVersion.typeSigned");
}

function originLabel(origin?: string): string {
  return origin === "backfill"
    ? t("module_perf.contractVersion.originBackfill")
    : t("module_perf.contractVersion.originSigning");
}

function originTagType(origin?: string): "success" | "warning" {
  return origin === "backfill" ? "warning" : "success";
}

function changeLabel(change: "added" | "updated" | "deleted"): string {
  if (change === "added") return t("module_perf.contractVersion.added");
  if (change === "deleted") return t("module_perf.contractVersion.deleted");
  return t("module_perf.contractVersion.updated");
}

function changeTagType(change: "added" | "updated" | "deleted"): "success" | "warning" | "danger" {
  if (change === "added") return "success";
  if (change === "deleted") return "danger";
  return "warning";
}

const HEADER_FIELD_LABEL_KEYS: Record<string, string> = {
  period_code: "module_perf.contractSummary.col.period",
  dept_name: "module_perf.contractSummary.col.dept",
  dept_type: "module_perf.contractSummary.col.deptType",
  owner_name: "module_perf.contractSummary.col.owner",
  party_a_name: "module_perf.myContract.partyA",
  party_b_name: "module_perf.myContract.partyB",
  party_b_signed_time: "module_perf.contractVersion.partyBSignedAt",
  party_a_signed_time: "module_perf.contractVersion.partyASignedAt",
  signed_time: "module_perf.myContract.signedAt",
  target_count: "module_perf.contractSummary.col.targetCount",
  weight_total: "module_perf.contractSummary.col.weightTotal",
  cap_score_total: "module_perf.contractSummary.col.capTotal",
  team_weight_total: "module_perf.contractTarget.col.teamWeight",
};

const TARGET_FIELD_LABEL_KEYS: Record<string, string> = {
  seq: "module_perf.contractTarget.col.seq",
  source: "module_perf.contractTarget.sourceLabel",
  strategy_name: "module_perf.contractTarget.col.strategy",
  index_name: "module_perf.contractTarget.col.index",
  index_type: "module_perf.contractTarget.col.type",
  measure_dimension: "module_perf.contractTarget.col.dimension",
  annual_target: "module_perf.contractTarget.col.target",
  weight: "module_perf.contractTarget.col.weight",
  cap_score: "module_perf.contractTarget.col.capScore",
  review_opinion: "module_perf.contractTarget.col.reviewOpinion",
  emt_opinion: "module_perf.contractTarget.col.emtOpinion",
  coo_opinion: "module_perf.contractTarget.col.cooOpinion",
  ceo_opinion: "module_perf.contractTarget.col.ceoOpinion",
};

function fieldLabel(name: string): string {
  const key = HEADER_FIELD_LABEL_KEYS[name];
  return key ? t(key) : name;
}

function targetFieldLabel(name: string): string {
  const key = TARGET_FIELD_LABEL_KEYS[name];
  return key ? t(key) : name;
}

function formatValue(value: unknown): string {
  if (value === null || value === undefined || value === "") return "—";
  if (Array.isArray(value)) return value.length ? value.map(String).join("、") : "—";
  if (typeof value === "object") return JSON.stringify(value);
  return String(value);
}
</script>
