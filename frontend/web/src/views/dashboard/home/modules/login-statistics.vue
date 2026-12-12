<template>
  <FaCard
    :title="t('home.loginStatistics')"
    :description="t('home.loginStatisticsDesc')"
    class="home-chart-card mb-5"
  >
    <div class="home-chart-grid">
      <section>
        <h4 class="home-chart-title">{{ t("home.osDistribution") }}</h4>
        <FaRingChart
          :data="loginStats.os_distribution"
          :colors="legacyColors"
          height="260px"
          :show-legend="true"
          legend-position="bottom"
        />
      </section>
      <section>
        <h4 class="home-chart-title">{{ t("home.browserDistribution") }}</h4>
        <FaRingChart
          :data="loginStats.browser_distribution"
          :colors="legacyColors"
          height="260px"
          :show-legend="true"
          legend-position="bottom"
        />
      </section>
      <section>
        <h4 class="home-chart-title">{{ t("home.locationTop") }}</h4>
        <FaHBarChart
          :data="locationValues"
          :x-axis-data="locationNames"
          :colors="legacyBar"
          height="260px"
        />
      </section>
    </div>

    <div class="home-chart-divider">
      <h4 class="home-chart-title">{{ t("home.loginTrend") }}</h4>
      <FaLineChart
        :data="trendSeries"
        :x-axis-data="trend.dates"
        :colors="legacyColors"
        height="300px"
        :show-legend="true"
        legend-position="bottom"
      />
    </div>
  </FaCard>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { useI18n } from "vue-i18n";
import DashboardAPI, {
  type LoginStatistics,
  type LoginTrend,
} from "@/api/module_monitor/dashboard";
import { legacyBarColors, legacyChartColors } from "../workbench";

const { t } = useI18n();
const legacyColors = legacyChartColors();
const legacyBar = legacyBarColors();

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
    /* 统计加载失败不打断首页 */
  }
});
</script>
