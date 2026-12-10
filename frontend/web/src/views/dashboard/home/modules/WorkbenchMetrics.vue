<template>
  <div class="workbench-metrics">
    <FaStatsCard
      v-for="item in items"
      :key="item.label"
      :title="item.label"
      :value="item.value"
      :description="item.detail"
      :theme="item.theme"
      :tone="item.tone"
      :icon="item.icon"
      compact
    />
  </div>
</template>

<script setup lang="ts">
import type { CardTheme, CardTone } from "@/components/cards/card.types";

defineProps<{
  items: {
    label: string;
    value?: number | string | null;
    detail?: string;
    icon: string;
    theme?: CardTheme;
    tone?: CardTone;
  }[];
}>();
</script>
