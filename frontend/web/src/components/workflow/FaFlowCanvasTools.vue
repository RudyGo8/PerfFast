<template>
  <Controls v-if="showControls" :show-interactive="showInteractive" />
  <Background :pattern-color="patternColor" :gap="16" />
  <MiniMap pannable zoomable />
</template>

<script setup lang="ts">
import { Background } from "@vue-flow/background";
import { Controls } from "@vue-flow/controls";
import { MiniMap } from "@vue-flow/minimap";
import "@vue-flow/core/dist/style.css";
import "@vue-flow/core/dist/theme-default.css";
import "@vue-flow/controls/dist/style.css";
import "@vue-flow/minimap/dist/style.css";

withDefaults(
  defineProps<{ patternColor?: string; showInteractive?: boolean; showControls?: boolean }>(),
  {
    patternColor: "var(--vi-border)",
    showInteractive: true,
    showControls: true,
  }
);
</script>
