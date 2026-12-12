<!-- 用户角色：人员列表 + 角色授予（8 角色 × 部门作用域） -->
<template>
  <div class="fa-full-height">
    <FaSearchBar
      v-show="showSearchBar"
      ref="searchBarRef"
      v-model="searchForm"
      :items="userSearchItems"
      :rules="searchBarRules"
      :is-expand="false"
      :show-expand="false"
      :show-reset="true"
      :show-search="true"
      :disabled-search="false"
      @search="handleSearchBarSearch"
      @reset="onResetSearch"
    />

    <FaCard class="fa-table-card" :style="{ 'margin-top': showSearchBar ? '12px' : '0' }">
      <FaTableHeader
        v-model:columns="columnChecks"
        v-model:showSearchBar="showSearchBar"
        :loading="loading"
        @refresh="refreshData"
      >
        <template #left>
          <span class="text-sm text-(--el-text-color-secondary)">
            {{ t("module_perf.user.tip") }}
          </span>
        </template>
      </FaTableHeader>

      <FaTable
        :loading="loading"
        row-key="id"
        :data="data"
        :columns="columns"
        :pagination="pagination"
        @pagination:size-change="handleSizeChange"
        @pagination:current-change="handleCurrentChange"
      />
    </FaCard>

    <FaDialog
      v-model="grantDialog.visible"
      :title="grantDialog.title"
      width="680px"
      dialog-class="crud-embed-dialog"
      modal-class="crud-embed-dialog"
      :form-mode="grantDialog.type"
      :confirm-loading="grantSubmitLoading"
      @cancel="grantHandleClose"
      @close="grantHandleClose"
      @confirm="grantHandleSubmit()"
    >
      <div class="px-4 pt-2">
        <div class="mb-3 text-sm text-(--el-text-color-secondary)">
          {{
            t("module_perf.user.grantTarget", {
              name: grantUser.name ?? "",
              dept: grantUser.dept_name ?? "—",
            })
          }}
        </div>
        <div class="mb-3 text-sm text-(--el-text-color-secondary)">
          {{ t("module_perf.user.grantRoleTip") }}
        </div>
        <FaForm
          :key="grantFormRenderKey"
          ref="grantFormRef"
          v-model="grantFormData"
          scrollbar
          max-height="60vh"
          :items="grantFormItems"
          :label-width="150"
          label-position="right"
          :span="24"
          :gutter="8"
          :show-reset="false"
          :show-submit="false"
          class="crud-dialog-art-form"
        >
          <template v-for="row in grantRows" :key="row.key" #[row.key]>
            <div class="flex w-full items-center gap-3">
              <ElCheckbox v-model="grantFormData[row.key].checked" />
              <ElTreeSelect
                v-model="grantFormData[row.key].dept_ids"
                class="flex-1 min-w-0"
                multiple
                collapse-tags
                collapse-tags-tooltip
                clearable
                filterable
                :data="deptOptions"
                :props="{ children: 'children', label: 'label' }"
                :render-after-expand="false"
                :disabled="!grantFormData[row.key].checked"
                :placeholder="t('module_perf.user.deptScopePlaceholder')"
              />
            </div>
          </template>
        </FaForm>
      </div>
    </FaDialog>
  </div>
</template>

<script setup lang="ts">
defineOptions({
  name: "ModulePerfUser",
  inheritAttrs: false,
});

import PerfUserAPI, { type PerfUserItem } from "@/api/module_perf/user";
import PerfRoleAPI, { type PerfRoleItem } from "@/api/module_perf/role";
import PerfDeptAPI from "@/api/module_perf/dept";
import type { SearchFormItem } from "@/components/forms/fa-search-bar/index.vue";
import FaSearchBar from "@/components/forms/fa-search-bar/index.vue";
import FaTable from "@/components/tables/fa-table/index.vue";
import FaTableHeader from "@/components/tables/fa-table-header/index.vue";
import FaDialog from "@/components/modal/fa-dialog/index.vue";
import type { FormItem } from "@/components/forms/fa-form/index.vue";
import FaForm from "@/components/forms/fa-form/index.vue";
import {
  formatTree,
  renderTableOperationCell,
  resolveStatusColumns,
  type TableOperationAction,
} from "@utils";
import { ElMessage, ElTag } from "element-plus";

const { t } = useI18n();

const STATUS_OPTIONS = [
  { label: t("module_perf.index.common.enabled"), value: 0 },
  { label: t("module_perf.index.common.disabled"), value: 1 },
] as const;

type UserSearchForm = {
  name?: string;
  employee_no?: string;
  dept_id?: number;
  status?: number;
  role_code?: string;
};

const showSearchBar = ref(true);
const searchBarRef = ref<InstanceType<typeof FaSearchBar> | null>(null);
const searchBarRules: Record<string, unknown> = {};
const searchForm = ref<UserSearchForm>({});

const roles = ref<PerfRoleItem[]>([]);
const roleNameMap = computed(
  () => new Map(roles.value.map((role) => [String(role.code ?? ""), role.name ?? ""]))
);
const deptOptions = ref<OptionType[]>([]);

const userSearchItems = computed<SearchFormItem[]>(() => [
  {
    label: t("module_perf.user.name"),
    key: "name",
    type: "input",
    placeholder: t("module_perf.user.namePlaceholder"),
    clearable: true,
    span: 6,
  },
  {
    label: t("module_perf.user.employeeNo"),
    key: "employee_no",
    type: "input",
    placeholder: t("module_perf.user.employeeNoPlaceholder"),
    clearable: true,
    span: 6,
  },
  {
    label: t("module_perf.contract.filter.dept"),
    key: "dept_id",
    type: "treeselect",
    span: 6,
    props: {
      data: deptOptions.value,
      checkStrictly: true,
      filterable: true,
      clearable: true,
      placeholder: t("module_perf.user.deptPlaceholder"),
      props: { children: "children", label: "label" },
      renderAfterExpand: false,
    },
  },
  {
    label: t("module_perf.index.common.status"),
    key: "status",
    type: "select",
    span: 6,
    props: {
      placeholder: t("module_perf.user.statusPlaceholder"),
      options: STATUS_OPTIONS,
      clearable: true,
    },
  },
  {
    label: t("module_perf.user.role"),
    key: "role_code",
    type: "select",
    span: 6,
    props: {
      placeholder: t("module_perf.user.rolePlaceholder"),
      clearable: true,
      options: roles.value
        .filter((role) => role.code)
        .map((role) => ({ label: role.name, value: role.code })),
    },
  },
]);

function roleTags(row: PerfUserItem) {
  const labels = row.role_names?.length
    ? row.role_names
    : (row.role_codes ?? []).map((code) => roleNameMap.value.get(code) ?? code);
  if (!labels.length) return "—";
  return h(
    "div",
    { class: "inline-flex flex-wrap justify-center gap-1" },
    labels.map((label) => h(ElTag, { size: "small", type: "info" }, () => label))
  );
}

async function toggleUserStatus(row: PerfUserItem) {
  const enable = row.status === 1;
  try {
    await confirmToggleStatus(enable ? "enable" : "disable");
    await PerfUserAPI.updateUserStatus({ ids: [Number(row.id)], status: enable ? 0 : 1 });
    ElMessage.success(t("module_perf.user.statusSuccess"));
    await refreshUpdate();
  } catch {
    // 用户取消
  }
}

function buildRowActions(row: PerfUserItem): TableOperationAction[] {
  return [
    {
      key: "grant",
      label: t("module_perf.user.grantAction"),
      artType: "edit",
      perm: "module_perf:user:assign",
      run: () => void openGrantDialog(row),
    },
    {
      key: "status",
      label:
        row.status === 1
          ? t("module_perf.index.common.enabled")
          : t("module_perf.index.common.disabled"),
      artType: row.status === 1 ? "edit" : "delete",
      perm: "module_perf:user:edit",
      run: () => void toggleUserStatus(row),
    },
  ];
}

const {
  columns,
  columnChecks,
  data,
  loading,
  pagination,
  getData,
  replaceSearchParams,
  resetSearchParams,
  handleSizeChange,
  handleCurrentChange,
  refreshData,
  refreshUpdate,
} = useTable({
  core: {
    apiFn: PerfUserAPI.listUser,
    apiParams: {
      page_no: 1,
      page_size: 10,
    },
    columnsFactory: resolveStatusColumns<PerfUserItem>(() => [
      { type: "globalIndex", width: 56, label: t("module_perf.demand.seq") },
      {
        prop: "name",
        label: t("module_perf.user.name"),
        minWidth: 120,
        showOverflowTooltip: true,
      },
      {
        prop: "employee_no",
        label: t("module_perf.user.employeeNo"),
        minWidth: 120,
        formatter: (row: PerfUserItem) => row.employee_no ?? row.username ?? "—",
      },
      {
        prop: "dept_name",
        label: t("module_perf.contract.filter.dept"),
        minWidth: 140,
        formatter: (row: PerfUserItem) => row.dept_name ?? "—",
      },
      {
        prop: "status",
        label: t("module_perf.index.common.status"),
        width: 88,
        status: {
          0: { type: "success", text: t("module_perf.index.common.enabled") },
          1: { type: "danger", text: t("module_perf.index.common.disabled") },
        },
      },
      {
        prop: "role_codes",
        label: t("module_perf.user.role"),
        minWidth: 220,
        formatter: (row: PerfUserItem) => roleTags(row),
      },
      {
        prop: "operation",
        label: t("module_perf.index.common.operation"),
        width: 180,
        fixed: "right",
        align: "center",
        formatter: (row: PerfUserItem) =>
          renderTableOperationCell(buildRowActions(row), {
            wrapperClass: "inline-flex flex-wrap items-center justify-end gap-1",
          }),
      },
    ]),
  },
});

const grantUser = ref<PerfUserItem>({});
const grantFormData = ref<Record<string, any>>({});
const grantFormRef = ref<InstanceType<typeof FaForm> | null>(null);
const grantFormRenderKey = ref(0);
const { dialogVisible: grantDialog } = useCrudDialog();

function grantKey(roleCode: string) {
  return `role_${roleCode}`;
}

/** 周期责任角色由考核组织人员映射维护，此处只授予其余业务角色 */
const editableRoles = computed(() =>
  roles.value.filter((role) => role.code && !role.period_managed)
);

const grantRows = computed(() =>
  editableRoles.value.map((role) => ({ key: grantKey(role.code!) }))
);

const grantFormItems = computed<FormItem[]>(() =>
  editableRoles.value.map((role) => ({
    key: grantKey(role.code!),
    label: role.name ?? String(role.code ?? ""),
    span: 24,
  }))
);

const grantInitialForm: Record<string, any> = {};

/** 勾选状态与部门作用域都放在同一份表单数据里，重置时必须给出全新的默认对象 */
function resetGrantDefaults() {
  Object.keys(grantInitialForm).forEach((key) => delete grantInitialForm[key]);
  grantInitialForm.id = undefined;
  editableRoles.value.forEach((role) => {
    grantInitialForm[grantKey(role.code!)] = { checked: false, dept_ids: [] };
  });
}

const {
  submitLoading: grantSubmitLoading,
  handleOpenDialog: grantHandleOpen,
  handleCloseDialog: grantHandleClose,
  handleSubmit: grantHandleSubmit,
} = useCrudForm<Record<string, any>>({
  formData: grantFormData,
  initialFormData: grantInitialForm,
  dialogVisible: grantDialog,
  dataFormRef: grantFormRef,
  formRenderKey: grantFormRenderKey,
  // 角色授予没有独立详情接口，用授予查询结果拼装表单
  detailApi: async (id) => {
    const res = await PerfUserAPI.getUserRoles(id);
    const grants = res.data.data ?? [];
    const form: Record<string, any> = { id };
    editableRoles.value.forEach((role) => {
      const grant = grants.find((item) => item.role_code === role.code);
      form[grantKey(role.code!)] = {
        checked: Boolean(grant),
        dept_ids: grant?.dept_ids ?? [],
      };
    });
    return { data: { data: form } };
  },
  updateApi: (id, form) =>
    PerfUserAPI.updateUserRoles(
      Number(id),
      editableRoles.value
        .filter((role) => form[grantKey(role.code!)]?.checked)
        .map((role) => ({
          role_code: role.code!,
          dept_ids: (form[grantKey(role.code!)]?.dept_ids ?? []) as number[],
        }))
    ),
  titles: { update: t("module_perf.user.grantTitle") },
  onUpdateSuccess: async () => {
    ElMessage.success(t("module_perf.user.grantSuccess"));
    await refreshUpdate();
  },
});

async function openGrantDialog(row: PerfUserItem) {
  if (!roles.value.length) await loadOptions();
  grantUser.value = row;
  resetGrantDefaults();
  await grantHandleOpen("update", Number(row.id));
}

async function handleSearchBarSearch(params: UserSearchForm) {
  await searchBarRef.value?.validate?.();
  replaceSearchParams({ ...params });
  await getData();
}

async function onResetSearch() {
  searchForm.value = {};
  await resetSearchParams();
}

async function loadOptions() {
  const [roleRes, deptRes] = await Promise.all([PerfRoleAPI.listRole(), PerfDeptAPI.treeDept()]);
  roles.value = roleRes.data.data ?? [];
  deptOptions.value = formatTree(deptRes.data.data ?? []);
}

onMounted(loadOptions);
</script>
