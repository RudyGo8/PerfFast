<template>
  <FaCard
    :title="t('home.loginStatistics')"
    :description="t('home.loginStatisticsDesc')"
    class="mb-3"
  >
    <ElRow :gutter="12">
      <ElCol :xs="24" :md="8" class="mb-4 md:mb-0">
        <FaChartCard
          :title="t('home.osDistribution')"
          :empty="!loginStats.os_distribution.length"
          :loading="loading"
          :error="error"
          heading="h4"
          min-height="260px"
          compact
        >
          <FaRingChart
            :data="loginStats.os_distribution"
            height="260px"
            :show-legend="true"
            legend-position="bottom"
          />
        </FaChartCard>
      </ElCol>
      <ElCol :xs="24" :md="8" class="mb-4 md:mb-0">
        <FaChartCard
          :title="t('home.browserDistribution')"
          :empty="!loginStats.browser_distribution.length"
          :loading="loading"
          :error="error"
          heading="h4"
          min-height="260px"
          compact
        >
          <FaRingChart
            :data="loginStats.browser_distribution"
            height="260px"
            :show-legend="true"
            legend-position="bottom"
          />
        </FaChartCard>
      </ElCol>
      <ElCol :xs="24" :md="8">
        <FaChartCard
          :title="t('home.locationTop')"
          :empty="!locationNames.length"
          :loading="loading"
          :error="error"
          heading="h4"
          min-height="260px"
          compact
        >
          <FaHBarChart :data="locationValues" :x-axis-data="locationNames" height="260px" />
        </FaChartCard>
      </ElCol>
    </ElRow>

    <FaChartCard
      class="mt-3"
      :title="t('home.loginTrend')"
      :empty="!trend.dates.length"
      :loading="loading"
      :error="error"
      heading="h4"
      min-height="300px"
      compact
    >
      <FaLineChart
        :data="trendSeries"
        :x-axis-data="trend.dates"
        height="300px"
        :show-legend="true"
        legend-position="bottom"
      />
    </FaChartCard>
  </FaCard>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { useI18n } from "vue-i18n";
import DashboardAPI, {
  type LoginStatistics,
  type LoginTrend,
} from "@/api/module_monitor/dashboard";

const { t } = useI18n();
const loading = ref(true);
const error = ref(false);

const loginStats = ref<LoginStatistics>({
  os_distribution: [],
  browser_distribution: [],
  location_distribution: [],
});
const trend = ref<LoginTrend>({ dates: [], login_counts: [], location_series: [] });

const locationNames = computed(() =>
  loginStats.value.location_distribution.map((item) => item.name)
);
const locationValues = computed(() =>
  loginStats.value.location_distribution.map((item) => item.value)
);

const trendSeries = computed(() => [
  { name: t("home.totalLogins"), data: trend.value.login_counts, showAreaColor: true },
  ...trend.value.location_series.map((series) => ({ name: series.name, data: series.data })),
]);

onMounted(async () => {
  try {
    const [statsRes, trendRes] = await Promise.all([
      DashboardAPI.getLoginStatistics(),
      DashboardAPI.getLoginTrend(),
    ]);
    if (statsRes.data?.data) loginStats.value = statsRes.data.data;
    if (trendRes.data?.data) trend.value = trendRes.data.data;
  } catch {
    error.value = true;
  } finally {
    loading.value = false;
  }
});
</script>
