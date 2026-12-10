<template>
  <div class="fa-full-height">
    <ElCard class="fa-table-card">
      <FaTableHeader
        layout="refresh,columns"
        :loading="store.tasksLoading"
        @refresh="store.loadTasks()"
      >
        <template #left>
          <div class="flex items-center gap-3">
            <strong>后台任务</strong>
            <span class="text-xs text-(--el-text-color-secondary)"
              >持久任务由 worker 执行；取消通过代次隔离，失败可恢复</span
            >
          </div>
        </template>
      </FaTableHeader>

      <div class="task-create">
        <ElInput
          v-model="draft"
          placeholder="输入后台任务，例如：整理当前会话的结论并给出待办"
          maxlength="2000"
          clearable
          @keyup.enter="submit"
        />
        <ElButton type="primary" :loading="creating" :disabled="!draft.trim()" @click="submit"
          >提交任务</ElButton
        >
      </div>
      <div v-if="!store.activeSessionId" class="task-hint">
        当前没有活动会话，请先到「智能问答」发起一次对话；任务会写入同一会话历史。
      </div>

      <FaTable
        row-key="task_id"
        :data="store.tasks"
        :columns="columns"
        :loading="store.tasksLoading"
        empty-text="暂无后台任务"
      />
    </ElCard>
  </div>
</template>

<script setup lang="ts">
import { h, onBeforeUnmount, onMounted, ref } from "vue";
import { ElButton, ElMessage, ElTag } from "element-plus";

import FaTable from "@/components/tables/fa-table/index.vue";
import FaTableHeader from "@/components/tables/fa-table-header/index.vue";
import { useAgentStore } from "@stores";

defineOptions({ name: "AiAgentTasks" });

const store = useAgentStore();
const draft = ref("");
const creating = ref(false);
let timer: number | undefined;

const STATUS_LABELS: Record<string, string> = {
  queued: "排队中",
  running: "执行中",
  waiting_approval: "待审批",
  completed: "已完成",
  failed: "失败",
  cancelled: "已取消",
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
  if (!store.activeSessionId) {
    ElMessage.warning("请先在智能问答中创建会话");
    return;
  }
  creating.value = true;
  try {
    await store.createTask(text);
    draft.value = "";
    ElMessage.success("任务已提交");
  } catch (error: any) {
    ElMessage.error(error?.response?.data?.msg || error?.message || "提交失败");
  } finally {
    creating.value = false;
  }
}

async function cancel(taskId: string) {
  try {
    await store.cancelTask(taskId);
    ElMessage.success("任务已取消");
  } catch (error: any) {
    ElMessage.error(error?.response?.data?.msg || error?.message || "取消失败");
  }
}

async function resume(taskId: string) {
  try {
    await store.resumeTask(taskId);
    ElMessage.success("任务已恢复");
  } catch (error: any) {
    ElMessage.error(error?.response?.data?.msg || error?.message || "恢复失败");
  }
}

const columns = [
  {
    prop: "status",
    label: "状态",
    width: 110,
    formatter: (row: any) =>
      h(
        ElTag,
        { size: "small", effect: "plain", type: STATUS_TYPES[row.status] || "info" },
        () => STATUS_LABELS[row.status] || row.status
      ),
  },
  { prop: "prompt", label: "任务", minWidth: 260, showOverflowTooltip: true },
  {
    prop: "result",
    label: "结果",
    minWidth: 220,
    formatter: (row: any) => row.result?.answer || row.error || "—",
  },
  {
    prop: "created_at",
    label: "创建时间",
    width: 190,
    formatter: (row: any) => formatTime(row.created_at),
  },
  {
    label: "操作",
    width: 150,
    formatter: (row: any) =>
      h("div", { class: "flex gap-1" }, [
        ["queued", "running"].includes(row.status)
          ? h(
              ElButton,
              { text: true, type: "danger", onClick: () => cancel(row.task_id) },
              () => "取消"
            )
          : null,
        ["failed", "waiting_approval"].includes(row.status)
          ? h(
              ElButton,
              { text: true, type: "primary", onClick: () => resume(row.task_id) },
              () => "恢复"
            )
          : null,
      ]),
  },
];

onMounted(() => {
  void store.loadTasks();
  timer = window.setInterval(() => void store.loadTasks(), 8000);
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
