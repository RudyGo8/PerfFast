<template>
  <WorkbenchSection :title="title" icon="ri:list-check-2">
    <template #action>
      <ElButton v-if="todos" link type="primary" @click="viewAll">
        {{ t("workbench.allTodos") }}
        <FaSvgIcon icon="ri:arrow-right-s-line" aria-hidden="true" />
      </ElButton>
    </template>

    <div class="workbench-todos__tabs" role="tablist">
      <button
        v-for="option in tabs"
        :key="option.key"
        type="button"
        role="tab"
        class="workbench-todos__tab"
        :class="{ 'is-active': tab === option.key }"
        :aria-selected="tab === option.key"
        @click="selectTab(option.key)"
      >
        {{ option.label }}
        <span class="workbench-todos__count">{{ option.count }}</span>
      </button>
    </div>

    <ElSkeleton v-if="loading" :rows="3" animated />
    <ElAlert v-else-if="failed" :title="t('workbench.loadFailed')" type="error" :closable="false">
      <ElButton link type="primary" @click="loadFull(true)">{{ t("workbench.retry") }}</ElButton>
    </ElAlert>
    <ul v-else-if="items.length" class="workbench-todos">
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
      <span>{{ emptyLabel }}</span>
    </div>

    <ElDrawer v-model="showAll" :title="title" size="min(540px, 100vw)">
      <ElSkeleton v-if="loading" :rows="5" animated />
      <ElAlert v-else-if="failed" :title="t('workbench.loadFailed')" type="error" :closable="false">
        <ElButton link type="primary" @click="loadFull(true)">{{ t("workbench.retry") }}</ElButton>
      </ElAlert>
      <template v-else-if="fullTodos">
        <p>
          {{ t("workbench.todoCount", { shown: allItems.length, total: fullTodos.total }) }}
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

type TodoTab = "all" | "approval" | "other";

const props = defineProps<{
  title: string;
  todos?: PerfDashboardTodos;
  /** 待我审批数量：与工作台 KPI 同一口径（审批引擎来源） */
  pendingApproval?: number;
}>();
const { t } = useI18n();
const { openPage, pageByPath } = useWorkbenchNavigation();
const tab = ref<TodoTab>("all");
const showAll = ref(false);
const loading = ref(false);
const failed = ref(false);
const fullTodos = ref<PerfDashboardTodos>();

/** 只展示当前身份能打开详情页的待办。 */
const reachable = (todos?: PerfDashboardTodos) =>
  todos?.items.filter((item) => pageByPath(item.path)) ?? [];
const items = computed(() =>
  reachable(fullTodos.value ?? props.todos).filter(
    (item) => tab.value === "all" || item.category === tab.value
  )
);
const allItems = computed(() => reachable(fullTodos.value));

const total = computed(() => props.todos?.total ?? 0);
const approvalCount = computed(() => Math.min(props.pendingApproval ?? 0, total.value));
const tabs = computed(() => [
  { key: "all" as const, label: t("workbench.todoTabAll"), count: total.value },
  { key: "approval" as const, label: t("workbench.todoTabApproval"), count: approvalCount.value },
  {
    key: "other" as const,
    label: t("workbench.todoTabOther"),
    count: total.value - approvalCount.value,
  },
]);
const emptyLabel = computed(() => {
  if (!props.todos) return t("workbench.sourceUnavailable");
  if (tab.value === "approval") return t("workbench.noApprovalTodos");
  if (tab.value === "other") return t("workbench.noOtherTodos");
  return t("workbench.noTodos");
});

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

/** 完整待办只拉一次，筛选项与「全部待办」共用同一份，不再各请求一遍。 */
async function loadFull(force = false) {
  if (loading.value || (fullTodos.value && !force)) return;
  loading.value = true;
  failed.value = false;
  try {
    const response = await PerfDashboardAPI.getTodos(100);
    fullTodos.value = response.data.data;
  } catch {
    failed.value = true;
  } finally {
    loading.value = false;
  }
}

async function selectTab(next: TodoTab) {
  tab.value = next;
  // 「全部」先用工作台已带回的前几条；分类筛选需要完整列表才能算全。
  if (next !== "all") await loadFull();
}

async function viewAll() {
  showAll.value = true;
  await loadFull();
}
</script>
