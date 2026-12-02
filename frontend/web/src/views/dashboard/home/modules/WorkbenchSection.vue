<template>
  <section class="workbench-section">
    <header class="workbench-heading">
      <div>
        <h3>
          <FaSvgIcon v-if="icon" :icon="icon" />
          {{ title }}
        </h3>
        <p v-if="description">{{ description }}</p>
      </div>
      <slot name="action" />
    </header>
    <slot />
  </section>
</template>

<script setup lang="ts">
defineProps<{ title: string; icon?: string; description?: string }>();
</script>
