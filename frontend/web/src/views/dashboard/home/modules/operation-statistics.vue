<template>
  <FaCard
    :title="t('home.operationStatistics')"
    :description="t('home.operationStatisticsDesc')"
    class="mb-3"
  >
    <ElRow :gutter="12">
      <ElCol :xs="24" :md="8" class="mb-4 md:mb-0">
        <FaChartCard
          :title="t('home.typeDistribution')"
          :empty="!operationStats.type_distribution.length"
          :loading="loading"
          :error="error"
          heading="h4"
          min-height="260px"
          compact
        >
          <FaRingChart
            :data="operationStats.type_distribution"
            height="260px"
            :show-legend="true"
            legend-position="bottom"
          />
        </FaChartCard>
      </ElCol>
      <ElCol :xs="24" :md="8" class="mb-4 md:mb-0">
        <FaChartCard
          :title="t('home.moduleTop')"
          :empty="!operationStats.module_distribution.length"
          :loading="loading"
          :error="error"
          heading="h4"
          min-height="260px"
          compact
        >
          <FaRingChart
            :data="operationStats.module_distribution"
            height="260px"
            :show-legend="true"
            legend-position="bottom"
          />
        </FaChartCard>
      </ElCol>
      <ElCol :xs="24" :md="8">
        <FaChartCard
          :title="t('home.operationTrend')"
          :empty="!operationStats.dates.length"
          :loading="loading"
          :error="error"
          heading="h4"
          min-height="260px"
          compact
        >
          <FaLineChart
            :data="operationStats.daily_trend"
            :x-axis-data="operationStats.dates"
            height="260px"
            :show-area-color="true"
          />
        </FaChartCard>
      </ElCol>
    </ElRow>
  </FaCard>
</template>

<script setup lang="ts">
import { onMounted, ref } from "vue";
import { useI18n } from "vue-i18n";
import DashboardAPI, { type OperationStatistics } from "@/api/module_monitor/dashboard";

const { t } = useI18n();
const loading = ref(true);
const error = ref(false);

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
    error.value = true;
  } finally {
    loading.value = false;
  }
});
</script>
