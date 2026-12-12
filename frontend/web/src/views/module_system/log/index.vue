<!-- 日志管理：登录日志 + 操作日志 -->
<template>
  <div class="fa-full-height">
    <ElTabs v-model="activeTab" class="fa-tabs-fill">
      <ElTabPane :label="t('module_system.log.tab.operation')" name="operation">
        <FaSearchBar
          v-show="opShowSearchBar"
          ref="opSearchBarRef"
          v-model="opSearchForm"
          :items="opSearchItems"
          :rules="opSearchBarRules"
          :is-expand="false"
          :show-expand="true"
          :show-reset="true"
          :show-search="true"
          :disabled-search="false"
          :default-expanded="false"
          include-audit
          :audit-item-options="{ showCreatedBy: false, showUpdatedBy: false }"
          @search="handleOpSearch"
          @reset="onOpResetSearch"
        />

        <FaCard class="fa-table-card" :style="{ 'margin-top': opShowSearchBar ? '12px' : '0' }">
          <FaTableHeader
            v-model:columns="opColumnChecks"
            v-model:showSearchBar="opShowSearchBar"
            :loading="opLoading"
            @refresh="opRefreshData"
          >
            <template #left>
              <FaTableHeaderLeft
                :remove-ids="opSelectedIds"
                :perm-export="['module_system:log:export']"
                :perm-delete="['module_system:log:delete']"
                :delete-loading="opBatchDeleting"
                @export="openOpExport"
                @delete="handleOpBatchDelete"
              />
            </template>
          </FaTableHeader>

          <FaTable
            ref="opTableRef"
            :loading="opLoading"
            :data="opData"
            :columns="opColumns"
            :pagination="opPagination"
            @selection-change="onOpTableSelectionChange"
            @pagination:size-change="opHandleSizeChange"
            @pagination:current-change="opHandleCurrentChange"
          />
        </FaCard>

        <FaDialog
          v-model="opDialogVisible.visible"
          :title="opDialogVisible.title"
          width="960px"
          dialog-class="crud-embed-dialog"
          modal-class="crud-embed-dialog"
          form-mode="detail"
          @close="handleOpCloseDialog"
        >
          <FaDescriptions
            :column="8"
            :data="opFormData"
            :items="opDetailItems"
            label-width="200px"
            max-height="70vh"
          >
            <template #request_method="{ row }">
              <ElTag :type="getMethodType(row?.request_method as string)">{{
                row?.request_method
              }}</ElTag>
            </template>
            <template #response_code="{ row }">
              <ElTag :type="getStatusCodeType(row?.response_code as number)">{{
                row?.response_code
              }}</ElTag>
            </template>
            <template #request_payload="{ row }">
              <FaJsonPretty
                :value="(row as unknown as OperationLogTable)?.request_payload"
                height="80px"
              />
            </template>
            <template #response_json="{ row }">
              <FaJsonPretty
                :value="(row as unknown as OperationLogTable)?.response_json"
                height="140px"
              />
            </template>
          </FaDescriptions>
        </FaDialog>

        <FaExportDialog
          v-model="opExportVisible"
          :content-config="opExportContentConfig"
          :query-params="opExportQueryParams"
          :page-data="opData"
          :selection-data="opSelectedRows"
        />
      </ElTabPane>

      <ElTabPane :label="t('module_system.log.tab.login')" name="login">
        <FaSearchBar
          v-show="loginShowSearchBar"
          ref="loginSearchBarRef"
          v-model="loginSearchForm"
          :items="loginSearchItems"
          :rules="loginSearchBarRules"
          :is-expand="false"
          :show-expand="true"
          :show-reset="true"
          :show-search="true"
          :disabled-search="false"
          :default-expanded="false"
          include-audit
          :audit-item-options="{ showCreatedBy: false, showUpdatedBy: false }"
          @search="handleLoginSearch"
          @reset="onLoginResetSearch"
        />

        <FaCard class="fa-table-card" :style="{ 'margin-top': loginShowSearchBar ? '12px' : '0' }">
          <FaTableHeader
            v-model:columns="loginColumnChecks"
            v-model:showSearchBar="loginShowSearchBar"
            :loading="loginLoading"
            @refresh="loginRefreshData"
          >
            <template #left>
              <FaTableHeaderLeft
                :remove-ids="loginSelectedIds"
                :perm-delete="['module_system:login_log:delete']"
                :delete-loading="loginBatchDeleting"
                @delete="handleLoginBatchDelete"
              />
            </template>
          </FaTableHeader>

          <FaTable
            ref="loginTableRef"
            :loading="loginLoading"
            :data="loginData"
            :columns="loginColumns"
            :pagination="loginPagination"
            @selection-change="onLoginTableSelectionChange"
            @pagination:size-change="loginHandleSizeChange"
            @pagination:current-change="loginHandleCurrentChange"
          />
        </FaCard>

        <FaDialog
          v-model="loginDialogVisible.visible"
          :title="loginDialogVisible.title"
          width="640px"
          dialog-class="crud-embed-dialog"
          modal-class="crud-embed-dialog"
          form-mode="detail"
          @close="handleLoginCloseDialog"
        >
          <FaDescriptions
            :column="4"
            :data="loginFormData"
            :items="loginDetailItems"
            label-width="120px"
            max-height="70vh"
          >
            <template #status="{ row }">
              <ElTag :type="row?.status === 1 ? 'success' : 'danger'">{{
                row?.status === 1
                  ? t("module_system.log.status.success")
                  : t("module_system.log.status.failed")
              }}</ElTag>
            </template>
          </FaDescriptions>
        </FaDialog>
      </ElTabPane>
    </ElTabs>
  </div>
</template>

<script setup lang="ts">
import OperationLogAPI, {
  type OperationLogPageQuery,
  type OperationLogTable,
  type LoginLogTable,
  LoginLogAPI,
} from "@/api/module_system/log";
import {
  renderTableOperationCell,
  resolveStatusColumns,
  stripPaginationParams,
  cleanEmptyArrayParams,
  toCrudCols,
  type TableOperationAction,
  type StatusType,
} from "@utils";
import type { IObject } from "@/components/modal/types";
import type { SearchFormItem } from "@/components/forms/fa-search-bar/index.vue";
import type FaSearchBar from "@/components/forms/fa-search-bar/index.vue";
import FaStatusTag from "@/components/display/fa-status-tag/index.vue";
import FaCopyButton from "@/components/actions/fa-copy-button/index.vue";
import type { ColumnOption } from "@/types/component";
import FaTableHeader from "@/components/tables/fa-table-header/index.vue";
import FaDescriptions from "@/components/display/fa-descriptions/index.vue";

const { t } = useI18n();

defineOptions({
  name: "Log",
  inheritAttrs: false,
});

const activeTab = ref<"operation" | "login">("operation");

function handleIpSearch(ip: string) {
  activeTab.value = "operation";
  opSearchForm.value.request_ip = ip;
  opReplaceSearchParams(buildOpReplaceParams(opSearchForm.value));
  void opGetData();
}

// ==================== 操作日志 ====================

type OpSearchForm = {
  request_path?: string;
  request_ip?: string;
  created_time?: string[];
  updated_time?: string[];
};

const opSearchForm = ref<OpSearchForm>({
  request_path: undefined,
  request_ip: undefined,
  created_time: undefined,
  updated_time: undefined,
});
const opShowSearchBar = ref(true);
const opSearchBarRef = ref<InstanceType<typeof FaSearchBar> | null>(null);
const opSearchBarRules: Record<string, unknown> = {};

const opSearchItems = computed<SearchFormItem[]>(() => [
  {
    label: t("module_system.log.col.requestPath"),
    key: "request_path",
    type: "input",
    placeholder: t("module_system.log.msg.requestPath"),
    clearable: true,
    span: 6,
  },
  {
    label: t("module_system.log.col.requestIp"),
    key: "request_ip",
    type: "input",
    placeholder: t("module_system.log.msg.requestIp"),
    clearable: true,
    span: 6,
  },
]);

function buildOpReplaceParams(p: OpSearchForm): Record<string, unknown> {
  return {
    request_path: p.request_path,
    request_ip: p.request_ip,
    created_time:
      Array.isArray(p.created_time) && p.created_time.length === 2 ? p.created_time : undefined,
    updated_time:
      Array.isArray(p.updated_time) && p.updated_time.length === 2 ? p.updated_time : undefined,
  };
}

const opTableRef = ref<{ elTableRef?: { clearSelection: () => void } } | null>(null);
const {
  selectedRows: opSelectedRows,
  selectedIds: opSelectedIds,
  batchDeleting: opBatchDeleting,
  onTableSelectionChange: onOpTableSelectionChange,
} = useTableSelection<OperationLogTable>();

const {
  columns: opColumns,
  columnChecks: opColumnChecks,
  data: opData,
  loading: opLoading,
  pagination: opPagination,
  searchParams: opSearchParams,
  getData: opGetData,
  replaceSearchParams: opReplaceSearchParams,
  resetSearchParams: opResetSearchParams,
  handleSizeChange: opHandleSizeChange,
  handleCurrentChange: opHandleCurrentChange,
  refreshData: opRefreshData,
  refreshRemove: opRefreshRemove,
} = useTable({
  core: {
    apiFn: OperationLogAPI.list,
    apiParams: { page_no: 1, page_size: 10 },
    columnsFactory: (): ColumnOption<OperationLogTable>[] => [
      { type: "selection", width: 48, fixed: "left" },
      { type: "globalIndex", width: 56, label: t("table.column.index"), align: "right" },
      {
        prop: "request_path",
        label: t("module_system.log.col.requestPath"),
        minWidth: 200,
        showOverflowTooltip: true,
      },
      {
        prop: "request_method",
        label: t("module_system.log.col.requestMethod"),
        minWidth: 100,
        formatter: (row: OperationLogTable) =>
          h(FaStatusTag, {
            type: getMethodType(row.request_method),
            label: row.request_method ?? "",
          }),
      },
      {
        prop: "response_code",
        label: t("module_system.log.col.statusCode"),
        minWidth: 100,
        align: "right",
        formatter: (row: OperationLogTable) =>
          h(FaStatusTag, {
            type: getStatusCodeType(row.response_code),
            label: String(row.response_code ?? ""),
          }),
      },
      {
        prop: "request_ip",
        label: t("module_system.log.col.requestIp"),
        minWidth: 140,
        showOverflowTooltip: true,
        formatter: (row: OperationLogTable) => row.request_ip ?? "-",
      },
      {
        prop: "process_time",
        label: t("module_system.log.col.processTime"),
        minWidth: 120,
        align: "right",
      },
      {
        prop: "description",
        label: t("module_system.log.col.description"),
        minWidth: 120,
        showOverflowTooltip: true,
      },
      {
        prop: "created_time",
        label: t("module_system.log.col.createdAt"),
        width: 168,
        sortable: true,
        showOverflowTooltip: true,
      },
      {
        prop: "operation",
        label: t("module_system.log.col.actions"),
        width: 160,
        fixed: "right",
        align: "center",
        formatter: (row: OperationLogTable) => formatOpActionCell(row),
      },
    ],
  },
});

const opCrudCols = toCrudCols(opColumns);

const opExportQueryParams = computed(() => {
  const sp = stripPaginationParams(opSearchParams as Record<string, unknown>);
  return cleanEmptyArrayParams({ ...sp }) as unknown as OperationLogPageQuery;
});

const opExportContentConfig = computed(() => ({
  permPrefix: "module_system:log",
  cols: opCrudCols.value,
  exportsBlobAction: async (params: IObject) => {
    const res = await OperationLogAPI.export(
      cleanEmptyArrayParams({
        ...(opExportQueryParams.value as unknown as Record<string, unknown>),
        ...params,
      }) as OperationLogPageQuery
    );
    return res.data as Blob;
  },
}));

const opFormData = ref<OperationLogTable>({} as OperationLogTable);

const opDetailItems: import("@/components/display/fa-descriptions/index.vue").DescriptionsItem[] = [
  { label: t("module_system.log.col.description"), prop: "description", span: 8 },
  { label: t("module_system.log.col.requestPath"), prop: "request_path" },
  {
    label: t("module_system.log.col.requestMethod"),
    prop: "request_method",
    slot: "request_method",
  },
  {
    label: t("module_system.log.detail.responseCode"),
    prop: "response_code",
    slot: "response_code",
  },
  { label: t("module_system.log.col.requestIp"), prop: "request_ip" },
  { label: t("module_system.log.col.processTime"), prop: "process_time" },
  {
    label: t("module_system.log.detail.requestParams"),
    prop: "request_payload",
    slot: "request_payload",
    span: 8,
  },
  {
    label: t("module_system.log.detail.responseData"),
    prop: "response_json",
    slot: "response_json",
    span: 8,
  },
  { label: t("module_system.log.col.createdAt"), prop: "created_time" },
];

const { dialogVisible: opDialogVisible, closeDialog: opCloseDialog } = useCrudDialog();
const { exportVisible: opExportVisible, openExport: openOpExport } = useImportExport();

async function handleOpSearch(params: OpSearchForm) {
  await opSearchBarRef.value?.validate?.();
  opReplaceSearchParams(buildOpReplaceParams(params));
  await opGetData();
}

function onOpResetSearch() {
  opSearchForm.value = {
    request_path: undefined,
    request_ip: undefined,
    created_time: undefined,
    updated_time: undefined,
  };
  void opResetSearchParams();
}

async function handleOpCloseDialog() {
  opCloseDialog();
  Object.assign(opFormData.value, {});
}

async function handleOpOpenDetail(id: number) {
  opDialogVisible.title = t("module_system.log.title.operationDetail");
  const response = await OperationLogAPI.detail(id);
  Object.assign(opFormData.value, response.data.data ?? {});
  opDialogVisible.visible = true;
}

async function deleteOpRow(id: number, name: string) {
  try {
    await confirmDelete(t("module_system.log.msg.deleteConfirm", { name }));
    await OperationLogAPI.delete([id]);
    opTableRef.value?.elTableRef?.clearSelection();
    await opRefreshRemove();
  } catch {
    /* 用户取消 */
  }
}

function buildOpRowActions(row: OperationLogTable): TableOperationAction[] {
  const all: TableOperationAction[] = [
    {
      key: "detail",
      label: t("module_system.log.action.detail"),
      artType: "view",
      perm: "module_system:log:detail",
      run: () => {
        if (row.id != null) void handleOpOpenDetail(row.id);
      },
    },
    {
      key: "delete",
      label: t("common.delete"),
      artType: "delete",
      icon: "ri:delete-bin-4-line",
      perm: "module_system:log:delete",
      run: () => {
        if (row.id != null) deleteOpRow(row.id, row.description ?? String(row.id));
      },
    },
  ];
  return all;
}

function formatOpActionCell(row: OperationLogTable) {
  return renderTableOperationCell(buildOpRowActions(row), {
    wrapperClass: "inline-flex flex-wrap items-center justify-end gap-1 log-table-actions",
  });
}

async function handleOpBatchDelete() {
  const ids = opSelectedIds.value;
  if (ids.length === 0) return;
  try {
    await confirmBatchDelete(
      ids.length,
      opSelectedRows.value.map((r) => String(r.description ?? r.id))
    );
    opBatchDeleting.value = true;
    await OperationLogAPI.delete(ids);
    opTableRef.value?.elTableRef?.clearSelection();
    await opRefreshRemove();
  } catch {
    /* 用户取消 */
  } finally {
    opBatchDeleting.value = false;
  }
}

// ==================== 登录日志 ====================

type LoginSearchForm = {
  username?: string;
  status?: number;
  created_time?: string[];
  updated_time?: string[];
};

const loginSearchForm = ref<LoginSearchForm>({
  username: undefined,
  status: undefined,
  created_time: undefined,
  updated_time: undefined,
});
const loginShowSearchBar = ref(true);
const loginSearchBarRef = ref<InstanceType<typeof FaSearchBar> | null>(null);
const loginSearchBarRules: Record<string, unknown> = {};

const LOGIN_STATUS_OPTIONS = [
  { label: t("module_system.log.status.success"), value: 1 },
  { label: t("module_system.log.status.failed"), value: 2 },
] as const;

const loginSearchItems = computed<SearchFormItem[]>(() => [
  {
    label: t("module_system.log.col.username"),
    key: "username",
    type: "input",
    placeholder: t("module_system.log.msg.username"),
    clearable: true,
    span: 6,
  },
  {
    label: t("module_system.log.col.loginStatus"),
    key: "status",
    type: "select",
    props: {
      placeholder: t("module_system.log.msg.status"),
      options: LOGIN_STATUS_OPTIONS,
      clearable: true,
    },
    span: 6,
  },
  {
    label: t("module_system.log.col.loginTime"),
    key: "created_time",
    type: "datetimerange",
    span: 6,
    props: {
      type: "datetimerange",
      rangeSeparator: t("module_system.log.date.rangeSeparator"),
      startPlaceholder: t("module_system.log.date.startPlaceholder"),
      endPlaceholder: t("module_system.log.date.endPlaceholder"),
      format: "YYYY-MM-DD HH:mm:ss",
      valueFormat: "YYYY-MM-DD HH:mm:ss",
      style: { width: "100%" },
    },
  },
]);

function buildLoginReplaceParams(p: LoginSearchForm): Record<string, unknown> {
  return {
    username: p.username || undefined,
    status:
      p.status !== undefined && p.status !== null && p.status !== ("" as unknown as number)
        ? Number(p.status)
        : undefined,
    created_time:
      Array.isArray(p.created_time) && p.created_time.length === 2 ? p.created_time : undefined,
    updated_time:
      Array.isArray(p.updated_time) && p.updated_time.length === 2 ? p.updated_time : undefined,
  };
}

const loginTableRef = ref<{ elTableRef?: { clearSelection: () => void } } | null>(null);
const {
  selectedIds: loginSelectedIds,
  batchDeleting: loginBatchDeleting,
  onTableSelectionChange: onLoginTableSelectionChange,
} = useTableSelection<LoginLogTable>();

const {
  columns: loginColumns,
  columnChecks: loginColumnChecks,
  data: loginData,
  loading: loginLoading,
  pagination: loginPagination,
  getData: loginGetData,
  replaceSearchParams: loginReplaceSearchParams,
  resetSearchParams: loginResetSearchParams,
  handleSizeChange: loginHandleSizeChange,
  handleCurrentChange: loginHandleCurrentChange,
  refreshData: loginRefreshData,
  refreshRemove: loginRefreshRemove,
} = useTable({
  core: {
    apiFn: LoginLogAPI.list,
    apiParams: { page_no: 1, page_size: 10 },
    columnsFactory: resolveStatusColumns<LoginLogTable>(() => [
      { type: "selection", width: 48, fixed: "left" },
      { type: "globalIndex", width: 56, label: t("table.column.index"), align: "right" },
      {
        prop: "status",
        label: t("module_system.log.col.loginStatus"),
        width: 88,
        status: {
          1: { type: "success", text: t("module_system.log.status.success") },
          0: { type: "danger", text: t("module_system.log.status.failed") },
        },
      },
      {
        prop: "username",
        label: t("module_system.log.col.username"),
        minWidth: 120,
        showOverflowTooltip: true,
      },
      {
        prop: "login_ip",
        label: t("module_system.log.col.loginIp"),
        minWidth: 190,
        formatter: (row: LoginLogTable) =>
          row.login_ip
            ? h("span", { class: "inline-flex items-center gap-0.5 whitespace-nowrap" }, [
                h(
                  "span",
                  {
                    class: "ip-link-cell",
                    title: t("module_system.log.tip.searchIp"),
                    onClick: () => handleIpSearch(row.login_ip!),
                  },
                  [row.login_ip ?? ""]
                ),
                h(FaCopyButton, { text: row.login_ip, style: { marginLeft: "2px" } }),
              ])
            : "-",
      },
      {
        prop: "login_location",
        label: t("module_system.log.col.loginLocation"),
        minWidth: 160,
        showOverflowTooltip: true,
      },
      { prop: "request_os", label: t("module_system.log.col.os"), minWidth: 120 },
      {
        prop: "request_browser",
        label: t("module_system.log.col.browser"),
        minWidth: 180,
        showOverflowTooltip: true,
      },
      {
        prop: "msg",
        label: t("module_system.log.col.msg"),
        minWidth: 200,
        showOverflowTooltip: true,
      },
      {
        prop: "created_time",
        label: t("module_system.log.col.loginTime"),
        width: 168,
        sortable: true,
        showOverflowTooltip: true,
      },
      {
        prop: "operation",
        label: t("module_system.log.col.actions"),
        width: 120,
        fixed: "right",
        align: "center",
        formatter: (row: LoginLogTable) => formatLoginActionCell(row),
      },
    ]),
  },
});

const loginFormData = ref<LoginLogTable>({} as LoginLogTable);

const loginDetailItems = [
  { label: t("module_system.log.col.loginStatus"), prop: "status", slot: "status" },
  { label: t("module_system.log.col.username"), prop: "username" },
  { label: t("module_system.log.col.loginIp"), prop: "login_ip" },
  { label: t("module_system.log.col.loginLocation"), prop: "login_location" },
  { label: t("module_system.log.col.os"), prop: "request_os" },
  { label: t("module_system.log.col.browser"), prop: "request_browser" },
  { label: t("module_system.log.col.msg"), prop: "msg", span: 2 },
  { label: t("module_system.log.col.loginTime"), prop: "created_time" },
];

const { dialogVisible: loginDialogVisible, closeDialog: loginCloseDialog } = useCrudDialog();

async function handleLoginSearch(params: LoginSearchForm) {
  await loginSearchBarRef.value?.validate?.();
  loginReplaceSearchParams(buildLoginReplaceParams(params));
  await loginGetData();
}

function onLoginResetSearch() {
  loginSearchForm.value = {
    username: undefined,
    status: undefined,
    created_time: undefined,
    updated_time: undefined,
  };
  void loginResetSearchParams();
}

async function handleLoginOpenDetail(id: number) {
  loginDialogVisible.title = t("module_system.log.title.loginDetail");
  const response = await LoginLogAPI.detail(id);
  Object.assign(loginFormData.value, response.data.data ?? {});
  loginDialogVisible.visible = true;
}

function handleLoginCloseDialog() {
  loginCloseDialog();
}

async function deleteLoginRow(id: number, name: string) {
  try {
    await confirmDelete(t("module_system.log.msg.deleteConfirm", { name }));
    await LoginLogAPI.delete([id]);
    loginTableRef.value?.elTableRef?.clearSelection();
    await loginRefreshRemove();
  } catch {
    /* 用户取消 */
  }
}

function buildLoginRowActions(row: LoginLogTable): TableOperationAction[] {
  const all: TableOperationAction[] = [
    {
      key: "detail",
      label: t("module_system.log.action.detail"),
      artType: "view",
      perm: "module_system:login_log:query",
      run: () => {
        if (row.id != null) void handleLoginOpenDetail(row.id);
      },
    },
    {
      key: "delete",
      label: t("common.delete"),
      artType: "delete",
      icon: "ri:delete-bin-4-line",
      perm: "module_system:login_log:delete",
      run: () => {
        if (row.id != null) deleteLoginRow(row.id, row.username ?? String(row.id));
      },
    },
  ];
  return all;
}

function formatLoginActionCell(row: LoginLogTable) {
  return renderTableOperationCell(buildLoginRowActions(row), {
    wrapperClass: "inline-flex flex-wrap items-center justify-end gap-1 loginlog-table-actions",
  });
}

async function handleLoginBatchDelete() {
  const ids = loginSelectedIds.value;
  if (ids.length === 0) return;
  try {
    await confirmBatchDelete(
      ids.length,
      (loginData.value as LoginLogTable[])
        .filter((r) => ids.includes(r.id!))
        .map((r) => String(r.username ?? r.id))
    );
    loginBatchDeleting.value = true;
    await LoginLogAPI.delete(ids);
    loginTableRef.value?.elTableRef?.clearSelection();
    await loginRefreshRemove();
  } catch {
    /* 用户取消 */
  } finally {
    loginBatchDeleting.value = false;
  }
}

// 修复：登录日志 tab 在组件挂载时数据已请求但 DOM 未就绪，首次切换到时重新请求
const loginTabLoaded = ref(false);
watch(activeTab, (tab) => {
  if (tab === "login" && !loginTabLoaded.value) {
    loginTabLoaded.value = true;
    nextTick(() => {
      void loginGetData();
    });
  }
});

// ==================== 通用 ====================

function getStatusCodeType(code?: number): StatusType {
  if (code === undefined) return "info";
  if (code >= 200 && code < 300) return "success";
  if (code >= 300 && code < 400) return "warning";
  return "danger";
}

function getMethodType(method?: string): StatusType {
  if (method === undefined) return "info";
  if (method === "GET") return "info";
  if (method === "POST") return "success";
  if (method === "PUT" || method === "PATCH") return "warning";
  if (method === "DELETE") return "danger";
  return "info";
}
</script>
