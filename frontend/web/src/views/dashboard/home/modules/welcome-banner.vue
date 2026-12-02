<template>
  <div class="welcome-banner" :class="{ 'is-compact': compact }">
    <div
      class="flex flex-col gap-4 md:flex-row md:items-center md:justify-between px-8 py-6 text-white"
    >
      <div>
        <h2 class="m-0 mb-2 text-2xl font-semibold">{{ greeting }}，{{ displayName }}</h2>
        <div class="flex items-center flex-wrap gap-3">
          <ElTag :type="roleTagType" size="small" effect="plain">{{ roleText }}</ElTag>
          <span v-if="deptName" class="text-sm opacity-90">{{ deptName }}</span>
          <span v-if="periodText" class="text-sm opacity-90">
            {{ periodLabel }}：{{ periodText }}
          </span>
          <ElPopover v-if="canShowIdentity" placement="bottom-start" :width="260" trigger="click">
            <template #reference>
              <ElButton size="small" plain>{{ t("workbench.identity") }}</ElButton>
            </template>
            <div class="identity-fields">
              <strong>{{ t("workbench.role") }}</strong>
              <span>{{ roleText }}</span>
              <template v-if="periodText">
                <strong>{{ periodLabel }}</strong>
                <span>{{ periodText }}</span>
              </template>
              <template v-if="departments.length">
                <strong>{{ t("workbench.department") }}</strong>
                <span>{{ departments.join(" · ") }}</span>
              </template>
              <ElButton size="small" disabled>{{ t("workbench.switchIdentity") }}</ElButton>
              <p>{{ t("workbench.identityUnavailable") }}</p>
            </div>
          </ElPopover>
        </div>
      </div>
      <div class="flex flex-wrap gap-6 md:justify-end">
        <div class="flex items-center gap-2">
          <FaSvgIcon icon="ri:time-line" class="text-lg" />
          <span class="text-xl font-semibold font-mono">{{ currentTime }}</span>
        </div>
        <div class="flex items-center gap-2">
          <FaSvgIcon icon="ri:calendar-line" class="text-lg" />
          <span>{{ currentDate }}</span>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onActivated, onDeactivated, onMounted, onUnmounted, ref } from "vue";
import { useI18n } from "vue-i18n";
import { useUserStore } from "@stores";

import type { PerfDashboardWelcome } from "@/api/module_perf/dashboard";

const props = withDefaults(
  defineProps<{ compact?: boolean; info?: PerfDashboardWelcome; departments?: string[] }>(),
  { compact: false, departments: () => [] }
);
const { t, te } = useI18n();
const userStore = useUserStore();
const basicInfo = computed(() => userStore.basicInfo);

const displayName = computed(
  () => props.info?.name || basicInfo.value?.name || basicInfo.value?.username || "-"
);

const roles = computed(() => {
  const values = props.info?.role_names.length
    ? props.info.role_names
    : basicInfo.value?.role_names;
  return [...new Set(values?.filter((value): value is string => !!value) ?? [])];
});
const deptName = computed(() => props.info?.dept_name || basicInfo.value?.dept_name);
const periodLabel = computed(() => (te("workbench.period") ? t("workbench.period") : "考核周期"));
const periodText = computed(() => props.info?.period_name || props.info?.period_code || "");
const roleText = computed(() => {
  if (basicInfo.value?.is_superuser) return t("home.superAdmin");
  return roles.value.join(" · ") || t("workbench.noRole");
});
const canShowIdentity = computed(
  () => props.compact && (roles.value.length > 1 || props.departments.length > 1)
);

const roleTagType = computed(() => (basicInfo.value?.is_superuser ? "danger" : "primary"));

const now = ref(new Date());
const greeting = computed(() => {
  const hour = now.value.getHours();
  if (hour < 6) return t("home.greetings.lateNight");
  if (hour < 9) return t("home.greetings.morning");
  if (hour < 12) return t("home.greetings.forenoon");
  if (hour < 14) return t("home.greetings.noon");
  if (hour < 18) return t("home.greetings.afternoon");
  if (hour < 22) return t("home.greetings.evening");
  return t("home.greetings.night");
});

const pad = (n: number) => String(n).padStart(2, "0");
const currentTime = computed(
  () => `${pad(now.value.getHours())}:${pad(now.value.getMinutes())}:${pad(now.value.getSeconds())}`
);
const currentDate = computed(() => {
  const date = now.value;
  const week = t(
    `home.weekdays.${["sun", "mon", "tue", "wed", "thu", "fri", "sat"][date.getDay()]}`
  );
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${week}`;
});
let timer: number | null = null;
const updateTime = () => {
  now.value = new Date();
};

const startTimer = () => {
  if (timer === null) {
    updateTime();
    timer = window.setInterval(updateTime, 1000);
  }
};

const stopTimer = () => {
  if (timer !== null) {
    clearInterval(timer);
    timer = null;
  }
};

onMounted(startTimer);
onUnmounted(stopTimer);
// 页面被 KeepAlive 缓存时暂停/恢复时钟
onActivated(startTimer);
onDeactivated(stopTimer);
</script>

<style scoped>
.welcome-banner {
  overflow: hidden;
  background: linear-gradient(
    135deg,
    var(--theme-color) 0%,
    color-mix(in srgb, var(--theme-color) 40%, #6f7bff) 100%
  );
  border-radius: 16px;
}

.welcome-banner.is-compact > div {
  padding: 22px 28px;
}

.identity-fields {
  display: grid;
  gap: 6px;
}

.identity-fields p {
  margin: 0;
  color: var(--el-text-color-secondary);
}

@media (width < 600px) {
  .welcome-banner.is-compact > div {
    padding: 18px;
  }
}
</style>
