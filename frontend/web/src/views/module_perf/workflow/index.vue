<template>
  <ElResult v-if="!canQuery" icon="warning" :title="msg('forbidden')" />
  <WorkflowDesigner
    v-else-if="definitionId"
    :key="definitionId"
    :definition-id="definitionId"
    @back="closeDesigner"
  />
  <div v-else class="fa-full-height">
    <FaSearchBar
      v-model="filters"
      :items="searchItems"
      :show-expand="false"
      @search="search"
      @reset="resetFilters"
    />
    <ElCard class="fa-table-card">
      <FaTableHeader
        v-model:columns="columnChecks"
        layout="refresh,columns"
        :loading="loading"
        @refresh="refreshData"
      >
        <template #left>
          <div class="flex items-center gap-3">
            <strong>{{ msg("title") }}</strong>
            <ElButton
              v-if="canEdit"
              v-hasPerm="workflowPermissions.edit"
              type="primary"
              @click="handleOpenDialog('create')"
            >
              {{ msg("create") }}
            </ElButton>
          </div>
        </template>
      </FaTableHeader>
      <ElAlert v-if="error" :title="error.message" type="error" :closable="false" />
      <FaTable
        row-key="id"
        :data="data"
        :columns="columns"
        :loading="loading"
        :pagination="pagination"
        @pagination:size-change="handleSizeChange"
        @pagination:current-change="handleCurrentChange"
      />
    </ElCard>
    <FaDialog
      v-model="dialogVisible.visible"
      :title="msg('create')"
      width="520px"
      form-mode="create"
      :confirm-loading="submitLoading"
      @confirm="handleSubmit()"
      @cancel="handleCloseDialog"
      @close="handleCloseDialog"
    >
      <FaForm
        :key="formRenderKey"
        ref="dataFormRef"
        v-model="form"
        :items="formItems"
        :rules="rules"
        :span="24"
        label-position="top"
      />
    </FaDialog>
  </div>
</template>

<script setup lang="ts">
import { h } from "vue";
import { ElButton, ElTag } from "element-plus";
import PerfWorkflowAPI, {
  type PerfWorkflowDefinition,
  type PerfWorkflowDefinitionForm,
  type PerfWorkflowDefinitionQuery,
} from "@/api/module_perf/workflow";
import FaForm from "@/components/forms/fa-form/index.vue";
import FaSearchBar, { type SearchFormItem } from "@/components/forms/fa-search-bar/index.vue";
import FaDialog from "@/components/modal/fa-dialog/index.vue";
import FaTable from "@/components/tables/fa-table/index.vue";
import FaTableHeader from "@/components/tables/fa-table-header/index.vue";
import { useAuth } from "@/hooks/core/useAuth";
import { useCrudDialog } from "@/hooks/core/useCrudDialog";
import { useCrudForm } from "@/hooks/core/useCrudForm";
import { useTable } from "@/hooks/core/useTable";
import WorkflowDesigner from "./WorkflowDesigner.vue";
import { workflowPermissions } from "./model";

defineOptions({ name: "ModulePerfWorkflowDesigner", inheritAttrs: false });

const { t } = useI18n();
const msg = (key: string) => t(`module_perf.workflow.${key}`);
const { hasAuth } = useAuth();
const canQuery = computed(() => hasAuth(workflowPermissions.query));
const canEdit = computed(() => hasAuth(workflowPermissions.edit));
const route = useRoute();
const router = useRouter();
const definitionId = computed(() => {
  const id = Number(route.query.definition);
  return Number.isSafeInteger(id) && id > 0 ? id : undefined;
});
function openDesigner(id: number) {
  return router.push({ path: route.path, query: { ...route.query, definition: id } });
}
function closeDesigner() {
  const query = { ...route.query };
  delete query.definition;
  return router.push({ path: route.path, query });
}

const statuses = ["draft", "enabled", "disabled"] as const;
const filters = ref<Pick<PerfWorkflowDefinitionQuery, "code" | "name" | "biz_type" | "status">>({});
const searchItems = computed<SearchFormItem[]>(() => [
  { key: "name", label: msg("name"), type: "input" },
  { key: "code", label: msg("code"), type: "input" },
  { key: "biz_type", label: msg("bizType"), type: "input" },
  {
    key: "status",
    label: msg("status"),
    type: "select",
    props: { clearable: true, options: statuses.map((value) => ({ value, label: msg(value) })) },
  },
]);
const {
  data,
  loading,
  error,
  pagination,
  columns,
  columnChecks,
  getData,
  refreshData,
  handleSizeChange,
  handleCurrentChange,
  replaceSearchParams,
  resetSearchParams,
} = useTable({
  core: {
    apiFn: PerfWorkflowAPI.listDefinitions,
    apiParams: { page_no: 1, page_size: 20 },
    immediate: canQuery.value && !definitionId.value,
    columnsFactory: () => [
      { prop: "name", label: msg("name"), minWidth: 180 },
      { prop: "code", label: msg("code"), minWidth: 145 },
      { prop: "biz_type", label: msg("bizType"), minWidth: 120 },
      { prop: "latest_version_no", label: msg("latest"), width: 115 },
      { prop: "published_version_no", label: msg("published"), width: 115 },
      {
        prop: "status",
        label: msg("status"),
        width: 100,
        formatter: (row: PerfWorkflowDefinition) =>
          h(ElTag, { type: row.status === "enabled" ? "success" : "info", effect: "plain" }, () =>
            row.status ? msg(row.status) : "–"
          ),
      },
      {
        prop: "actions",
        label: msg("actions"),
        width: 135,
        fixed: "right",
        formatter: (row: PerfWorkflowDefinition) =>
          h(
            ElButton,
            { link: true, type: "primary", onClick: () => row.id && openDesigner(row.id) },
            () => msg("open")
          ),
      },
    ],
  },
});
watch([canQuery, definitionId], ([permitted, id]) => {
  if (permitted && !id) void refreshData();
});

function resetFilters() {
  filters.value = {};
  return resetSearchParams();
}
function search() {
  const params = Object.fromEntries(
    Object.entries(filters.value).filter(([, value]) => typeof value === "string" && value.trim())
  );
  replaceSearchParams(params);
  return getData();
}

const initialFormData = { code: "", name: "", biz_type: "", description: "" };
const form = ref<PerfWorkflowDefinitionForm>({ ...initialFormData });
const dataFormRef = ref<InstanceType<typeof FaForm> | null>(null);
const formRenderKey = ref(0);
const { dialogVisible } = useCrudDialog();
const formItems = computed(() => [
  { key: "name", label: msg("name"), type: "input", props: { maxlength: 100 } },
  { key: "code", label: msg("code"), type: "input", props: { maxlength: 64 } },
  { key: "biz_type", label: msg("bizType"), type: "input", props: { maxlength: 50 } },
  {
    key: "description",
    label: msg("description"),
    type: "input",
    props: { type: "textarea", maxlength: 500 },
  },
]);
const rules = computed(() => ({
  name: [{ required: true, whitespace: true, message: msg("required") }],
  code: [{ required: true, pattern: /^[a-z][a-z0-9_]{1,63}$/, message: msg("codeFormat") }],
  biz_type: [{ required: true, whitespace: true, message: msg("required") }],
}));
const { handleOpenDialog, handleCloseDialog, handleSubmit, submitLoading } = useCrudForm({
  formData: form,
  initialFormData,
  dialogVisible,
  dataFormRef,
  formRenderKey,
  createApi: async (data) => {
    if (!canQuery.value || !canEdit.value) throw new Error(msg("forbidden"));
    const result = await PerfWorkflowAPI.createDefinition({
      ...data,
      definition_json: { nodes: [], edges: [] },
    });
    const id = result.data.data.id;
    if (id) await openDesigner(id);
  },
});
</script>
