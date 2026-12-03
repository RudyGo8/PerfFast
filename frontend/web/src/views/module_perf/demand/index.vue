<!-- 数据合集：数据需求列表（运营维护基础信息段 + 承接部门填报段，状态按白名单流转） -->
<template>
  <div class="fa-full-height">
    <FaSearchBar
      v-show="showSearchBar"
      ref="searchBarRef"
      v-model="searchForm"
      :items="searchItems"
      :is-expand="true"
      :show-expand="false"
      :show-reset="true"
      :show-search="true"
      :span="6"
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
          <FaTableHeaderLeft
            :perm-create="['module_perf:demand:add']"
            :create-loading="createLoading"
            @add="handleAdd"
          />
          <span class="ml-2 text-sm text-(--el-text-color-secondary)">
            {{ t("module_perf.demand.desc") }}
          </span>
        </template>
      </FaTableHeader>

      <!-- 请求失败：保留重试入口，不把失败伪装成空列表 -->
      <div v-if="error" class="min-h-0 flex-1 overflow-auto p-2">
        <ElAlert type="error" :closable="false" show-icon>
          <template #title>{{ t("module_perf.pageState.errorTitle") }}</template>
          <div class="flex flex-wrap items-center gap-2">
            <span>{{ t("module_perf.pageState.errorDesc") }}</span>
            <ElButton size="small" type="primary" plain @click="refreshData">
              {{ t("module_perf.pageState.retry") }}
            </ElButton>
          </div>
        </ElAlert>
      </div>

      <FaTable
        v-else
        :loading="loading"
        row-key="id"
        :data="data"
        :columns="visibleColumns"
        :pagination="pagination"
        :empty-text="t('module_perf.demand.empty')"
        @pagination:size-change="handleSizeChange"
        @pagination:current-change="handleCurrentChange"
      />
    </ElCard>

    <FaDialog
      v-model="dialogVisible.visible"
      :title="dialogVisible.title"
      width="720px"
      dialog-class="crud-embed-dialog"
      modal-class="crud-embed-dialog"
      :form-mode="dialogVisible.type"
      :confirm-loading="submitLoading"
      @cancel="handleCloseDialog"
      @close="handleCloseDialog"
      @confirm="handleSubmit()"
    >
      <FaForm
        :key="formRenderKey"
        ref="dataFormRef"
        v-model="formData"
        :items="formItems"
        :rules="rules"
        label-suffix=":"
        :label-width="110"
        label-position="right"
        :span="24"
        :gutter="16"
        :show-reset="false"
        :show-submit="false"
        class="crud-dialog-art-form"
      />
    </FaDialog>
  </div>
</template>

<script setup lang="ts">
import { usePerfFieldPermissions } from "@/api/module_perf/field_perm";
const { loadFieldPermissions, fieldVisible, fieldEditable } =
  usePerfFieldPermissions("data_collection");

defineOptions({
  name: "ModulePerfDataCollection",
  inheritAttrs: false,
});

import PerfDemandAPI, {
  type DataDemandStatus,
  type PerfDemandForm,
  type PerfDemandItem,
  type PerfDemandQuery,
} from "@/api/module_perf/demand";
import PerfPeriodAPI, { type PerfPeriodItem } from "@/api/module_perf/period";
import PerfDeptAPI from "@/api/module_perf/dept";
import PerfUserAPI from "@/api/module_perf/user";
import type { SearchFormItem } from "@/components/forms/fa-search-bar/index.vue";
import FaSearchBar from "@/components/forms/fa-search-bar/index.vue";
import type { FormItem } from "@/components/forms/fa-form/index.vue";
import FaForm from "@/components/forms/fa-form/index.vue";
import FaTable from "@/components/tables/fa-table/index.vue";
import FaTableHeader from "@/components/tables/fa-table-header/index.vue";
import FaTableHeaderLeft from "@/components/tables/fa-table-header-left/index.vue";
import FaDialog from "@/components/modal/fa-dialog/index.vue";
import { renderTableOperationCell, type TableOperationAction } from "@utils";
import { ElMessage, ElTag } from "element-plus";

const { t } = useI18n();

/** 四态样式与文案（取值与旧库 data_demands.status 一致） */
const DEMAND_STATUS_META: Record<
  DataDemandStatus,
  { type: "info" | "warning" | "success" | "danger"; labelKey: string }
> = {
  pending_takeover: { type: "info", labelKey: "module_perf.demand.status.pending_takeover" },
  updating: { type: "warning", labelKey: "module_perf.demand.status.updating" },
  completed: { type: "success", labelKey: "module_perf.demand.status.completed" },
  overdue: { type: "danger", labelKey: "module_perf.demand.status.overdue" },
};

/** 状态流转白名单（与后端 DEMAND_STATUS_TRANSITIONS 一致，最终由后端校验） */
const STATUS_TRANSITIONS: Record<DataDemandStatus, DataDemandStatus[]> = {
  pending_takeover: ["updating", "overdue"],
  updating: ["completed", "overdue"],
  overdue: ["updating", "completed"],
  completed: ["updating"],
};

type DemandSearchForm = {
  period_code?: string;
  status?: DataDemandStatus;
  keyword?: string;
};

const showSearchBar = ref(true);
const searchBarRef = ref<InstanceType<typeof FaSearchBar> | null>(null);
const searchForm = ref<DemandSearchForm>({});
const createLoading = ref(false);

const periods = ref<PerfPeriodItem[]>([]);
const deptOptions = ref<OptionType[]>([]);
const userOptions = ref<Array<{ label: string; value: number }>>([]);

const searchItems = computed<SearchFormItem[]>(() => [
  {
    label: t("module_perf.demand.period"),
    key: "period_code",
    type: "select",
    span: 6,
    props: {
      placeholder: t("module_perf.demand.periodAll"),
      clearable: true,
      options: periods.value.map((item) => ({
        label: `${item.period_code ?? ""} ${item.name ?? ""}`.trim(),
        value: item.period_code,
      })),
    },
  },
  {
    label: t("module_perf.demand.statusLabel"),
    key: "status",
    type: "select",
    span: 6,
    props: {
      placeholder: t("module_perf.demand.statusAll"),
      clearable: true,
      options: (Object.keys(DEMAND_STATUS_META) as DataDemandStatus[]).map((value) => ({
        label: t(DEMAND_STATUS_META[value].labelKey),
        value,
      })),
    },
  },
  {
    label: t("module_perf.demand.keyword"),
    key: "keyword",
    type: "input",
    span: 8,
    placeholder: t("module_perf.demand.searchPlaceholder"),
    props: { clearable: true },
  },
]);

function statusTag(row: PerfDemandItem) {
  const meta = row.status ? DEMAND_STATUS_META[row.status] : undefined;
  return meta ? h(ElTag, { size: "small", type: meta.type }, () => t(meta.labelKey)) : "—";
}

function statusLabel(status: DataDemandStatus): string {
  return t(DEMAND_STATUS_META[status].labelKey);
}

/** 状态流转：确认后调用后端白名单校验（非法流转后端返回 409） */
async function changeStatus(row: PerfDemandItem, target: DataDemandStatus) {
  if (!row.id) return;
  try {
    await confirmAction(
      t("module_perf.demand.statusConfirm", {
        name: row.demand_content ?? "",
        from: row.status ? statusLabel(row.status) : "—",
        to: statusLabel(target),
      })
    );
    await PerfDemandAPI.changeDemandStatus(Number(row.id), target);
    ElMessage.success(t("module_perf.demand.statusSuccess"));
    await refreshUpdate();
  } catch {
    // 用户取消或后端拒绝（错误提示已由请求层给出）
  }
}

function buildRowActions(row: PerfDemandItem): TableOperationAction[] {
  const actions: TableOperationAction[] = [
    {
      key: "edit",
      label: t("module_perf.demand.editAction"),
      artType: "edit",
      perm: "module_perf:demand:edit",
      run: () => void handleEdit(row),
    },
  ];
  const targets = row.status ? STATUS_TRANSITIONS[row.status] : [];
  for (const target of targets) {
    actions.push({
      key: `status-${target}`,
      label: t("module_perf.demand.transitionTo", { status: statusLabel(target) }),
      artType: "more",
      perm: "module_perf:demand:status",
      run: () => void changeStatus(row, target),
    });
  }
  return actions;
}

const {
  columns,
  columnChecks,
  data,
  loading,
  error,
  pagination,
  getData,
  replaceSearchParams,
  resetSearchParams,
  handleSizeChange,
  handleCurrentChange,
  refreshData,
  refreshCreate,
  refreshUpdate,
} = useTable({
  core: {
    apiFn: (params: PerfDemandQuery) => PerfDemandAPI.listDemand(params),
    // 平台默认 order_by=[{"id":"asc"}]，数据合集需要「最近更新在前」
    apiParams: { page_no: 1, page_size: 10, order_by: '[{"updated_time":"desc"}]' },
    columnsFactory: () => [
      { type: "globalIndex", width: 56, label: t("module_perf.demand.seq") },
      {
        prop: "demand_content",
        label: t("module_perf.demand.demand"),
        minWidth: 220,
        showOverflowTooltip: true,
        formatter: (row: PerfDemandItem) => row.demand_content || "—",
      },
      {
        prop: "category",
        label: t("module_perf.demand.category"),
        width: 110,
        formatter: (row: PerfDemandItem) => row.category || "—",
      },
      {
        prop: "provider_dept_name",
        label: t("module_perf.demand.providerDept"),
        minWidth: 150,
        showOverflowTooltip: true,
        formatter: (row: PerfDemandItem) => row.provider_dept_name || "—",
      },
      {
        prop: "applied_depts",
        label: t("module_perf.demand.appliedDepts"),
        minWidth: 160,
        showOverflowTooltip: true,
        formatter: (row: PerfDemandItem) =>
          (row.applied_depts ?? [])
            .map((item) => item.dept_name)
            .filter(Boolean)
            .join("、") || "—",
      },
      {
        prop: "owner_name",
        label: t("module_perf.demand.owner"),
        width: 110,
        formatter: (row: PerfDemandItem) => row.owner_name || "—",
      },
      {
        prop: "update_note",
        label: t("module_perf.demand.updateNote"),
        minWidth: 180,
        showOverflowTooltip: true,
        formatter: (row: PerfDemandItem) => row.update_note || "—",
      },
      {
        prop: "deadline",
        label: t("module_perf.demand.deadline"),
        width: 180,
        showOverflowTooltip: true,
        formatter: (row: PerfDemandItem) => row.deadline || "—",
      },
      {
        prop: "status",
        label: t("module_perf.demand.statusLabel"),
        width: 110,
        formatter: (row: PerfDemandItem) => statusTag(row),
      },
      {
        prop: "updated_time",
        label: t("module_perf.demand.updatedAt"),
        width: 180,
        showOverflowTooltip: true,
        formatter: (row: PerfDemandItem) => row.updated_time ?? "—",
      },
      {
        prop: "operation",
        label: t("module_perf.demand.operation"),
        width: 190,
        fixed: "right",
        align: "center",
        formatter: (row: PerfDemandItem) =>
          renderTableOperationCell(buildRowActions(row), { maxInline: 2 }),
      },
    ],
  },
});

const demandFieldCodes: Record<string, string> = {
  demand_content: "demandName",
  demand_description: "demandDesc",
  supporting_indexes: "supportIndices",
  provider_dept_id: "provideDept",
  provider_dept_name: "provideDept",
  owner_id: "owner",
  owner_name: "owner",
  status: "status",
  update_note: "updateNotes",
  attachments: "dataAttachments",
  data_links: "dataLinks",
  remark: "remark",
  dept_internal_note: "remark",
};
const visibleColumns = computed(() =>
  columns?.value.filter(
    ({ prop }) => !prop || !demandFieldCodes[prop] || fieldVisible(demandFieldCodes[prop])
  )
);
function writableDemand(form: PerfDemandForm): PerfDemandForm {
  return Object.fromEntries(
    Object.entries(form).filter(
      ([key]) => !demandFieldCodes[key] || fieldEditable(demandFieldCodes[key])
    )
  ) as PerfDemandForm;
}

const initialFormData: PerfDemandForm = {
  id: undefined,
  period_id: undefined,
  demand_content: "",
  demand_description: "",
  category: "",
  applied_dept_ids: [],
  provider_dept_id: undefined,
  owner_id: undefined,
  deadline: null,
  remark: "",
  update_note: "",
  dept_internal_note: "",
};

const formData = ref<PerfDemandForm>({ ...initialFormData });
const dataFormRef = ref<InstanceType<typeof FaForm> | null>(null);
const formRenderKey = ref(0);
const { dialogVisible } = useCrudDialog();

const rules = reactive({
  period_id: [
    { required: true, message: t("module_perf.demand.periodRequired"), trigger: "change" },
  ],
  demand_content: [
    { required: true, message: t("module_perf.demand.contentRequired"), trigger: "blur" },
  ],
});

const { submitLoading, handleCloseDialog, handleOpenDialog, handleSubmit } =
  useCrudForm<PerfDemandForm>({
    formData,
    initialFormData,
    dialogVisible,
    dataFormRef,
    formRenderKey,
    createApi: (form) => PerfDemandAPI.createDemand(writableDemand(form)),
    updateApi: (id, form) => PerfDemandAPI.updateDemand(id, writableDemand(form)),
    titles: {
      create: t("module_perf.demand.create"),
      update: t("module_perf.demand.editTitle"),
    },
    onCreateSuccess: async () => {
      ElMessage.success(t("module_perf.demand.createSuccess"));
      await refreshCreate();
    },
    onUpdateSuccess: async () => {
      ElMessage.success(t("module_perf.demand.updateSuccess"));
      await refreshUpdate();
    },
  });

const formItems = computed<FormItem[]>(() =>
  (
    [
      {
        key: "period_id",
        label: t("module_perf.demand.period"),
        type: "select",
        span: 12,
        props: {
          placeholder: t("module_perf.demand.periodPlaceholder"),
          options: periods.value.map((item) => ({
            label: `${item.period_code ?? ""} ${item.name ?? ""}`.trim(),
            value: Number(item.id),
          })),
        },
      },
      {
        key: "category",
        label: t("module_perf.demand.category"),
        type: "input",
        span: 12,
        placeholder: t("module_perf.demand.categoryPlaceholder"),
        props: { maxlength: 100, clearable: true },
      },
      {
        key: "demand_content",
        label: t("module_perf.demand.demand"),
        type: "input",
        span: 24,
        placeholder: t("module_perf.demand.contentPlaceholder"),
        props: { type: "textarea", rows: 2, maxlength: 2000, showWordLimit: true },
      },
      {
        key: "demand_description",
        label: t("module_perf.demand.description"),
        type: "input",
        span: 24,
        placeholder: t("module_perf.demand.descriptionPlaceholder"),
        props: { type: "textarea", rows: 2, maxlength: 5000, showWordLimit: true },
      },
      {
        key: "provider_dept_id",
        label: t("module_perf.demand.providerDept"),
        type: "select",
        span: 12,
        props: {
          placeholder: t("module_perf.demand.providerDeptPlaceholder"),
          filterable: true,
          clearable: true,
          options: deptOptions.value,
        },
      },
      {
        key: "applied_dept_ids",
        label: t("module_perf.demand.appliedDepts"),
        type: "select",
        span: 12,
        props: {
          multiple: true,
          collapseTags: true,
          filterable: true,
          clearable: true,
          options: deptOptions.value,
        },
      },
      {
        key: "owner_id",
        label: t("module_perf.demand.owner"),
        type: "select",
        span: 12,
        props: {
          placeholder: t("module_perf.demand.ownerPlaceholder"),
          filterable: true,
          clearable: true,
          options: userOptions.value,
        },
      },
      {
        key: "deadline",
        label: t("module_perf.demand.deadline"),
        type: "datetime",
        span: 12,
        props: {
          type: "datetime",
          format: "YYYY-MM-DD HH:mm:ss",
          // 带时区的 ISO 值：后端按 timestamptz 比较，避免「同一时刻不同表示」被判成已修改
          "value-format": "YYYY-MM-DDTHH:mm:ssZ",
          placeholder: t("module_perf.demand.deadlinePlaceholder"),
        },
      },
      {
        key: "update_note",
        label: t("module_perf.demand.updateNote"),
        type: "input",
        span: 24,
        placeholder: t("module_perf.demand.updateNotePlaceholder"),
        props: { type: "textarea", rows: 2, maxlength: 5000, showWordLimit: true },
      },
      {
        key: "dept_internal_note",
        label: t("module_perf.demand.deptInternalNote"),
        type: "input",
        span: 24,
        placeholder: t("module_perf.demand.deptInternalNotePlaceholder"),
        props: { type: "textarea", rows: 2, maxlength: 5000, showWordLimit: true },
      },
      {
        key: "remark",
        label: t("module_perf.demand.remark"),
        type: "input",
        span: 24,
        placeholder: t("module_perf.demand.remarkPlaceholder"),
        props: { type: "textarea", rows: 2, maxlength: 2000, showWordLimit: true },
      },
    ] as FormItem[]
  )
    .filter(({ key }) => !key || !demandFieldCodes[key] || fieldVisible(demandFieldCodes[key]))
    .map((item) => {
      const field = item.key ? demandFieldCodes[item.key] : undefined;
      return field && !fieldEditable(field)
        ? { ...item, props: { ...item.props, disabled: true } }
        : item;
    })
);

async function handleSearch(params: DemandSearchForm) {
  await searchBarRef.value?.validate?.();
  searchForm.value = { ...params };
  replaceSearchParams({ ...params });
  await getData();
}

async function handleReset() {
  searchForm.value = {};
  await resetSearchParams();
}

async function handleAdd() {
  createLoading.value = true;
  try {
    const defaultPeriod = periods.value.find((item) => item.is_current) ?? periods.value[0];
    await handleOpenDialog("create", undefined, {
      period_id: defaultPeriod?.id ? Number(defaultPeriod.id) : undefined,
    });
  } finally {
    createLoading.value = false;
  }
}

async function handleEdit(row: PerfDemandItem) {
  await handleOpenDialog("update", Number(row.id), {
    ...row,
    // 接口存的是 [{dept_id, dept_name}] 快照，表单编辑需要回填部门 ID 列表
    applied_dept_ids: (row.applied_depts ?? [])
      .map((item) => Number(item.dept_id))
      .filter((id) => Number.isFinite(id) && id > 0),
  });
}

async function loadOptions() {
  const [periodRes, deptRes, userRes] = await Promise.all([
    PerfPeriodAPI.listPeriod({ page_no: 1, page_size: 100 }),
    PerfDeptAPI.listDept({ page_no: 1, page_size: 100 }),
    PerfUserAPI.listUser({ page_no: 1, page_size: 100 }),
  ]);
  periods.value = periodRes.data.data?.items ?? [];
  deptOptions.value = (deptRes.data.data?.items ?? [])
    .filter((dept) => dept.id != null)
    .map((dept) => ({ label: dept.name ?? "", value: Number(dept.id) }));
  userOptions.value = (userRes.data.data?.items ?? [])
    .filter((user) => user.id != null)
    .map((user) => ({
      label: user.name
        ? `${user.name}${user.username ? `（${user.username}）` : ""}`
        : (user.username ?? ""),
      value: Number(user.id),
    }));
}

onMounted(() => {
  void loadFieldPermissions();
  void loadOptions();
});
</script>
