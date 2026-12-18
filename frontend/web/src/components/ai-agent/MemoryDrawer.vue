<!-- 组织记忆治理：个人记忆确认/纠错/撤销；部门/组织级按治理权限展示。 -->
<template>
  <ElDrawer
    v-model="visible"
    :title="$t('aiAgent.memory.title')"
    size="760px"
    :destroy-on-close="true"
    append-to-body
    @open="load"
  >
    <div class="memory">
      <ElAlert type="info" :closable="false" show-icon class="memory__hint">
        <template #title>{{ $t("aiAgent.memory.hint") }}</template>
      </ElAlert>

      <div class="memory__toolbar">
        <ElButton type="primary" :icon="Plus" @click="openCreate">{{
          $t("aiAgent.memory.register")
        }}</ElButton>
        <ElSelect
          v-model="filters.scope"
          clearable
          :placeholder="$t('aiAgent.memory.scopePlaceholder')"
          class="memory__select"
          @change="applyFilters"
        >
          <ElOption :label="$t('aiAgent.memory.scopes.personal')" value="personal" />
          <ElOption :label="$t('aiAgent.memory.scopes.dept')" value="dept" />
          <ElOption :label="$t('aiAgent.memory.scopes.org')" value="org" />
        </ElSelect>
        <ElSelect
          v-model="filters.status"
          clearable
          :placeholder="$t('aiAgent.memory.statusPlaceholder')"
          class="memory__select"
          @change="applyFilters"
        >
          <ElOption :label="$t('aiAgent.memory.statuses.candidate')" value="candidate" />
          <ElOption :label="$t('aiAgent.memory.statuses.active')" value="active" />
          <ElOption :label="$t('aiAgent.memory.statuses.stale')" value="stale" />
          <ElOption :label="$t('aiAgent.memory.statuses.revoked')" value="revoked" />
          <ElOption :label="$t('aiAgent.memory.statuses.expired')" value="expired" />
          <ElOption :label="$t('aiAgent.memory.statuses.superseded')" value="superseded" />
          <ElOption :label="$t('aiAgent.memory.statuses.rejected')" value="rejected" />
        </ElSelect>
        <ElInput
          v-model="filters.keyword"
          clearable
          :placeholder="$t('aiAgent.memory.searchPlaceholder')"
          class="memory__search"
          @keyup.enter="applyFilters"
          @clear="applyFilters"
        />
      </div>

      <FaTable
        :loading="loading"
        :data="data"
        :columns="columns"
        :pagination="pagination"
        @pagination:size-change="handleSizeChange"
        @pagination:current-change="handleCurrentChange"
      />
    </div>

    <FaDialog
      v-model="dialogVisible.visible"
      :title="dialogVisible.title"
      width="640px"
      :form-mode="dialogVisible.type"
      :confirm-loading="submitting"
      @cancel="closeDialog"
      @close="closeDialog"
      @confirm="submit"
    >
      <FaForm
        :key="formKey"
        ref="formRef"
        v-model="form"
        :items="formItems"
        :rules="rules"
        label-width="90px"
        :span="24"
        :show-reset="false"
        :show-submit="false"
      />
    </FaDialog>
  </ElDrawer>
</template>

<script setup lang="ts">
import { Plus } from "@element-plus/icons-vue";
import { ElMessage, ElMessageBox } from "element-plus";

import AiMemoryAPI, {
  type MemoryForm,
  type MemoryItem,
  type MemoryKind,
  type MemoryScope,
} from "@/api/module_ai/memory";
import FaForm from "@/components/forms/fa-form/index.vue";
import type { FormItem } from "@/components/forms/fa-form/index.vue";
import { useCrudDialog } from "@/hooks/core/useCrudDialog";
import { useTable } from "@/hooks/core/useTable";
import { renderTableOperationCell, type TableOperationAction } from "@utils";
import { useI18n } from "vue-i18n";

defineOptions({ name: "AiMemoryDrawer" });

const visible = defineModel<boolean>({ default: false });
const { t } = useI18n();

const KIND_OPTIONS = [
  { label: t("aiAgent.memory.kinds.episodic"), value: "episodic" },
  { label: t("aiAgent.memory.kinds.semantic"), value: "semantic" },
  { label: t("aiAgent.memory.kinds.procedural"), value: "procedural" },
];
const SCOPE_OPTIONS = [
  { label: t("aiAgent.memory.scopes.personal"), value: "personal" },
  { label: t("aiAgent.memory.scopes.dept"), value: "dept" },
  { label: t("aiAgent.memory.scopes.org"), value: "org" },
];
const TRUST_KEYS: Record<string, string> = {
  model_candidate: "model_candidate",
  rule_derived: "rule_derived",
  user_confirmed: "user_confirmed",
  admin_confirmed: "admin_confirmed",
};

const filters = reactive<{ scope?: MemoryScope; status?: string; keyword: string }>({
  scope: undefined,
  status: undefined,
  keyword: "",
});

const { dialogVisible, closeDialog, openDialog } = useCrudDialog();
const formKey = ref(0);
const submitting = ref(false);
const editing = ref<MemoryItem | null>(null);
const formRef = ref<InstanceType<typeof FaForm> | null>(null);
const form = ref<{ title: string; content: string; kind: MemoryKind; scope: MemoryScope }>({
  title: "",
  content: "",
  kind: "semantic",
  scope: "personal",
});

const rules = {
  content: [{ required: true, message: t("aiAgent.memory.form.contentRequired"), trigger: "blur" }],
};

const formItems = computed<FormItem[]>(() => {
  if (dialogVisible.type === "update") {
    return [
      {
        label: t("aiAgent.memory.form.title"),
        key: "title",
        type: "input",
        span: 24,
        props: { maxlength: 200 },
      },
      {
        label: t("aiAgent.memory.form.content"),
        key: "content",
        type: "input",
        span: 24,
        props: { type: "textarea", rows: 8, maxlength: 2000, showWordLimit: true },
      },
    ];
  }
  return [
    {
      label: t("aiAgent.memory.form.content"),
      key: "content",
      type: "input",
      span: 24,
      props: { type: "textarea", rows: 8, maxlength: 2000, showWordLimit: true },
    },
    {
      label: t("aiAgent.memory.form.kind"),
      key: "kind",
      type: "select",
      span: 12,
      props: { options: KIND_OPTIONS },
    },
    {
      label: t("aiAgent.memory.form.scope"),
      key: "scope",
      type: "select",
      span: 12,
      props: { options: SCOPE_OPTIONS },
    },
    {
      label: t("aiAgent.memory.form.title"),
      key: "title",
      type: "input",
      span: 24,
      props: { maxlength: 200 },
    },
  ];
});

const {
  columns,
  data,
  loading,
  pagination,
  getData,
  replaceSearchParams,
  handleSizeChange,
  handleCurrentChange,
  refreshData,
} = useTable({
  core: {
    apiFn: (params: Record<string, unknown>) =>
      AiMemoryAPI.list({
        ...params,
        scope: filters.scope,
        status: filters.status as never,
        keyword: filters.keyword.trim() || undefined,
      }),
    apiParams: { page_no: 1, page_size: 10 },
    columnsFactory: () => [
      {
        prop: "title",
        label: t("aiAgent.memory.columns.title"),
        minWidth: 180,
        showOverflowTooltip: true,
      },
      {
        prop: "kind",
        label: t("aiAgent.memory.columns.kind"),
        width: 80,
        formatter: (row: MemoryItem) => kindLabel(row.kind),
      },
      {
        prop: "scope",
        label: t("aiAgent.memory.columns.scope"),
        width: 90,
        formatter: (row: MemoryItem) => scopeLabel(row.scope),
      },
      {
        prop: "status",
        label: t("aiAgent.memory.columns.status"),
        width: 110,
        status: {
          candidate: { type: "warning", text: t("aiAgent.memory.statuses.candidate") },
          active: { type: "success", text: t("aiAgent.memory.statuses.active") },
          stale: { type: "warning", text: t("aiAgent.memory.statuses.stale") },
          expired: { type: "info", text: t("aiAgent.memory.statuses.expired") },
          superseded: { type: "info", text: t("aiAgent.memory.statuses.superseded") },
          revoked: { type: "danger", text: t("aiAgent.memory.statuses.revoked") },
          rejected: { type: "info", text: t("aiAgent.memory.statuses.rejected") },
        },
      },
      {
        prop: "trust_level",
        label: t("aiAgent.memory.columns.trust"),
        width: 110,
        formatter: (row: MemoryItem) => trustLabel(row.trust_level),
      },
      {
        prop: "source_ref",
        label: t("aiAgent.memory.columns.source"),
        minWidth: 160,
        showOverflowTooltip: true,
        formatter: (row: MemoryItem) => memorySource(row),
      },
      { prop: "version", label: t("aiAgent.memory.columns.version"), width: 70, align: "center" },
      {
        prop: "use_count",
        label: t("aiAgent.memory.columns.citations"),
        width: 70,
        align: "right",
      },
      {
        prop: "updated_time",
        label: t("aiAgent.memory.columns.updated"),
        width: 165,
        showOverflowTooltip: true,
      },
      {
        prop: "operation",
        label: t("aiAgent.memory.columns.actions"),
        width: 210,
        fixed: "right",
        align: "center",
        formatter: (row: MemoryItem) => formatRowActions(row),
      },
    ],
  },
});

function kindLabel(value: string) {
  return KIND_OPTIONS.find((item) => item.value === value)?.label ?? value;
}
function scopeLabel(value: string) {
  return SCOPE_OPTIONS.find((item) => item.value === value)?.label ?? value;
}
function trustLabel(value: string) {
  return TRUST_KEYS[value] ? t(`aiAgent.memory.trust.${value}`) : value;
}

/** 来源与版本用于判断记忆是否仍可追溯；失效来源明确标注，避免旧事实被当成现况。 */
function memorySource(row: MemoryItem) {
  const ref = row.source_ref ?? {};
  const objectType = typeof ref.object_type === "string" ? ref.object_type : "";
  const objectId = ref.object_id ? `#${String(ref.object_id)}` : "";
  const parts = [row.source_type || t("aiAgent.memory.source.manual")];
  if (objectType) parts.push(`${objectType}${objectId}`);
  if (row.source_version) parts.push(`v${row.source_version}`);
  if (row.status === "stale") parts.push(t("aiAgent.memory.source.expired"));
  return parts.join(" · ");
}

function applyFilters() {
  replaceSearchParams({ page_no: 1 });
  void getData();
}

function load() {
  void getData();
}

function openCreate() {
  editing.value = null;
  form.value = { title: "", content: "", kind: "semantic", scope: "personal" };
  formKey.value += 1;
  openDialog("create", t("aiAgent.memory.dialogs.create"));
}

function openEdit(row: MemoryItem) {
  editing.value = row;
  form.value = { title: row.title, content: row.content, kind: row.kind, scope: row.scope };
  formKey.value += 1;
  openDialog("update", t("aiAgent.memory.dialogs.edit"));
}

async function submit() {
  if (!form.value.content.trim()) {
    ElMessage.warning(t("aiAgent.memory.messages.contentRequired"));
    return;
  }
  submitting.value = true;
  try {
    if (dialogVisible.type === "update" && editing.value) {
      const payload: MemoryForm = {
        title: form.value.title.trim(),
        content: form.value.content.trim(),
      };
      await AiMemoryAPI.update(editing.value.memory_id, payload);
      ElMessage.success(t("aiAgent.memory.messages.updated"));
    } else {
      await AiMemoryAPI.createCandidate({
        content: form.value.content.trim(),
        title: form.value.title.trim() || undefined,
        kind: form.value.kind,
        scope: form.value.scope,
      });
      ElMessage.success(t("aiAgent.memory.messages.created"));
    }
    closeDialog();
    await refreshData();
  } finally {
    submitting.value = false;
  }
}

async function confirmRow(row: MemoryItem) {
  await AiMemoryAPI.confirm([row.memory_id]);
  ElMessage.success(t("aiAgent.memory.messages.confirmed"));
  await refreshData();
}

async function revokeRow(row: MemoryItem) {
  await ElMessageBox.confirm(
    t("aiAgent.memory.messages.revokeConfirm", { title: row.title }),
    t("aiAgent.memory.messages.revokeTitle"),
    { type: "warning" }
  );
  await AiMemoryAPI.revoke([row.memory_id]);
  ElMessage.success(t("aiAgent.memory.messages.revoked"));
  await refreshData();
}

async function removeRow(row: MemoryItem) {
  await ElMessageBox.confirm(
    t("aiAgent.memory.messages.deleteConfirm", { title: row.title }),
    t("aiAgent.memory.messages.deleteTitle"),
    { type: "warning" }
  );
  await AiMemoryAPI.remove([row.memory_id]);
  ElMessage.success(t("aiAgent.memory.messages.deleted"));
  await refreshData();
}

function formatRowActions(row: MemoryItem) {
  const actions: TableOperationAction[] = [];
  // 个人记忆由本人管理；部门/组织记忆必须显示治理权限，避免把 403 暴露成可点操作。
  const managePerm =
    row.scope === "personal" ? "module_ai:memory:manage" : "module_ai:memory:govern";
  if (row.status === "candidate") {
    actions.push({
      key: "confirm",
      label: t("aiAgent.memory.actions.confirm"),
      artType: "edit",
      perm: managePerm,
      run: () => void confirmRow(row),
    });
  }
  if (row.status === "candidate" || row.status === "active") {
    actions.push({
      key: "edit",
      label: t("aiAgent.memory.actions.edit"),
      artType: "edit",
      perm: managePerm,
      run: () => openEdit(row),
    });
    actions.push({
      key: "revoke",
      label: t("aiAgent.memory.actions.revoke"),
      artType: "delete",
      perm: managePerm,
      run: () => void revokeRow(row),
    });
  }
  actions.push({
    key: "delete",
    label: t("aiAgent.memory.actions.delete"),
    artType: "delete",
    perm: managePerm,
    run: () => void removeRow(row),
  });
  return renderTableOperationCell(actions);
}
</script>

<style scoped>
.memory {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.memory__hint :deep(.el-alert__title) {
  font-size: var(--font-size-data);
}

.memory__toolbar {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
}

.memory__select {
  width: 120px;
}

.memory__search {
  width: 220px;
}
</style>
