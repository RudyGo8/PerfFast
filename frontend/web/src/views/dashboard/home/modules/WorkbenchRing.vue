<template>
  <div v-if="data?.length" class="workbench-ring">
    <FaRingChart
      :data="data"
      :colors="palette"
      :center-text="String(total)"
      :radius="['58%', '85%']"
      :border-radius="5"
      height="168px"
    />
    <ul class="ring-key">
      <li v-for="(item, index) in data" :key="item.name">
        <i :style="{ backgroundColor: palette[index % palette.length] }" aria-hidden="true" />
        <span>{{ item.name }}</span>
        <span>{{ item.value }} ({{ percentage(item.value, total) }})</span>
      </li>
    </ul>
  </div>
  <p v-else class="workbench-empty workbench-chart-empty">
    {{ t(data == null ? "workbench.sourceUnavailable" : "workbench.noData") }}
  </p>
</template>

<script setup lang="ts">
import { computed } from "vue";
import { useI18n } from "vue-i18n";
import type { WorkbenchCount } from "@/api/module_perf/dashboard";
import { percentage } from "../workbench";

const props = defineProps<{ data?: WorkbenchCount[] | null }>();
const { t } = useI18n();
const palette = ["#de491d", "#43baf4", "#a9bafa", "#12bfa2", "#785de2", "#eca330", "#8796a4"];
const total = computed(() => props.data?.reduce((sum, item) => sum + item.value, 0) ?? 0);
</script>
