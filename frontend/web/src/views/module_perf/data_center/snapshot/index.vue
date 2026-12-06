<!-- 数据快照：聚合指标快照列表 + 详情差异；不保存业务原始行。 -->
<template>
  <div class="fa-full-height">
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

    <ElCard class="fa-table-card" :style="{ 'margin-top': showSearchBar ? '12px' : '0' }">
      <FaTableHeader
        v-model:columns="columnChecks"
        v-model:showSearchBar="showSearchBar"
        :loading="loading"
        @refresh="refreshData"
      >
        <template #left>
          <div class="flex flex-wrap items-center gap-2">
            <b class="text-h3 font-semibold">{{ t("module_perf.dataCenter.snapshot.title") }}</b>
            <span class="text-caption text-(--el-text-color-secondary)">
              {{ t("module_perf.dataCenter.snapshot.desc") }}
            </span>
          </div>
        </template>
        <template #right>
          <ElButton
            v-hasPerm="'module_perf:data_snapshot:create'"
            type="primary"
            :icon="Plus"
            @click="openCreate"
          >
            {{ t("module_perf.dataCenter.snapshot.create") }}
          </ElButton>
        </template>
      </FaTableHeader>

      <div v-if="pageError" class="p-2">
        <ElAlert type="error" :closable="false" show-icon>
          <template #title>{{ t("module_perf.dataCenter.common.errorTitle") }}</template>
          <div class="flex flex-wrap items-center gap-2">
            <span>{{ pageError.message || t("module_perf.dataCenter.common.loadFailed") }}</span>
            <ElButton size="small" type="primary" plain @click="refreshData">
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
        :empty-text="t('module_perf.dataCenter.common.empty')"
        @pagination:size-change="handleSizeChange"
        @pagination:current-change="handleCurrentChange"
      />
    </ElCard>

    <FaDialog
      v-model="createVisible"
      :title="t('module_perf.dataCenter.snapshot.createTitle')"
      width="520px"
      form-mode="create"
      :confirm-loading="creating"
      :confirm-text="t('module_perf.dataCenter.snapshot.create')"
      @cancel="createVisible = false"
      @confirm="handleCreate"
    >
      <p class="mb-3 mt-0 text-body text-(--el-text-color-secondary)">
        {{ t("module_perf.dataCenter.snapshot.createHint") }}
      </p>
      <FaForm
        v-model="createForm"
        :items="createItems"
        :show-reset="false"
        :show-submit="false"
        label-position="top"
        :span="24"
      />
    </FaDialog>

    <SnapshotDetailDrawer v-model="detailVisible" :snapshot="detailSnapshot" />
  </div>
</template>

<script setup lang="ts">
defineOptions({ name: "ModulePerfDataSnapshot", inheritAttrs: false });

import PerfDataCenterAPI, {
  type DataDomain,
  type DataSnapshotItem,
  type SnapshotStatus,
  type SnapshotTrigger,
} from "@/api/module_perf/data_center";
import type { SearchFormItem } from "@/components/forms/fa-search-bar/index.vue";
import FaSearchBar from "@/components/forms/fa-search-bar/index.vue";
import FaForm from "@/components/forms/fa-form/index.vue";
import FaTable from "@/components/tables/fa-table/index.vue";
import FaTableHeader from "@/components/tables/fa-table-header/index.vue";
import FaDialog from "@/components/modal/fa-dialog/index.vue";
import { ElAlert, ElButton, ElCard, ElMessage, ElTag } from "element-plus";
import { Plus } from "@element-plus/icons-vue";
import { formatToDateTime, type TableError } from "@utils";
import { h } from "vue";
import { useDataCenterLabels, shortChecksum } from "../components/data-center-labels";
import SnapshotDetailDrawer from "../components/snapshot-detail-drawer.vue";
import type { ColumnOption } from "@/types/component";

const { t } = useI18n();
const { domainOptions, domainLabel, snapshotStatusLabel, snapshotTagType, triggerLabel } =
  useDataCenterLabels();

const showSearchBar = ref(true);
const searchBarRef = ref<InstanceType<typeof FaSearchBar> | null>(null);
const searchForm = ref<{
  domain?: DataDomain;
  status?: SnapshotStatus;
  trigger?: SnapshotTrigger;
  keyword?: string;
}>({});

const searchItems = computed<SearchFormItem[]>(() => [
  {
    label: t("module_perf.dataCenter.snapshot.colDomain"),
    key: "domain",
    type: "select",
    props: {
      options: domainOptions.value,
      clearable: true,
      placeholder: t("module_perf.dataCenter.common.all"),
    },
  },
  {
    label: t("module_perf.dataCenter.snapshot.colStatus"),
    key: "status",
    type: "select",
    props: {
      options: (["completed", "partial", "failed"] as SnapshotStatus[]).map((value) => ({
        value,
        label: snapshotStatusLabel(value),
      })),
      clearable: true,
      placeholder: t("module_perf.dataCenter.common.all"),
    },
  },
  {
    label: t("module_perf.dataCenter.snapshot.colTrigger"),
    key: "trigger",
    type: "select",
    props: {
      options: (["sync", "manual"] as SnapshotTrigger[]).map((value) => ({
        value,
        label: triggerLabel(value),
      })),
      clearable: true,
      placeholder: t("module_perf.dataCenter.common.all"),
    },
  },
  {
    label: t("module_perf.dataCenter.snapshot.filterKeyword"),
    key: "keyword",
    type: "input",
    props: { clearable: true, placeholder: t("module_perf.dataCenter.snapshot.filterKeyword") },
  },
]);

const pageError = ref<TableError | null>(null);
const {
  data,
  loading,
  pagination,
  columnChecks,
  replaceSearchParams,
  refreshData,
  getData,
  handleSizeChange,
  handleCurrentChange,
} = useTable({
  core: {
    apiFn: PerfDataCenterAPI.listSnapshots,
    apiParams: { page_no: 1, page_size: 20 },
    immediate: true,
  },
  hooks: {
    onSuccess: () => (pageError.value = null),
    onError: (err) => (pageError.value = err),
  },
});

async function handleSearch(params: typeof searchForm.value) {
  await searchBarRef.value?.validate?.();
  replaceSearchParams({ ...params, keyword: params.keyword?.trim() || undefined });
  await getData();
}
function handleReset() {
  searchForm.value = {};
  void handleSearch({});
}

const createVisible = ref(false);
const creating = ref(false);
const createForm = ref<{ domain?: DataDomain }>({ domain: "index_library" });
const createItems = computed(() => [
  {
    key: "domain",
    label: t("module_perf.dataCenter.snapshot.selectDomain"),
    type: "select",
    span: 24,
    props: {
      options: domainOptions.value.filter((item) => item.value !== "feishu_org"),
      placeholder: t("module_perf.dataCenter.snapshot.selectDomain"),
    },
  },
]);
function openCreate() {
  createForm.value = { domain: "index_library" };
  createVisible.value = true;
}
async function handleCreate() {
  if (!createForm.value.domain || creating.value) return;
  creating.value = true;
  try {
    await PerfDataCenterAPI.createSnapshot(createForm.value.domain);
    ElMessage.success(t("module_perf.dataCenter.snapshot.createSuccess"));
    createVisible.value = false;
    await refreshData();
  } catch (error: any) {
    ElMessage.error(error?.message || t("module_perf.dataCenter.common.loadFailed"));
  } finally {
    creating.value = false;
  }
}

const detailVisible = ref(false);
const detailSnapshot = ref<DataSnapshotItem | null>(null);
function openDetail(row: DataSnapshotItem) {
  detailSnapshot.value = row;
  detailVisible.value = true;
}

const columns = computed<ColumnOption[]>(() => [
  {
    prop: "batch_no",
    label: t("module_perf.dataCenter.snapshot.colBatch"),
    minWidth: 220,
    showOverflowTooltip: true,
  },
  {
    prop: "domain",
    label: t("module_perf.dataCenter.snapshot.colDomain"),
    width: 130,
    formatter: (row: DataSnapshotItem) => domainLabel(row.domain),
  },
  {
    prop: "captured_at",
    label: t("module_perf.dataCenter.snapshot.colTime"),
    width: 170,
    formatter: (row: DataSnapshotItem) => formatToDateTime(row.captured_at),
  },
  {
    prop: "trigger",
    label: t("module_perf.dataCenter.snapshot.colTrigger"),
    width: 110,
    formatter: (row: DataSnapshotItem) => triggerLabel(row.trigger),
  },
  {
    prop: "record_count",
    label: t("module_perf.dataCenter.snapshot.colCount"),
    width: 90,
    align: "right",
  },
  {
    prop: "status",
    label: t("module_perf.dataCenter.snapshot.colStatus"),
    width: 110,
    formatter: (row: DataSnapshotItem) =>
      h(ElTag, { size: "small", type: snapshotTagType(row.status) }, () =>
        snapshotStatusLabel(row.status)
      ),
  },
  {
    prop: "checksum",
    label: t("module_perf.dataCenter.snapshot.colChecksum"),
    width: 150,
    formatter: (row: DataSnapshotItem) => shortChecksum(row.checksum),
  },
  {
    prop: "operator_name",
    label: t("module_perf.dataCenter.snapshot.colOperator"),
    width: 110,
    formatter: (row: DataSnapshotItem) => row.operator_name || "—",
  },
  {
    prop: "operation",
    label: t("module_perf.dataCenter.snapshot.colActions"),
    width: 90,
    fixed: "right",
    align: "center",
    formatter: (row: DataSnapshotItem) =>
      h(ElButton, { link: true, type: "primary", onClick: () => openDetail(row) }, () =>
        t("module_perf.dataCenter.common.detail")
      ),
  },
]);
</script>
