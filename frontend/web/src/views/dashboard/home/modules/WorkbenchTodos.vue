<template>
  <WorkbenchSection :title="title" icon="ri:time-line">
    <template #action>
      <ElButton
        v-if="items.length && todos && todos.total > todos.items.length"
        link
        type="primary"
        @click="viewAll()"
      >
        {{ t("workbench.viewAll") }}
      </ElButton>
    </template>
    <ul v-if="items.length" class="workbench-list">
      <li v-for="item in items" :key="`${item.type}-${item.biz_id}`">
        <FaSvgIcon icon="ri:task-line" aria-hidden="true" />
        <ElButton link @click="openTodo(item)">
          {{ item.title }}
        </ElButton>
        <time v-if="item.deadline" :datetime="item.deadline">{{ item.deadline }}</time>
      </li>
    </ul>
    <p v-else class="workbench-empty">
      {{ t(todos ? "workbench.noTodos" : "workbench.sourceUnavailable") }}
    </p>
    <ElDrawer v-model="showAll" :title="title" size="min(540px, 100vw)">
      <ElSkeleton v-if="loading" :rows="5" animated />
      <ElAlert v-else-if="failed" :title="t('workbench.loadFailed')" type="error" :closable="false">
        <ElButton link type="primary" @click="viewAll(true)">{{ t("workbench.retry") }}</ElButton>
      </ElAlert>
      <template v-else-if="allTodos">
        <p>
          {{ t("workbench.todoCount", { shown: allItems.length, total: allTodos.total }) }}
        </p>
        <ul class="workbench-list">
          <li v-for="item in allItems" :key="`${item.type}-${item.biz_id}`">
            <ElButton link @click="openTodo(item)">
              {{ item.title }}
            </ElButton>
            <time v-if="item.deadline" :datetime="item.deadline">{{ item.deadline }}</time>
          </li>
        </ul>
      </template>
    </ElDrawer>
  </WorkbenchSection>
</template>

<script setup lang="ts">
import { computed, ref } from "vue";
import { useI18n } from "vue-i18n";
import PerfDashboardAPI, {
  type PerfDashboardTodoItem,
  type PerfDashboardTodos,
} from "@/api/module_perf/dashboard";
import { useWorkbenchNavigation } from "../workbench";
import WorkbenchSection from "./WorkbenchSection.vue";

const props = defineProps<{ title: string; todos?: PerfDashboardTodos }>();
const { t } = useI18n();
const { openPage, pageByPath } = useWorkbenchNavigation();
const showAll = ref(false);
const loading = ref(false);
const failed = ref(false);
const allTodos = ref<PerfDashboardTodos>();
let loadedAt = 0;
const visibleItems = (todos?: PerfDashboardTodos) =>
  todos?.items.filter((item) => pageByPath(item.path)) ?? [];
const items = computed(() => visibleItems(props.todos));
const allItems = computed(() => visibleItems(allTodos.value));

function openTodo(item: PerfDashboardTodoItem) {
  const page = pageByPath(item.path);
  if (!page) return;
  showAll.value = false;
  void openPage(page);
}

async function viewAll(force = false) {
  showAll.value = true;
  if (loading.value) return;
  // 抽屉打开即复用 60s 内结果，避免每次点「查看全部」都重复请求。
  if (!force && allTodos.value && Date.now() - loadedAt < 60_000) return;
  loading.value = true;
  failed.value = false;
  try {
    const response = await PerfDashboardAPI.getTodos(100);
    allTodos.value = response.data.data;
    loadedAt = Date.now();
  } catch {
    failed.value = true;
  } finally {
    loading.value = false;
  }
}
</script>
