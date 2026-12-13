<template>
  <div class="fa-full-height">
    <FaCard class="fa-table-card">
      <FaTableHeader
        layout="refresh,columns"
        :loading="assistant.tasksLoading"
        @refresh="store.loadTasks('assistant')"
      >
        <template #left>
          <span class="text-xs text-(--el-text-color-secondary)">{{
            t("module_ai.task.description")
          }}</span>
        </template>
      </FaTableHeader>

      <div class="task-create">
        <ElInput
          v-model="draft"
          :placeholder="t('module_ai.task.createPlaceholder')"
          maxlength="2000"
          clearable
          @keyup.enter="submit"
        />
        <ElButton type="primary" :loading="creating" :disabled="!draft.trim()" @click="submit">{{
          t("module_ai.task.submit")
        }}</ElButton>
      </div>
      <div v-if="!assistant.sessionId" class="task-hint">
        {{ t("module_ai.task.noActiveSession") }}
      </div>

      <FaTable
        row-key="task_id"
        :data="assistant.tasks"
        :columns="columns"
        :loading="assistant.tasksLoading"
        :empty-text="t('module_ai.task.empty')"
      />
    </FaCard>
  </div>
</template>

<script setup lang="ts">
import { computed, h, onBeforeUnmount, onMounted, ref } from "vue";
import { ElButton, ElMessage, ElTag } from "element-plus";

import FaTable from "@/components/tables/fa-table/index.vue";
import FaTableHeader from "@/components/tables/fa-table-header/index.vue";
import { useAgentStore } from "@stores";

defineOptions({ name: "AiAgentTasks" });

const { t } = useI18n();
const store = useAgentStore();
// 后台任务挂在完整问答入口的会话上，与悬浮/抽屉入口互不干扰。
const assistant = computed(() => store.channel("assistant"));
const draft = ref("");
const creating = ref(false);
let timer: number | undefined;

const STATUS_LABELS: Record<string, string> = {
  queued: t("module_ai.task.status.queued"),
  running: t("module_ai.task.status.running"),
  waiting_approval: t("module_ai.task.status.waitingApproval"),
  completed: t("module_ai.task.status.completed"),
  failed: t("module_ai.task.status.failed"),
  cancelled: t("module_ai.task.status.cancelled"),
};
const STATUS_TYPES: Record<string, "info" | "primary" | "warning" | "success" | "danger"> = {
  queued: "info",
  running: "primary",
  waiting_approval: "warning",
  completed: "success",
  failed: "danger",
  cancelled: "info",
};

function formatTime(value?: string | null) {
  if (!value) return "—";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "—" : date.toLocaleString("zh-CN", { hour12: false });
}

async function submit() {
  const text = draft.value.trim();
  if (!text) return;
  if (!assistant.value.sessionId) {
    ElMessage.warning(t("module_ai.task.noSession"));
    return;
  }
  creating.value = true;
  try {
    await store.createTask("assistant", text);
    draft.value = "";
    ElMessage.success(t("module_ai.task.submitted"));
  } catch (error: any) {
    ElMessage.error(
      error?.response?.data?.msg || error?.message || t("module_ai.task.submitFailed")
    );
  } finally {
    creating.value = false;
  }
}

async function cancel(taskId: string) {
  try {
    await store.cancelTask("assistant", taskId);
    ElMessage.success(t("module_ai.task.cancelled"));
  } catch (error: any) {
    ElMessage.error(
      error?.response?.data?.msg || error?.message || t("module_ai.task.cancelFailed")
    );
  }
}

async function resume(taskId: string) {
  try {
    await store.resumeTask("assistant", taskId);
    ElMessage.success(t("module_ai.task.resumed"));
  } catch (error: any) {
    ElMessage.error(
      error?.response?.data?.msg || error?.message || t("module_ai.task.resumeFailed")
    );
  }
}

const columns = [
  {
    prop: "status",
    label: t("module_ai.task.colStatus"),
    width: 110,
    formatter: (row: any) =>
      h(
        ElTag,
        { size: "small", effect: "plain", type: STATUS_TYPES[row.status] || "info" },
        () => STATUS_LABELS[row.status] || row.status
      ),
  },
  { prop: "prompt", label: t("module_ai.task.colTask"), minWidth: 260, showOverflowTooltip: true },
  {
    prop: "result",
    label: t("module_ai.task.colResult"),
    minWidth: 220,
    formatter: (row: any) => row.result?.answer || row.error || "—",
  },
  {
    prop: "created_at",
    label: t("module_ai.task.createdAt"),
    width: 190,
    formatter: (row: any) => formatTime(row.created_at),
  },
  {
    label: t("module_ai.task.actions"),
    width: 150,
    formatter: (row: any) =>
      h("div", { class: "flex gap-1" }, [
        ["queued", "running"].includes(row.status)
          ? h(ElButton, { text: true, type: "danger", onClick: () => cancel(row.task_id) }, () =>
              t("common.cancel")
            )
          : null,
        ["failed", "waiting_approval"].includes(row.status)
          ? h(ElButton, { text: true, type: "primary", onClick: () => resume(row.task_id) }, () =>
              t("module_ai.task.resume")
            )
          : null,
      ]),
  },
];

onMounted(() => {
  void store.loadTasks("assistant");
  timer = window.setInterval(() => void store.loadTasks("assistant"), 8000);
});
onBeforeUnmount(() => {
  if (timer) window.clearInterval(timer);
});
</script>

<style scoped>
.task-create {
  display: flex;
  gap: 10px;
  padding: 12px 16px;
  border-bottom: 1px solid var(--el-border-color-lighter);
}

.task-hint {
  padding: 0 16px 10px;
  font-size: var(--font-size-caption);
  color: var(--el-text-color-secondary);
}
</style>
