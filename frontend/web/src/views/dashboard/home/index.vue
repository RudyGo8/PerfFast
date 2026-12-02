<template>
  <div class="perf-workbench">
    <WelcomeBanner
      :compact="!isAdmin"
      :info="data?.welcome"
      :departments="data?.workbench?.departments"
    />
    <template v-if="isAdmin">
      <FaDashboardSkeleton v-if="loading && !data" />
      <ElAlert v-else-if="failed && !data" :title="t('workbench.loadFailed')" type="error" :closable="false">
        <ElButton link type="primary" @click="load(true)">{{ t("workbench.retry") }}</ElButton>
      </ElAlert>
      <AdminWorkbench v-else-if="data" :data="data" />
      <p v-else class="workbench-section workbench-empty">{{ t("workbench.noAccess") }}</p>
    </template>
    <BusinessPortal v-else :data="data">
      <FaDashboardSkeleton v-if="loading && !data" />
      <ElAlert v-else-if="failed && !data" :title="t('workbench.loadFailed')" type="error" :closable="false">
        <ElButton link type="primary" @click="load(true)">{{ t("workbench.retry") }}</ElButton>
      </ElAlert>
      <p v-else-if="!data" class="workbench-section workbench-empty">
        {{ t("workbench.noAccess") }}
      </p>
    </BusinessPortal>
    <section
      v-if="canMonitor"
      class="workbench-operations"
      aria-labelledby="system-operation-heading"
    >
      <h3 id="system-operation-heading">{{ t("workbench.systemOperations") }}</h3>
      <DataStatistics />
      <LoginStatistics />
      <OperationStatistics />
    </section>
  </div>
</template>

<script setup lang="ts">
import { computed, defineAsyncComponent, onActivated, onDeactivated, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { useUserStore } from "@stores";
import { checkPerm } from "@/utils/checkPerm";
import PerfDashboardAPI, { type PerfDashboard } from "@/api/module_perf/dashboard";
import WelcomeBanner from "./modules/welcome-banner.vue";
import "./workbench.scss";

defineOptions({ name: "Home", inheritAttrs: false });

const AdminWorkbench = defineAsyncComponent(() => import("./modules/AdminWorkbench.vue"));
const BusinessPortal = defineAsyncComponent(() => import("./modules/BusinessPortal.vue"));
const DataStatistics = defineAsyncComponent(() => import("./modules/data-statistics.vue"));
const LoginStatistics = defineAsyncComponent(() => import("./modules/login-statistics.vue"));
const OperationStatistics = defineAsyncComponent(
  () => import("./modules/operation-statistics.vue")
);

const { t } = useI18n();
const user = useUserStore();
const ownerId = computed(() => user.basicInfo.id ?? user.basicInfo.user_id);
const canView = computed(() => ownerId.value != null && checkPerm("module_perf:dashboard:query"));
const canMonitor = computed(
  () => ownerId.value != null && checkPerm("module_monitor:dashboard:query")
);
const data = ref<PerfDashboard>();
const loading = ref(false);
const failed = ref(false);
const isAdmin = computed(() =>
  data.value?.workbench
    ? data.value.workbench.audience === "admin"
    : !!(
        user.basicInfo.is_superuser ||
        user.basicInfo.roles?.some((role) => role.code === "system_admin")
      )
);

// 工作台是 KeepAlive 页面：默认 60s 内返回不重复请求，避免每次切页都重新拉取全部区块。
const CACHE_MS = 60_000;
let loadedAt = 0;
let requestId = 0;
async function load(force = false) {
  if (!canView.value) {
    data.value = undefined;
    loadedAt = 0;
    loading.value = false;
    return;
  }
  if (!force && data.value && Date.now() - loadedAt < CACHE_MS) return;
  const current = ++requestId;
  failed.value = false;
  loading.value = true;
  try {
    const response = await PerfDashboardAPI.getDashboard();
    if (current !== requestId) return;
    data.value = response.data.data;
    loadedAt = Date.now();
    if (!data.value) failed.value = true;
  } catch {
    if (current === requestId) failed.value = true;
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
  if (returnFromAnotherPage && !loading.value) void load();
  returnFromAnotherPage = false;
});
</script>
