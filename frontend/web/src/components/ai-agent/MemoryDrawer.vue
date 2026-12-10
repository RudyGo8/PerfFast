<!-- 组织记忆治理：个人记忆确认/纠错/撤销；部门/组织级按治理权限展示。 -->
<template>
  <ElDrawer
    v-model="visible"
    title="组织记忆"
    size="760px"
    :destroy-on-close="true"
    append-to-body
    @open="load"
  >
    <div class="memory">
      <ElAlert type="info" :closable="false" show-icon class="memory__hint">
        <template #title> 只有「已确认」的记忆会参与回答；候选记忆需要确认后才会生效。 </template>
      </ElAlert>

      <div class="memory__toolbar">
        <ElButton type="primary" :icon="Plus" @click="openCreate">登记记忆</ElButton>
        <ElSelect
          v-model="filters.scope"
          clearable
          placeholder="作用域"
          class="memory__select"
          @change="applyFilters"
        >
          <ElOption label="个人" value="personal" />
          <ElOption label="部门" value="dept" />
          <ElOption label="组织" value="org" />
        </ElSelect>
        <ElSelect
          v-model="filters.status"
          clearable
          placeholder="状态"
          class="memory__select"
          @change="applyFilters"
        >
          <ElOption label="候选" value="candidate" />
          <ElOption label="已确认" value="active" />
          <ElOption label="待重新确认" value="stale" />
          <ElOption label="已撤销" value="revoked" />
          <ElOption label="已过期" value="expired" />
          <ElOption label="已替代" value="superseded" />
          <ElOption label="已驳回" value="rejected" />
        </ElSelect>
        <ElInput
          v-model="filters.keyword"
          clearable
          placeholder="搜索标题 / 内容"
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

defineOptions({ name: "AiMemoryDrawer" });

const visible = defineModel<boolean>({ default: false });

const KIND_OPTIONS = [
  { label: "情景", value: "episodic" },
  { label: "语义", value: "semantic" },
  { label: "程序", value: "procedural" },
];
const SCOPE_OPTIONS = [
  { label: "个人", value: "personal" },
  { label: "部门", value: "dept" },
  { label: "组织", value: "org" },
];
const TRUST_LABELS: Record<string, string> = {
  model_candidate: "模型候选",
  rule_derived: "规则提取",
  user_confirmed: "用户确认",
  admin_confirmed: "管理员确认",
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
  content: [{ required: true, message: "请输入记忆内容", trigger: "blur" }],
};

const formItems = computed<FormItem[]>(() => {
  if (dialogVisible.type === "update") {
    return [
      { label: "标题", key: "title", type: "input", span: 24, props: { maxlength: 200 } },
      {
        label: "内容",
        key: "content",
        type: "input",
        span: 24,
        props: { type: "textarea", rows: 8, maxlength: 2000, showWordLimit: true },
      },
    ];
  }
  return [
    {
      label: "内容",
      key: "content",
      type: "input",
      span: 24,
      props: { type: "textarea", rows: 8, maxlength: 2000, showWordLimit: true },
    },
    { label: "类型", key: "kind", type: "select", span: 12, props: { options: KIND_OPTIONS } },
    { label: "作用域", key: "scope", type: "select", span: 12, props: { options: SCOPE_OPTIONS } },
    { label: "标题", key: "title", type: "input", span: 24, props: { maxlength: 200 } },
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
      { prop: "title", label: "标题", minWidth: 180, showOverflowTooltip: true },
      {
        prop: "kind",
        label: "类型",
        width: 80,
        formatter: (row: MemoryItem) => kindLabel(row.kind),
      },
      {
        prop: "scope",
        label: "作用域",
        width: 90,
        formatter: (row: MemoryItem) => scopeLabel(row.scope),
      },
      {
        prop: "status",
        label: "状态",
        width: 110,
        status: {
          candidate: { type: "warning", text: "候选" },
          active: { type: "success", text: "已确认" },
          stale: { type: "warning", text: "待重新确认" },
          expired: { type: "info", text: "已过期" },
          superseded: { type: "info", text: "已替代" },
          revoked: { type: "danger", text: "已撤销" },
          rejected: { type: "info", text: "已驳回" },
        },
      },
      {
        prop: "trust_level",
        label: "可信度",
        width: 110,
        formatter: (row: MemoryItem) => TRUST_LABELS[row.trust_level] ?? row.trust_level,
      },
      {
        prop: "source_ref",
        label: "来源",
        minWidth: 160,
        showOverflowTooltip: true,
        formatter: (row: MemoryItem) => memorySource(row),
      },
      { prop: "version", label: "版本", width: 70, align: "center" },
      { prop: "use_count", label: "引用", width: 70, align: "center" },
      { prop: "updated_time", label: "更新时间", width: 165, showOverflowTooltip: true },
      {
        prop: "operation",
        label: "操作",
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

/** 来源与版本用于判断记忆是否仍可追溯；失效来源明确标注，避免旧事实被当成现况。 */
function memorySource(row: MemoryItem) {
  const ref = row.source_ref ?? {};
  const objectType = typeof ref.object_type === "string" ? ref.object_type : "";
  const objectId = ref.object_id ? `#${String(ref.object_id)}` : "";
  const parts = [row.source_type || "手工"];
  if (objectType) parts.push(`${objectType}${objectId}`);
  if (row.source_version) parts.push(`v${row.source_version}`);
  if (row.status === "stale") parts.push("来源已失效");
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
  openDialog("create", "登记候选记忆");
}

function openEdit(row: MemoryItem) {
  editing.value = row;
  form.value = { title: row.title, content: row.content, kind: row.kind, scope: row.scope };
  formKey.value += 1;
  openDialog("update", "纠正记忆");
}

async function submit() {
  if (!form.value.content.trim()) {
    ElMessage.warning("请输入记忆内容");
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
      ElMessage.success("记忆已更新，需重新确认后生效");
    } else {
      await AiMemoryAPI.createCandidate({
        content: form.value.content.trim(),
        title: form.value.title.trim() || undefined,
        kind: form.value.kind,
        scope: form.value.scope,
      });
      ElMessage.success("已登记为候选记忆，确认后才会参与回答");
    }
    closeDialog();
    await refreshData();
  } finally {
    submitting.value = false;
  }
}

async function confirmRow(row: MemoryItem) {
  await AiMemoryAPI.confirm([row.memory_id]);
  ElMessage.success("记忆已确认");
  await refreshData();
}

async function revokeRow(row: MemoryItem) {
  await ElMessageBox.confirm(`确定撤销「${row.title}」吗？撤销后不再参与回答。`, "撤销记忆", {
    type: "warning",
  });
  await AiMemoryAPI.revoke([row.memory_id]);
  ElMessage.success("记忆已撤销");
  await refreshData();
}

async function removeRow(row: MemoryItem) {
  await ElMessageBox.confirm(`确定删除「${row.title}」吗？`, "删除记忆", { type: "warning" });
  await AiMemoryAPI.remove([row.memory_id]);
  ElMessage.success("记忆已删除");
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
      label: "确认",
      artType: "edit",
      perm: managePerm,
      run: () => void confirmRow(row),
    });
  }
  if (row.status === "candidate" || row.status === "active") {
    actions.push({
      key: "edit",
      label: "纠正",
      artType: "edit",
      perm: managePerm,
      run: () => openEdit(row),
    });
    actions.push({
      key: "revoke",
      label: "撤销",
      artType: "delete",
      perm: managePerm,
      run: () => void revokeRow(row),
    });
  }
  actions.push({
    key: "delete",
    label: "删除",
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
