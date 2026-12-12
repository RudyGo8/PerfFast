<template>
  <component :is="as" class="fa-card fa-card-surface" :class="{ 'fa-card-compact': compact }">
    <header v-if="$slots.header" class="fa-card-title mb-(--fa-card-gap) shrink-0">
      <slot name="header" />
    </header>
    <header
      v-else-if="title || description || tip || $slots.title || $slots.actions"
      class="fa-card-heading"
    >
      <div class="fa-card-heading-copy">
        <component
          :is="heading"
          v-if="title || tip || $slots.title"
          class="fa-card-title"
          :class="{ 'inline-flex items-center gap-1': Boolean(tip) }"
        >
          <slot name="title">{{ title }}</slot>
          <FaInfoTip v-if="tip" :content="tip" />
        </component>
        <p v-if="description" class="fa-card-description">{{ description }}</p>
      </div>
      <div v-if="$slots.actions" class="fa-card-actions">
        <slot name="actions" />
      </div>
    </header>
    <div v-if="bodyClass" :class="bodyClass"><slot /></div>
    <slot v-else />
    <footer v-if="$slots.footer" class="mt-(--fa-card-gap)"><slot name="footer" /></footer>
  </component>
</template>

<script setup lang="ts">
import FaInfoTip from "@/components/display/fa-info-tip/index.vue";

defineOptions({ name: "FaCard" });

withDefaults(
  defineProps<{
    as?: "article" | "section" | "div" | "button";
    heading?: "h2" | "h3" | "h4";
    title?: string;
    description?: string;
    tip?: string;
    compact?: boolean;
    bodyClass?: string;
  }>(),
  { as: "article", heading: "h3" }
);
</script>
