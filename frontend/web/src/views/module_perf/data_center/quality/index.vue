<!-- 数据质量：真实业务表只读巡检结果 + 解决/忽略处理；不生成示例问题。 -->
<template>
  <div class="fa-full-height">
    <ElCard class="fa-card-xs fa-card-surface mt-0 shrink-0" :body-style="{ padding: '14px 18px' }">
      <div class="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 class="m-0 text-h2 font-semibold">{{ t("module_perf.dataCenter.quality.title") }}</h2>
          <p class="m-0 mt-1 text-body text-(--el-text-color-secondary)">
            {{ t("module_perf.dataCenter.quality.desc") }}
          </p>
        </div>
        <div class="flex flex-wrap items-center gap-2">
          <span class="text-caption text-(--el-text-color-secondary)">
            {{ t("module_perf.dataCenter.quality.lastScan") }}：{{ lastScanText }}
          </span>
          <ElButton
            v-if="hasAuth('module_perf:data_quality:query')"
            plain
            :icon="DataAnalysis"
            @click="insightVisible = true"
          >
            {{ t("module_perf.insightAi.openData") }}
          </ElButton>
          <ElDropdown v-if="canHandle" trigger="click" :disabled="scanning" @command="handleScan">
            <ElButton type="primary" :loading="scanning" :icon="Search">
              {{ t("module_perf.dataCenter.quality.scan") }}
              <ElIcon class="ml-1"><ArrowDown /></ElIcon>
            </ElButton>
            <template #dropdown>
              <ElDropdownMenu>
                <ElDropdownItem command="all">
                  {{ t("module_perf.dataCenter.quality.scanAll") }}
                </ElDropdownItem>
                <ElDropdownItem v-for="domain in DATA_DOMAIN_KEYS" :key="domain" :command="domain">
                  {{ domainLabel(domain) }}
                </ElDropdownItem>
              </ElDropdownMenu>
            </template>
          </ElDropdown>
        </div>
      </div>
    </ElCard>

    <div class="mt-3 grid grid-cols-2 gap-3 lg:grid-cols-5">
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

    <FaSearchBar
      v-show="showSearchBar"
      ref="searchBarRef"
      v-model="searchForm"
      :items="searchItems"
      :span="4"
      :is-expand="false"
      :show-expand="false"
      :show-reset="true"
      :show-search="true"
      @search="handleSearch"
      @reset="handleReset"
    />

    <ElCard
      class="fa-table-card mt-3 min-h-0 flex-1"
      :style="{ 'margin-top': showSearchBar ? '12px' : '0' }"
    >
      <FaTableHeader
        v-model:columns="columnChecks"
        v-model:showSearchBar="showSearchBar"
        :loading="loading"
        @refresh="refreshAll"
      >
        <template #left>
          <b class="text-h3 font-semibold">{{ t("module_perf.dataCenter.quality.title") }}</b>
        </template>
      </FaTableHeader>

      <div v-if="pageError" class="p-2">
        <ElAlert type="error" :closable="false" show-icon>
          <template #title>{{ t("module_perf.dataCenter.common.errorTitle") }}</template>
          <div class="flex flex-wrap items-center gap-2">
            <span>{{ pageError.message || t("module_perf.dataCenter.common.loadFailed") }}</span>
            <ElButton size="small" type="primary" plain @click="refreshAll">
              {{ t("module_perf.dataCenter.common.retry") }}
            </ElButton>
          </div>
        </ElAlert>
      </div>

      <FaTable
        v-else
        :loading="loading"
        row-key="id"
        :data="data"
        :columns="columns"
        :pagination="pagination"
        :empty-text="emptyText"
        @pagination:size-change="handleSizeChange"
        @pagination:current-change="handleCurrentChange"
      />
    </ElCard>

    <FaDrawer
      v-model="detailVisible"
      :title="t('module_perf.dataCenter.quality.detailTitle')"
      size="720px"
    >
      <template v-if="detailIssue">
        <ElDescriptions :column="1" border size="small" label-width="110" class="mb-4">
          <ElDescriptionsItem :label="t('module_perf.dataCenter.quality.colDomain')">
            {{ domainLabel(detailIssue.domain) }}
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="t('module_perf.dataCenter.quality.colSeverity')">
            <ElTag :type="severityTagType(detailIssue.severity)" size="small">
              {{ severityLabel(detailIssue.severity) }}
            </ElTag>
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="t('module_perf.dataCenter.quality.colRule')" :span="2">
            {{ ruleLabel(detailIssue.rule_code) }}
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="t('module_perf.dataCenter.quality.colTarget')" :span="2">
            {{ detailIssue.target_name || detailIssue.target_id || "—" }}
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="t('module_perf.dataCenter.quality.colFirstSeen')">
            {{ formatDateTime(detailIssue.first_seen_at) }}
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="t('module_perf.dataCenter.quality.colLastSeen')">
            {{ formatDateTime(detailIssue.last_seen_at) }}
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="t('module_perf.dataCenter.quality.colStatus')">
            <ElTag :type="qualityTagType(detailIssue.status)" size="small">
              {{ qualityStatusLabel(detailIssue.status) }}
            </ElTag>
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="t('module_perf.dataCenter.quality.colHandler')">
            {{ detailIssue.resolved_name || "—" }}
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="t('module_perf.dataCenter.quality.colDetail')" :span="2">
            {{ detailIssue.detail }}
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="t('module_perf.dataCenter.quality.resolution')" :span="2">
            {{ detailIssue.resolution_note || t("module_perf.dataCenter.quality.noResolution") }}
          </ElDescriptionsItem>
        </ElDescriptions>
        <div class="flex justify-end gap-2">
          <ElButton @click="router.push(DATA_DOMAIN_ROUTES[detailIssue.domain])">
            {{ t("module_perf.dataCenter.sync.actionBusiness") }}
          </ElButton>
          <ElButton
            v-if="canHandle && detailIssue.status === 'open'"
            type="primary"
            @click="openHandle(detailIssue, 'resolved')"
          >
            {{ t("module_perf.dataCenter.quality.actionResolve") }}
          </ElButton>
        </div>
      </template>
    </FaDrawer>

    <PerfInsightAiDrawer v-model="insightVisible" mode="data" />
  </div>
</template>

<script setup lang="ts">
defineOptions({ name: "ModulePerfDataQuality", inheritAttrs: false });

import PerfDataCenterAPI, {
  type DataDomain,
  type QualityIssueItem,
  type QualitySeverity,
  type QualityStatus,
  type QualitySummary,
} from "@/api/module_perf/data_center";
import type { SearchFormItem } from "@/components/forms/fa-search-bar/index.vue";
import FaSearchBar from "@/components/forms/fa-search-bar/index.vue";
import FaTable from "@/components/tables/fa-table/index.vue";
import FaTableHeader from "@/components/tables/fa-table-header/index.vue";
import FaDrawer from "@/components/modal/fa-drawer/index.vue";
import { useAuth } from "@/hooks/core/useAuth";
import { formatToDateTime, type TableError } from "@utils";
import {
  ElAlert,
  ElButton,
  ElCard,
  ElDescriptions,
  ElDescriptionsItem,
  ElDropdown,
  ElDropdownItem,
  ElDropdownMenu,
  ElIcon,
  ElMessage,
  ElMessageBox,
  ElTag,
} from "element-plus";
import { ArrowDown, DataAnalysis, Search } from "@element-plus/icons-vue";
import { h } from "vue";
import { useRoute, useRouter } from "vue-router";
import {
  DATA_DOMAIN_KEYS,
  DATA_DOMAIN_ROUTES,
  QUALITY_RULE_CODES,
  useDataCenterLabels,
} from "../components/data-center-labels";
import type { ColumnOption } from "@/types/component";
import PerfInsightAiDrawer from "@/views/module_perf/components/insight-ai-drawer.vue";

const { t } = useI18n();
const route = useRoute();
const router = useRouter();
const { hasAuth } = useAuth();
const {
  domainOptions,
  domainLabel,
  severityLabel,
  severityTagType,
  qualityStatusLabel,
  qualityTagType,
  ruleLabel,
} = useDataCenterLabels();
const canHandle = computed(() => hasAuth("module_perf:data_quality:handle"));

const insightVisible = ref(false);
const showSearchBar = ref(true);
const searchBarRef = ref<InstanceType<typeof FaSearchBar> | null>(null);
const searchForm = ref<{
  domain?: DataDomain;
  rule_code?: string;
  severity?: QualitySeverity;
  status?: QualityStatus;
  keyword?: string;
}>({ status: "open" });

const searchItems = computed<SearchFormItem[]>(() => [
  {
    label: t("module_perf.dataCenter.quality.colDomain"),
    key: "domain",
    type: "select",
    props: {
      options: domainOptions.value,
      clearable: true,
      placeholder: t("module_perf.dataCenter.common.all"),
    },
  },
  {
    label: t("module_perf.dataCenter.quality.colRule"),
    key: "rule_code",
    type: "select",
    props: {
      options: QUALITY_RULE_CODES.map((value) => ({ value, label: ruleLabel(value) })),
      clearable: true,
      filterable: true,
      placeholder: t("module_perf.dataCenter.common.all"),
    },
  },
  {
    label: t("module_perf.dataCenter.quality.colSeverity"),
    key: "severity",
    type: "select",
    props: {
      options: (["high", "medium", "low"] as QualitySeverity[]).map((value) => ({
        value,
        label: severityLabel(value),
      })),
      clearable: true,
      placeholder: t("module_perf.dataCenter.common.all"),
    },
  },
  {
    label: t("module_perf.dataCenter.quality.colStatus"),
    key: "status",
    type: "select",
    props: {
      options: (["open", "resolved", "ignored"] as QualityStatus[]).map((value) => ({
        value,
        label: qualityStatusLabel(value),
      })),
      clearable: true,
      placeholder: t("module_perf.dataCenter.common.all"),
    },
  },
  {
    label: t("module_perf.dataCenter.quality.colTarget"),
    key: "keyword",
    type: "input",
    props: { clearable: true },
  },
]);

const pageError = ref<TableError | null>(null);
const {
  data,
  loading,
  pagination,
  columnChecks,
  replaceSearchParams,
  getData,
  refreshData,
  handleSizeChange,
  handleCurrentChange,
} = useTable({
  core: {
    apiFn: PerfDataCenterAPI.listQualityIssues,
    apiParams: { page_no: 1, page_size: 20 },
    immediate: false,
  },
  hooks: {
    onSuccess: () => (pageError.value = null),
    onError: (err) => (pageError.value = err),
  },
});

const summary = ref<QualitySummary | null>(null);
const summaryCards = computed(() => [
  {
    key: "open",
    label: t("module_perf.dataCenter.quality.summaryOpen"),
    value: summary.value?.open_count ?? 0,
  },
  {
    key: "high",
    label: t("module_perf.dataCenter.quality.summaryHigh"),
    value: summary.value?.high_count ?? 0,
  },
  {
    key: "medium",
    label: t("module_perf.dataCenter.quality.summaryMedium"),
    value: summary.value?.medium_count ?? 0,
  },
  {
    key: "low",
    label: t("module_perf.dataCenter.quality.summaryLow"),
    value: summary.value?.low_count ?? 0,
  },
  {
    key: "resolved",
    label: t("module_perf.dataCenter.quality.summaryResolved"),
    value: summary.value?.resolved_count ?? 0,
  },
]);
const lastScanText = computed(() =>
  summary.value?.last_scan_at
    ? formatToDateTime(summary.value.last_scan_at)
    : t("module_perf.dataCenter.quality.neverScanned")
);
const emptyText = computed(() =>
  summary.value?.last_scan_at
    ? t("module_perf.dataCenter.quality.emptyOpen")
    : t("module_perf.dataCenter.quality.emptyScanHint")
);

async function loadSummary() {
  try {
    const response = await PerfDataCenterAPI.getQualitySummary();
    summary.value = response.data.data;
  } catch {
    // 总览失败不影响列表；列表自身会给出错误态
  }
}

async function refreshAll() {
  await Promise.all([loadSummary(), refreshData()]);
}

async function handleSearch(params: typeof searchForm.value) {
  await searchBarRef.value?.validate?.();
  replaceSearchParams({
    ...params,
    keyword: params.keyword?.trim() || undefined,
  });
  await getData();
}
function handleReset() {
  searchForm.value = { status: "open" };
  void handleSearch({ status: "open" });
}

function formatDateTime(value?: string | null) {
  return value ? formatToDateTime(value) : "—";
}

const scanning = ref(false);
async function handleScan(command: string) {
  if (scanning.value) return;
  scanning.value = true;
  try {
    const domain = command === "all" ? undefined : (command as DataDomain);
    const response = await PerfDataCenterAPI.scanQuality(domain);
    const result = response.data.data;
    ElMessage.success(
      t("module_perf.dataCenter.quality.scanSuccess", {
        count: result.issue_count,
        newCount: result.new_count,
        resolved: result.resolved_count,
      })
    );
    await refreshAll();
  } catch (error: any) {
    ElMessage.error(error?.message || t("module_perf.dataCenter.common.loadFailed"));
  } finally {
    scanning.value = false;
  }
}

const detailVisible = ref(false);
const detailIssue = ref<QualityIssueItem | null>(null);
function openDetail(row: QualityIssueItem) {
  detailIssue.value = row;
  detailVisible.value = true;
}

async function openHandle(row: QualityIssueItem, action: "resolved" | "ignored") {
  try {
    const { value } = await ElMessageBox.prompt(
      t("module_perf.dataCenter.quality.handleNote"),
      t(`module_perf.dataCenter.quality.${action === "resolved" ? "resolveTitle" : "ignoreTitle"}`),
      {
        confirmButtonText: t("module_perf.dataCenter.common.confirm"),
        cancelButtonText: t("module_perf.dataCenter.common.cancel"),
        inputType: "textarea",
      }
    );
    if (action === "resolved") await PerfDataCenterAPI.resolveIssue(row.id!, value || "");
    else await PerfDataCenterAPI.ignoreIssue(row.id!, value || "");
    ElMessage.success(t("module_perf.dataCenter.quality.handleSuccess"));
    detailVisible.value = false;
    await refreshAll();
  } catch (error: any) {
    if (error === "cancel" || error === "close") return;
    ElMessage.error(error?.message || t("module_perf.dataCenter.common.loadFailed"));
  }
}

const columns = computed<ColumnOption[]>(() => [
  {
    prop: "severity",
    label: t("module_perf.dataCenter.quality.colSeverity"),
    width: 90,
    formatter: (row: QualityIssueItem) =>
      h(ElTag, { size: "small", type: severityTagType(row.severity) }, () =>
        severityLabel(row.severity)
      ),
  },
  {
    prop: "rule_code",
    label: t("module_perf.dataCenter.quality.colRule"),
    minWidth: 190,
    formatter: (row: QualityIssueItem) => ruleLabel(row.rule_code),
  },
  {
    prop: "domain",
    label: t("module_perf.dataCenter.quality.colDomain"),
    width: 120,
    formatter: (row: QualityIssueItem) => domainLabel(row.domain),
  },
  {
    prop: "target_name",
    label: t("module_perf.dataCenter.quality.colTarget"),
    minWidth: 170,
    showOverflowTooltip: true,
    formatter: (row: QualityIssueItem) => row.target_name || row.target_id || "—",
  },
  {
    prop: "detail",
    label: t("module_perf.dataCenter.quality.colDetail"),
    minWidth: 260,
    showOverflowTooltip: true,
  },
  {
    prop: "last_seen_at",
    label: t("module_perf.dataCenter.quality.colLastSeen"),
    width: 165,
    formatter: (row: QualityIssueItem) => formatToDateTime(row.last_seen_at),
  },
  {
    prop: "status",
    label: t("module_perf.dataCenter.quality.colStatus"),
    width: 100,
    formatter: (row: QualityIssueItem) =>
      h(ElTag, { size: "small", type: qualityTagType(row.status) }, () =>
        qualityStatusLabel(row.status)
      ),
  },
  {
    prop: "resolved_name",
    label: t("module_perf.dataCenter.quality.colHandler"),
    width: 100,
    formatter: (row: QualityIssueItem) => row.resolved_name || "—",
  },
  {
    prop: "operation",
    label: t("module_perf.dataCenter.quality.colActions"),
    width: 190,
    fixed: "right",
    align: "center",
    formatter: (row: QualityIssueItem) =>
      h("div", { class: "inline-flex flex-wrap items-center justify-center gap-1" }, [
        h(ElButton, { link: true, type: "primary", onClick: () => openDetail(row) }, () =>
          t("module_perf.dataCenter.common.detail")
        ),
        canHandle.value && row.status === "open"
          ? h(
              ElButton,
              { link: true, type: "primary", onClick: () => void openHandle(row, "resolved") },
              () => t("module_perf.dataCenter.quality.actionResolve")
            )
          : null,
        canHandle.value && row.status === "open"
          ? h(
              ElButton,
              { link: true, type: "info", onClick: () => void openHandle(row, "ignored") },
              () => t("module_perf.dataCenter.quality.actionIgnore")
            )
          : null,
      ]),
  },
]);

onMounted(async () => {
  const domain = route.query.domain as DataDomain | undefined;
  const initial = {
    status: "open" as QualityStatus,
    ...(domain && DATA_DOMAIN_KEYS.includes(domain) ? { domain } : {}),
  };
  searchForm.value = initial;
  replaceSearchParams(initial);
  await Promise.all([loadSummary(), getData()]);
});
</script>
