<template>
  <div class="fa-full-height">
    <ElCard class="fa-table-card">
      <FaTableHeader
        layout="refresh,columns"
        :loading="store.sessionsLoading"
        @refresh="store.loadSessions()"
      >
        <template #left>
          <div class="flex items-center gap-3">
            <strong>会话列表</strong>
            <span class="text-xs text-(--el-text-color-secondary)"
              >会话与澄清状态由后端持久化，按当前业务身份隔离</span
            >
          </div>
        </template>
      </FaTableHeader>
      <FaTable
        row-key="session_id"
        :data="store.sessions"
        :columns="columns"
        :loading="store.sessionsLoading"
        empty-text="还没有会话"
      />
    </ElCard>

    <FaDialog
      v-model="renameVisible"
      title="重命名会话"
      width="420px"
      :confirm-loading="renaming"
      @confirm="submitRename"
    >
      <ElInput v-model="renameTitle" maxlength="200" show-word-limit placeholder="输入会话标题" />
    </FaDialog>
  </div>
</template>

<script setup lang="ts">
import { h, onMounted, ref } from "vue";
import { useRouter } from "vue-router";
import { ElButton, ElMessage, ElMessageBox } from "element-plus";

import FaDialog from "@/components/modal/fa-dialog/index.vue";
import FaTable from "@/components/tables/fa-table/index.vue";
import FaTableHeader from "@/components/tables/fa-table-header/index.vue";
import { useAgentStore } from "@stores";

defineOptions({ name: "AiAgentSessions" });

const store = useAgentStore();
const router = useRouter();
const renameVisible = ref(false);
const renameTitle = ref("");
const renameTarget = ref("");
const renaming = ref(false);

function formatTime(value?: string) {
  if (!value) return "—";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "—" : date.toLocaleString("zh-CN", { hour12: false });
}

function open(sessionId: string) {
  return router.push({ path: "/ai-assistant/agent", query: { session_id: sessionId } });
}

function startRename(sessionId: string, title: string) {
  renameTarget.value = sessionId;
  renameTitle.value = title;
  renameVisible.value = true;
}

async function submitRename() {
  const title = renameTitle.value.trim();
  if (!title) {
    ElMessage.warning("会话标题不能为空");
    return;
  }
  renaming.value = true;
  try {
    await store.renameSession(renameTarget.value, title);
    renameVisible.value = false;
    ElMessage.success("已重命名");
  } catch (error: any) {
    ElMessage.error(error?.response?.data?.msg || error?.message || "重命名失败");
  } finally {
    renaming.value = false;
  }
}

async function remove(sessionId: string) {
  try {
    await ElMessageBox.confirm("删除后会话与消息不可恢复，确定？", "删除会话", { type: "warning" });
    await store.removeSession(sessionId);
    ElMessage.success("已删除");
  } catch (error: any) {
    if (error !== "cancel")
      ElMessage.error(error?.response?.data?.msg || error?.message || "删除失败");
  }
}

const columns = [
  {
    prop: "title",
    label: "标题",
    minWidth: 220,
    formatter: (row: any) => row.title || "未命名会话",
  },
  { prop: "message_count", label: "消息数", width: 100, align: "right" },
  {
    prop: "last_active_time",
    label: "最近活动",
    width: 190,
    formatter: (row: any) => formatTime(row.last_active_time),
  },
  {
    label: "操作",
    width: 210,
    formatter: (row: any) =>
      h("div", { class: "flex gap-1" }, [
        h(
          ElButton,
          { text: true, type: "primary", onClick: () => open(row.session_id) },
          () => "打开"
        ),
        h(
          ElButton,
          { text: true, onClick: () => startRename(row.session_id, row.title || "") },
          () => "重命名"
        ),
        h(
          ElButton,
          { text: true, type: "danger", onClick: () => remove(row.session_id) },
          () => "删除"
        ),
      ]),
  },
];

onMounted(() => store.loadSessions());
</script>
