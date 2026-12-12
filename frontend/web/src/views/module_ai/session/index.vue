<template>
  <div class="fa-full-height">
    <FaCard class="fa-table-card">
      <FaTableHeader
        layout="refresh,columns"
        :loading="store.sessionsLoading"
        @refresh="store.loadSessions()"
      >
        <template #left>
          <span class="text-xs text-(--el-text-color-secondary)">{{
            t("module_ai.session.description")
          }}</span>
        </template>
      </FaTableHeader>
      <FaTable
        row-key="session_id"
        :data="store.sessions"
        :columns="columns"
        :loading="store.sessionsLoading"
        :empty-text="t('module_ai.session.empty')"
      />
    </FaCard>

    <FaDialog
      v-model="renameVisible"
      :title="t('module_ai.session.renameTitle')"
      width="420px"
      :confirm-loading="renaming"
      @confirm="submitRename"
    >
      <ElInput
        v-model="renameTitle"
        maxlength="200"
        show-word-limit
        :placeholder="t('module_ai.session.titlePlaceholder')"
      />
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

const { t } = useI18n();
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
    ElMessage.warning(t("module_ai.session.titleRequired"));
    return;
  }
  renaming.value = true;
  try {
    await store.renameSession(renameTarget.value, title);
    renameVisible.value = false;
    ElMessage.success(t("module_ai.session.renamed"));
  } catch (error: any) {
    ElMessage.error(
      error?.response?.data?.msg || error?.message || t("module_ai.session.renameFailed")
    );
  } finally {
    renaming.value = false;
  }
}

async function remove(sessionId: string) {
  try {
    await ElMessageBox.confirm(
      t("module_ai.session.deleteConfirm"),
      t("module_ai.session.deleteTitle"),
      { type: "warning" }
    );
    await store.removeSession(sessionId);
    ElMessage.success(t("module_ai.session.deleted"));
  } catch (error: any) {
    if (error !== "cancel")
      ElMessage.error(
        error?.response?.data?.msg || error?.message || t("module_ai.session.deleteFailed")
      );
  }
}

const columns = [
  {
    prop: "title",
    label: t("module_ai.session.colTitle"),
    minWidth: 220,
    formatter: (row: any) => row.title || t("module_ai.session.untitled"),
  },
  { prop: "message_count", label: t("module_ai.session.messageCount"), width: 100, align: "right" },
  {
    prop: "last_active_time",
    label: t("module_ai.session.lastActive"),
    width: 190,
    formatter: (row: any) => formatTime(row.last_active_time),
  },
  {
    label: t("module_ai.session.actions"),
    width: 210,
    formatter: (row: any) =>
      h("div", { class: "flex gap-1" }, [
        h(ElButton, { text: true, type: "primary", onClick: () => open(row.session_id) }, () =>
          t("module_ai.session.open")
        ),
        h(
          ElButton,
          { text: true, onClick: () => startRename(row.session_id, row.title || "") },
          () => t("module_ai.session.rename")
        ),
        h(ElButton, { text: true, type: "danger", onClick: () => remove(row.session_id) }, () =>
          t("common.delete")
        ),
      ]),
  },
];

onMounted(() => store.loadSessions());
</script>
