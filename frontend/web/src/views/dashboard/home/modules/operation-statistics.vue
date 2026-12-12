<template>
  <FaCard
    :title="t('home.operationStatistics')"
    :description="t('home.operationStatisticsDesc')"
    class="home-chart-card"
  >
    <div class="home-chart-grid">
      <section>
        <h4 class="home-chart-title">{{ t("home.typeDistribution") }}</h4>
        <FaRingChart
          :data="operationStats.type_distribution"
          :colors="legacyColors"
          height="260px"
          :show-legend="true"
          legend-position="bottom"
        />
      </section>
      <section>
        <h4 class="home-chart-title">{{ t("home.moduleTop") }}</h4>
        <FaRingChart
          :data="operationStats.module_distribution"
          :colors="legacyColors"
          height="260px"
          :show-legend="true"
          legend-position="bottom"
        />
      </section>
      <section>
        <h4 class="home-chart-title">{{ t("home.operationTrend") }}</h4>
        <FaLineChart
          :data="operationStats.daily_trend"
          :x-axis-data="operationStats.dates"
          :colors="legacyColors"
          height="260px"
          :show-area-color="true"
        />
      </section>
    </div>
  </FaCard>
</template>

<script setup lang="ts">
import { onMounted, ref } from "vue";
import { useI18n } from "vue-i18n";
import DashboardAPI, { type OperationStatistics } from "@/api/module_monitor/dashboard";
import { legacyChartColors } from "../workbench";

const { t } = useI18n();
const legacyColors = legacyChartColors();

const operationStats = ref<OperationStatistics>({
  dates: [],
  type_distribution: [],
  daily_trend: [],
  module_distribution: [],
});

onMounted(async () => {
  try {
    const res = await DashboardAPI.getOperationStatistics();
    if (res.data?.data) operationStats.value = res.data.data;
  } catch {
    /* 统计加载失败不打断首页 */
  }
});
</script>
