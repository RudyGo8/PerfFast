<template>
  <div class="perf-workbench">
    <template v-if="isAdmin">
      <FaDashboardSkeleton v-if="loading" />
      <ElAlert v-else-if="failed" :title="t('workbench.loadFailed')" type="error" :closable="false">
        <ElButton link type="primary" @click="load(true)">{{ t("workbench.retry") }}</ElButton>
      </ElAlert>
      <AdminWorkbench v-else-if="data" :data="data" />
      <p v-else class="workbench-section workbench-empty">{{ t("workbench.noAccess") }}</p>
    </template>
    <BusinessPortal v-else :data="data">
      <FaDashboardSkeleton v-if="loading" />
      <ElAlert v-else-if="failed" :title="t('workbench.loadFailed')" type="error" :closable="false">
        <ElButton link type="primary" @click="load(true)">{{ t("workbench.retry") }}</ElButton>
      </ElAlert>
      <p v-else-if="!data" class="workbench-section workbench-empty">
        {{ t("workbench.noAccess") }}
      </p>
    </BusinessPortal>
  </div>
</template>

<script setup lang="ts">
import { computed, defineAsyncComponent, onActivated, onDeactivated, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { useUserStore } from "@stores";
import { checkPerm } from "@/utils/checkPerm";
import PerfDashboardAPI, { type PerfDashboard } from "@/api/module_perf/dashboard";
import { getDataRevision } from "@/utils/data-revision";
import "@/views/dashboard/home/workbench.scss";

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
