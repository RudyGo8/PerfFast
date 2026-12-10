<template>
  <FaCard as="section" :title="title" :description="description">
    <template v-if="icon" #title>
      <span class="workbench-section-title">
        <FaSvgIcon :icon="icon" aria-hidden="true" />
        {{ title }}
      </span>
    </template>
    <template v-if="$slots.action" #actions><slot name="action" /></template>
    <slot />
  </FaCard>
</template>

<script setup lang="ts">
defineProps<{ title: string; icon?: string; description?: string }>();
</script>
