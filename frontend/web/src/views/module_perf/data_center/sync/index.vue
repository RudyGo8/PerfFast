<!-- 数据同步：四个数据域的真实同步/快照状态；不使用模拟行。 -->
<template>
  <div class="fa-full-height">
    <ElCard class="fa-card-xs fa-card-surface mt-0 shrink-0" :body-style="{ padding: '14px 18px' }">
      <div class="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 class="m-0 text-h2 font-semibold">{{ t("module_perf.dataCenter.sync.title") }}</h2>
          <p class="m-0 mt-1 text-body text-(--el-text-color-secondary)">
            {{ t("module_perf.dataCenter.sync.desc") }}
          </p>
        </div>
        <ElButton :icon="Refresh" :loading="loading" @click="load()">
          {{ t("module_perf.dataCenter.common.refresh") }}
        </ElButton>
      </div>
    </ElCard>

    <div v-if="error" class="mt-3">
      <ElAlert type="error" :closable="false" show-icon>
        <template #title>{{ t("module_perf.dataCenter.common.errorTitle") }}</template>
        <div class="flex flex-wrap items-center gap-2">
          <span>{{ error }}</span>
          <ElButton size="small" type="primary" plain @click="load()">
            {{ t("module_perf.dataCenter.common.retry") }}
          </ElButton>
        </div>
      </ElAlert>
    </div>

    <div class="mt-3 grid grid-cols-2 gap-3 lg:grid-cols-4">
      <ElCard
        v-for="card in summaryCards"
        :key="card.key"
        class="fa-card-xs fa-card-surface fa-theme-data mt-0"
        shadow="never"
      >
        <div class="text-caption text-(--el-text-color-secondary)">{{ card.label }}</div>
        <div class="mt-1 text-h2 font-semibold">{{ card.value }}</div>
      </ElCard>
    </div>

    <ElCard class="fa-table-card mt-3 min-h-0 flex-1" :body-style="{ padding: '0' }">
      <div
        class="flex shrink-0 items-center justify-between gap-2 border-b border-(--el-border-color-lighter) px-4 py-2.5"
      >
        <b class="text-h3 font-semibold">{{ t("module_perf.dataCenter.sync.title") }}</b>
        <span class="text-caption text-(--el-text-color-secondary)">
          {{ t("module_perf.dataCenter.sync.lastSync") }}：{{
            formatDateTime(status?.summary.last_sync_at)
          }}
        </span>
      </div>
      <FaTable
        :loading="loading"
        row-key="domain"
        :data="status?.domains ?? []"
        :columns="columns"
        :empty-text="t('module_perf.dataCenter.common.notSynced')"
      />
    </ElCard>
  </div>
</template>

<script setup lang="ts">
defineOptions({ name: "ModulePerfDataSync", inheritAttrs: false });

import PerfDataCenterAPI, {
  type DataCenterStatus,
  type DataDomainStatus,
} from "@/api/module_perf/data_center";
import FaTable from "@/components/tables/fa-table/index.vue";
import { useAuth } from "@/hooks/core/useAuth";
import { formatToDateTime, renderTableOperationCell, type TableOperationAction } from "@utils";
import { ElAlert, ElButton, ElCard, ElMessage, ElTag } from "element-plus";
import { Refresh } from "@element-plus/icons-vue";
import { h } from "vue";
import { useDataCenterLabels } from "../components/data-center-labels";
import type { ColumnOption } from "@/types/component";

const { t } = useI18n();
const router = useRouter();
const { hasAuth } = useAuth();
const { domainLabel, providerLabel, freshnessLabel, freshnessTagType } = useDataCenterLabels();

const status = ref<DataCenterStatus | null>(null);
const loading = ref(false);
const error = ref("");
let loaded = false;

const summaryCards = computed(() => {
  const summary = status.value?.summary;
  return [
    {
      key: "domains",
      label: t("module_perf.dataCenter.sync.domainTotal"),
      value: summary?.domain_total ?? 0,
    },
    {
      key: "fresh",
      label: t("module_perf.dataCenter.sync.freshCount"),
      value: summary?.fresh_count ?? 0,
    },
    {
      key: "stale",
      label: t("module_perf.dataCenter.sync.staleCount"),
      value: summary?.stale_count ?? 0,
    },
    {
      key: "issues",
      label: t("module_perf.dataCenter.sync.openIssueCount"),
      value: summary?.open_issue_count ?? 0,
    },
  ];
});

async function load(silent = false) {
  if (!silent) loading.value = true;
  error.value = "";
  try {
    const response = await PerfDataCenterAPI.getStatus();
    status.value = response.data.data;
    loaded = true;
  } catch {
    error.value = t("module_perf.dataCenter.common.loadFailed");
  } finally {
    loading.value = false;
  }
}

function formatDateTime(value?: string | null) {
  return value ? formatToDateTime(value) : t("module_perf.dataCenter.common.notSynced");
}

function buildActions(row: DataDomainStatus): TableOperationAction[] {
  const actions: TableOperationAction[] = [];
  if (hasAuth("module_perf:data_sync:run")) {
    actions.push({
      key: "sync",
      label:
        row.domain === "feishu_org"
          ? t("module_perf.dataCenter.sync.actionRefreshStatus")
          : t("module_perf.dataCenter.sync.actionSync"),
      artType: "edit",
      run: () => void syncDomain(row),
    });
  }
  if (hasAuth("module_perf:data_snapshot:create") && row.provider === "internal") {
    actions.push({
      key: "snapshot",
      label: t("module_perf.dataCenter.sync.actionSnapshot"),
      artType: "add",
      run: () => void createSnapshot(row),
    });
  }
  if (hasAuth("module_perf:data_quality:query")) {
    actions.push({
      key: "issues",
      label: t("module_perf.dataCenter.sync.actionIssues"),
      artType: "view",
      run: () => void router.push({ path: "/data-center/quality", query: { domain: row.domain } }),
    });
  }
  actions.push({
    key: "business",
    label: t("module_perf.dataCenter.sync.actionBusiness"),
    artType: "view",
    run: () => void router.push(row.route),
  });
  return actions;
}

async function syncDomain(row: DataDomainStatus) {
  if (loading.value) return;
  loading.value = true;
  try {
    const response = await PerfDataCenterAPI.sync(row.domain);
    const snapshot = response.data.data;
    if (snapshot.status === "completed") {
      ElMessage.success(
        t("module_perf.dataCenter.sync.syncSuccess", { domain: domainLabel(row.domain) })
      );
    } else {
      ElMessage.warning(
        t("module_perf.dataCenter.sync.syncPartial", {
          domain: domainLabel(row.domain),
          message: snapshot.error || t("module_perf.dataCenter.common.empty"),
        })
      );
    }
    await load(true);
  } catch {
    ElMessage.error(t("module_perf.dataCenter.sync.syncFailed"));
  } finally {
    loading.value = false;
  }
}

async function createSnapshot(row: DataDomainStatus) {
  try {
    await PerfDataCenterAPI.createSnapshot(row.domain);
    ElMessage.success(t("module_perf.dataCenter.snapshot.createSuccess"));
    await load(true);
  } catch (err: any) {
    ElMessage.error(err?.message || t("module_perf.dataCenter.common.loadFailed"));
  }
}

const columns = computed<ColumnOption[]>(() => [
  {
    prop: "domain",
    label: t("module_perf.dataCenter.sync.colDomain"),
    minWidth: 130,
    formatter: (row: DataDomainStatus) => domainLabel(row.domain),
  },
  {
    prop: "source_name",
    label: t("module_perf.dataCenter.sync.colSource"),
    minWidth: 160,
    formatter: (row: DataDomainStatus) =>
      row.source_name
        ? `${providerLabel(row.provider)} · ${row.source_name}`
        : providerLabel(row.provider),
  },
  {
    prop: "sync_mode",
    label: t("module_perf.dataCenter.sync.colMode"),
    width: 100,
    formatter: (row: DataDomainStatus) =>
      row.sync_mode === "aggregate"
        ? t("module_perf.dataCenter.sync.modeAggregate")
        : t("module_perf.dataCenter.sync.modeStatus"),
  },
  {
    prop: "last_snapshot_at",
    label: t("module_perf.dataCenter.sync.colLast"),
    width: 170,
    formatter: (row: DataDomainStatus) => formatDateTime(row.last_snapshot_at),
  },
  {
    prop: "latest_batch",
    label: t("module_perf.dataCenter.sync.colBatch"),
    minWidth: 190,
    showOverflowTooltip: true,
    formatter: (row: DataDomainStatus) => row.latest_batch ?? "—",
  },
  {
    prop: "record_count",
    label: t("module_perf.dataCenter.sync.colCount"),
    width: 100,
    align: "right",
    formatter: (row: DataDomainStatus) => (row.record_count == null ? "—" : row.record_count),
  },
  {
    prop: "freshness",
    label: t("module_perf.dataCenter.sync.colFreshness"),
    width: 120,
    formatter: (row: DataDomainStatus) =>
      h(ElTag, { size: "small", type: freshnessTagType(row.freshness) }, () =>
        freshnessLabel(row.freshness)
      ),
  },
  {
    prop: "open_issues",
    label: t("module_perf.dataCenter.sync.colIssues"),
    width: 90,
    align: "right",
    formatter: (row: DataDomainStatus) => row.open_issues,
  },
  {
    prop: "operation",
    label: t("module_perf.dataCenter.sync.colActions"),
    width: 240,
    fixed: "right",
    align: "center",
    formatter: (row: DataDomainStatus) =>
      renderTableOperationCell(buildActions(row), {
        wrapperClass: "inline-flex flex-wrap items-center justify-center gap-1",
      }),
  },
]);

onMounted(() => void load());
onActivated(() => {
  if (loaded) void load(true);
});
</script>
