<template>
  <component
    :is="as"
    class="fa-card fa-card-surface"
    :class="[{ 'fa-card-compact': compact }, theme && `fa-theme-${theme}`]"
  >
    <header v-if="title || description || $slots.title || $slots.actions" class="fa-card-heading">
      <div class="fa-card-heading-copy">
        <component :is="heading" v-if="title || $slots.title" class="fa-card-title">
          <slot name="title">{{ title }}</slot>
        </component>
        <p v-if="description" class="fa-card-description">{{ description }}</p>
      </div>
      <div v-if="$slots.actions" class="fa-card-actions">
        <slot name="actions" />
      </div>
    </header>
    <slot />
  </component>
</template>

<script setup lang="ts">
import type { CardTheme } from "../card.types";

defineOptions({ name: "FaCard" });

withDefaults(
  defineProps<{
    as?: "article" | "section" | "div" | "button";
    heading?: "h2" | "h3" | "h4";
    title?: string;
    description?: string;
    compact?: boolean;
    /** 分类主题：决定卡片浅色背景与强调色 */
    theme?: CardTheme;
  }>(),
  { as: "article", heading: "h3" }
);
</script>
