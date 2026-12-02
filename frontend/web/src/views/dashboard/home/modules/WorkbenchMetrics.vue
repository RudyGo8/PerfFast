<template>
  <div class="workbench-metrics">
    <article v-for="item in items" :key="item.label" class="workbench-metric">
      <div>
        <strong>{{ item.value ?? "—" }}</strong>
        <div>{{ item.label }}</div>
        <p v-if="item.detail">{{ item.detail }}</p>
      </div>
      <span class="workbench-metric-icon" :class="item.tone">
        <FaSvgIcon :icon="item.icon" />
      </span>
    </article>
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
