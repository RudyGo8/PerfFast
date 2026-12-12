<template>
  <header class="fa-module-header flex shrink-0 flex-wrap items-end justify-between gap-3">
    <div class="min-w-0">
      <h1 class="fa-card-title">{{ title }}</h1>
      <p v-if="description" class="fa-card-description">{{ description }}</p>
    </div>
    <div v-if="$slots.default" class="flex flex-wrap items-center gap-2">
      <slot />
    </div>
  </header>
</template>

<script setup lang="ts">
defineOptions({ name: "FaModuleHeader" });
defineProps<{ title: string; description?: string }>();
</script>
