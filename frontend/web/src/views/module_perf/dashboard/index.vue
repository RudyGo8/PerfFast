<template>
  <div class="perf-workbench">
    <template v-if="isAdmin">
      <FaDashboardSkeleton v-if="loading" />
      <ElAlert v-else-if="failed" :title="t('workbench.loadFailed')" type="error" :closable="false">
        <ElButton link type="primary" @click="load">{{ t("workbench.retry") }}</ElButton>
      </ElAlert>
      <AdminWorkbench v-else-if="data" :data="data" />
      <p v-else class="workbench-section workbench-empty">{{ t("workbench.noAccess") }}</p>
    </template>
    <BusinessPortal v-else :data="data">
      <FaDashboardSkeleton v-if="loading" />
      <ElAlert v-else-if="failed" :title="t('workbench.loadFailed')" type="error" :closable="false">
        <ElButton link type="primary" @click="load">{{ t("workbench.retry") }}</ElButton>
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
async function load() {
  const current = ++requestId;
  data.value = undefined;
  failed.value = false;
  loading.value = canView.value;
  if (!canView.value) return;
  try {
    const response = await PerfDashboardAPI.getDashboard();
    if (current === requestId) {
      data.value = response.data.data;
      if (!data.value) failed.value = true;
    }
  } catch {
    if (current === requestId) failed.value = true;
  } finally {
    if (current === requestId) loading.value = false;
  }
}
watch([ownerId, canView], load, { immediate: true });

let returnFromAnotherPage = false;
onDeactivated(() => {
  returnFromAnotherPage = true;
});
onActivated(() => {
  if (returnFromAnotherPage && !loading.value) void load();
  returnFromAnotherPage = false;
});
</script>
