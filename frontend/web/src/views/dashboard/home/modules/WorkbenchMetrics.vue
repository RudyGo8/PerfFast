<template>
  <div class="workbench-metrics">
    <FaStatsCard
      v-for="item in items"
      :key="item.label"
      layout="kpi"
      plain
      :title="item.label"
      :value="item.value"
      :description="item.detail"
      :tone="item.tone"
      :icon="item.icon"
    />
  </div>
</template>

<script setup lang="ts">
defineProps<{
  items: {
    label: string;
    value?: number | string | null;
    detail?: string;
    icon: string;
    tone?: "success" | "warning" | "danger" | "info";
  }[];
}>();
</script>
