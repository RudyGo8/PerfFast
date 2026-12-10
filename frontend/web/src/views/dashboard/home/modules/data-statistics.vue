<template>
  <div
    class="mb-3 grid grid-cols-[repeat(auto-fit,minmax(min(100%,180px),1fr))] gap-(--fa-card-gap)"
  >
    <FaStatsCard
      v-for="item in cards"
      :key="item.key"
      :title="item.label"
      :value="item.value"
      :description="item.meta"
      :icon="item.icon"
      :theme="item.theme"
    />
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { useI18n } from "vue-i18n";
import DashboardAPI, { type DashboardStatistics } from "@/api/module_monitor/dashboard";

const { t } = useI18n();

const statistics = ref<DashboardStatistics>({
  notice_published: 0,
  notice_total: 0,
  today_logins: 0,
  week_logins: 0,
  today_operations: 0,
  week_operations: 0,
});

const cards = computed(() => [
  {
    key: "notice_published",
    value: statistics.value.notice_published,
    label: t("home.publishedNotices"),
    meta: `${t("home.allNotices")} ${statistics.value.notice_total}`,
    icon: "ri:notification-3-line",
    theme: "brand" as const,
  },
  {
    key: "notice_total",
    value: statistics.value.notice_total,
    label: t("home.allNotices"),
    meta: t("home.goToNotice"),
    icon: "ri:megaphone-line",
    theme: "neutral" as const,
  },
  {
    key: "today_logins",
    value: statistics.value.today_logins,
    label: t("home.todayLogins"),
    meta: `${t("home.last7Days")} ${statistics.value.week_logins}`,
    icon: "ri:login-box-line",
    theme: "neutral" as const,
  },
  {
    key: "today_operations",
    value: statistics.value.today_operations,
    label: t("home.todayOperations"),
    meta: `${t("home.last7Days")} ${statistics.value.week_operations}`,
    icon: "ri:cursor-line",
    theme: "neutral" as const,
  },
]);

onMounted(async () => {
  try {
    const res = await DashboardAPI.getStatistics();
    if (res.data?.data) statistics.value = res.data.data;
  } catch {
    /* 统计加载失败不打断首页 */
  }
});
</script>
