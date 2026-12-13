<template>
  <div class="perf-workbench">
    <template v-if="isAdmin">
      <FaDashboardSkeleton v-if="loading" />
      <ElAlert v-else-if="failed" :title="t('workbench.loadFailed')" type="error" :closable="false">
        <ElButton link type="primary" @click="load(true)">{{ t("workbench.retry") }}</ElButton>
      </ElAlert>
      <AdminWorkbench
        v-else-if="data"
        :data="data"
        :can-analyze="canAnalyze"
        @refresh="load(true)"
      />
      <FaCard v-else compact
        ><p class="fa-stat-caption">{{ t("workbench.noAccess") }}</p></FaCard
      >
    </template>
    <BusinessPortal v-else :data="data">
      <FaDashboardSkeleton v-if="loading" />
      <ElAlert v-else-if="failed" :title="t('workbench.loadFailed')" type="error" :closable="false">
        <ElButton link type="primary" @click="load(true)">{{ t("workbench.retry") }}</ElButton>
      </ElAlert>
      <FaCard v-else-if="!data" compact
        ><p class="fa-stat-caption">{{ t("workbench.noAccess") }}</p></FaCard
      >
    </BusinessPortal>

    <ElButton
      v-if="!isAdmin && canAnalyze"
      class="insight-fab"
      type="primary"
      round
      :title="t('module_perf.insightAi.openHint')"
      @click="insightVisible = true"
    >
      <span class="mr-1.5 inline-block h-[30px] w-[30px] shrink-0"
        ><AgentAvatar :state="assistantPanel?.avatarState" scene="workbench"
      /></span>
      <span>{{ t("module_perf.insightAi.open") }}</span>
    </ElButton>
    <PerfInsightAiDrawer
      ref="assistantPanel"
      v-if="!isAdmin && canAnalyze"
      v-model="insightVisible"
      scene="workbench"
      :period-code="data?.welcome.period_code ?? ''"
    />
  </div>
</template>

<script setup lang="ts">
import { computed, defineAsyncComponent, onActivated, onDeactivated, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { useUserStore } from "@stores";
import { checkPerm } from "@/utils/checkPerm";
import AgentAvatar from "@/components/ai-agent/AgentAvatar.vue";
import PerfInsightAiDrawer from "@/views/module_perf/components/insight-ai-drawer.vue";
import PerfDashboardAPI, { type PerfDashboard } from "@/api/module_perf/dashboard";
import { getDataRevision } from "@/utils/data-revision";
import "@/views/dashboard/home/workbench.scss";
import { useAgentBusinessContext } from "@/components/ai-agent/context";

defineOptions({ name: "ModulePerfDashboard", inheritAttrs: false });

const AdminWorkbench = defineAsyncComponent(
  () => import("@/views/dashboard/home/modules/AdminWorkbench.vue")
);
const BusinessPortal = defineAsyncComponent(
  () => import("@/views/dashboard/home/modules/BusinessPortal.vue")
);

const { t } = useI18n();
const user = useUserStore();
const ownerId = computed(() => user.basicInfo.id ?? user.basicInfo.user_id);
const canView = computed(() => ownerId.value != null && checkPerm("module_perf:dashboard:query"));
const data = ref<PerfDashboard>();

// 工作台：把当前考核周期与身份部门发布给 AI，避免重复追问时间/范围。
useAgentBusinessContext(() => ({
  period_code: data.value?.welcome.period_code || undefined,
  period_name: data.value?.welcome.period_name || undefined,
  dept_name: data.value?.welcome.dept_name || undefined,
}));
const assistantPanel = ref<InstanceType<typeof PerfInsightAiDrawer> | null>(null);
const insightVisible = ref(false);
const canAnalyze = computed(() => checkPerm("module_perf:review:query"));
const loading = ref(false);
const failed = ref(false);
const isAdmin = computed(() =>
  data.value?.workbench
    ? data.value.workbench.audience === "admin"
    : Boolean(user.basicInfo.admin_privilege)
);

let requestId = 0;
const loadedAt = ref(0);
/** 已有数据的复用窗口：页面切回时不立刻重发请求，降低无效刷新 */
const FRESH_MS = 60_000;
/** 加载时的数据修订号：别处发生写操作后，即使还在 60s 内也重新拉取 */
let loadedRevision = 0;

async function load(force = false) {
  if (canView.value && getDataRevision() !== loadedRevision) force = true;
  if (!force && data.value && Date.now() - loadedAt.value < FRESH_MS) return;
  const current = ++requestId;
  const revisionAtRequest = getDataRevision();
  failed.value = false;
  // 已有数据时保留旧内容静默刷新，避免切换页面闪骨架屏
  loading.value = !data.value && canView.value;
  if (!canView.value) return;
  try {
    const response = await PerfDashboardAPI.getDashboard();
    if (current === requestId) {
      data.value = response.data.data;
      loadedAt.value = Date.now();
      loadedRevision = revisionAtRequest;
      if (!data.value) failed.value = true;
    }
  } catch {
    if (current === requestId && !data.value) failed.value = true;
  } finally {
    if (current === requestId) loading.value = false;
  }
}
watch([ownerId, canView], () => void load(true), { immediate: true });

let returnFromAnotherPage = false;
onDeactivated(() => {
  returnFromAnotherPage = true;
});
onActivated(() => {
  if (returnFromAnotherPage) void load();
  returnFromAnotherPage = false;
});
</script>

<style scoped>
/* 助手停靠时避免浮动按钮遮挡输入框。 */
:global(.agent-ai-workspace.is-docked .perf-workbench .insight-fab) {
  display: none;
}

.insight-fab {
  position: fixed;
  right: 24px;
  bottom: 24px;
  z-index: 1500;
  box-shadow: 0 6px 18px var(--el-color-primary-light-5);
}
</style>
