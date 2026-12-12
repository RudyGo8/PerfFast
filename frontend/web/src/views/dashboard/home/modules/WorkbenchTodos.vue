<template>
  <WorkbenchSection :title="title" icon="ri:time-line">
    <template #action>
      <ElButton
        v-if="items.length && todos && todos.total > todos.items.length"
        link
        type="primary"
        @click="viewAll"
      >
        {{ t("workbench.viewAll") }}
      </ElButton>
    </template>
    <ul v-if="items.length" class="workbench-todos">
      <li v-for="item in items" :key="`${item.type}-${item.biz_id}`" class="workbench-todo">
        <FaSvgIcon icon="ri:task-line" aria-hidden="true" class="workbench-todo__icon" />
        <div class="workbench-todo__body">
          <ElButton link class="workbench-todo__title" @click="openTodo(item)">
            {{ item.title }}
          </ElButton>
          <p v-if="todoMeta(item)" class="workbench-todo__meta">{{ todoMeta(item) }}</p>
        </div>
        <time v-if="item.deadline" :datetime="item.deadline">{{ item.deadline }}</time>
        <ElButton link type="primary" class="workbench-todo__action" @click="openTodo(item)">
          {{ t("workbench.handleNow") }}
        </ElButton>
      </li>
    </ul>
    <div v-else class="workbench-empty workbench-empty-state">
      <FaSvgIcon icon="ri:clipboard-line" aria-hidden="true" />
      <span>{{ t(todos ? "workbench.noTodos" : "workbench.sourceUnavailable") }}</span>
    </div>
    <ElDrawer v-model="showAll" :title="title" size="min(540px, 100vw)">
      <ElSkeleton v-if="loading" :rows="5" animated />
      <ElAlert v-else-if="failed" :title="t('workbench.loadFailed')" type="error" :closable="false">
        <ElButton link type="primary" @click="viewAll">{{ t("workbench.retry") }}</ElButton>
      </ElAlert>
      <template v-else-if="allTodos">
        <p>
          {{ t("workbench.todoCount", { shown: allItems.length, total: allTodos.total }) }}
        </p>
        <ul class="workbench-todos">
          <li v-for="item in allItems" :key="`${item.type}-${item.biz_id}`" class="workbench-todo">
            <FaSvgIcon icon="ri:task-line" aria-hidden="true" class="workbench-todo__icon" />
            <div class="workbench-todo__body">
              <ElButton link class="workbench-todo__title" @click="openTodo(item)">
                {{ item.title }}
              </ElButton>
              <p v-if="todoMeta(item)" class="workbench-todo__meta">{{ todoMeta(item) }}</p>
            </div>
            <ElButton link type="primary" class="workbench-todo__action" @click="openTodo(item)">
              {{ t("workbench.handleNow") }}
            </ElButton>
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
const visibleItems = (todos?: PerfDashboardTodos) =>
  todos?.items.filter((item) => pageByPath(item.path)) ?? [];
const items = computed(() => visibleItems(props.todos));
const allItems = computed(() => visibleItems(allTodos.value));

/** 待办元信息：业务类型 · 责任部门 · 当前状态，缺项时不留空分隔符。 */
function todoMeta(item: PerfDashboardTodoItem): string {
  return [item.biz_type_label, item.dept_name, item.status_label].filter(Boolean).join(" · ");
}

function openTodo(item: PerfDashboardTodoItem) {
  const page = pageByPath(item.path);
  if (!page) return;
  showAll.value = false;
  void openPage(page);
}

async function viewAll() {
  showAll.value = true;
  if (loading.value) return;
  loading.value = true;
  failed.value = false;
  try {
    const response = await PerfDashboardAPI.getTodos(100);
    allTodos.value = response.data.data;
  } catch {
    failed.value = true;
  } finally {
    loading.value = false;
  }
}
</script>
