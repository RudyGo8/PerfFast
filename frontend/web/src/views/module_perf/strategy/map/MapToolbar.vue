<template>
  <div class="map-toolbar nodrag nopan">
    <div class="map-legend" :aria-label="label('legend')">
      <strong>{{ label("legend") }}</strong>
      <span v-for="item in legend" :key="item.key">
        <i :style="{ backgroundColor: item.color }" />
        {{ label(item.key) }}
      </span>
    </div>
    <div class="map-tools" role="group" :aria-label="label('viewport')">
      <button
        v-for="item in actions"
        :key="item.key"
        type="button"
        :title="label(item.key)"
        :aria-label="label(item.key)"
        :disabled="item.key === 'focus' && !hasSelection"
        :aria-pressed="item.key === 'minimap' ? minimap : undefined"
        @click="emit('action', item.key)"
      >
        <FaSvgIcon :icon="item.icon" />
        <span>{{ label(item.key) }}</span>
      </button>
    </div>
  </div>
</template>

<script lang="ts">
export type MapAction = "fit" | "focus" | "expandAll" | "collapseAll" | "layout" | "minimap";
</script>

<script setup lang="ts">
import { useMapCopy } from "./map-copy";
defineProps<{ hasSelection: boolean; minimap: boolean }>();
const emit = defineEmits<{ action: [MapAction] }>();
const { label } = useMapCopy();
const actions: { key: MapAction; icon: string }[] = [
  { key: "fit", icon: "ri:compass-discover-line" },
  { key: "focus", icon: "ri:focus-3-line" },
  { key: "expandAll", icon: "ri:expand-diagonal-line" },
  { key: "collapseAll", icon: "ri:collapse-diagonal-line" },
  { key: "layout", icon: "ri:node-tree" },
  { key: "minimap", icon: "ri:map-2-line" },
];
const legend = [
  { key: "normal", color: "var(--el-color-success)" },
  { key: "atRisk", color: "var(--map-icon)" },
  { key: "severe", color: "var(--el-color-danger)" },
  { key: "missing", color: "var(--map-muted)" },
] as const;
</script>

<style scoped>
.map-toolbar {
  position: absolute;
  inset: auto 10px 12px;
  z-index: 4;
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  align-items: flex-end;
  justify-content: space-between;
  pointer-events: none;
}

.map-legend,
.map-tools {
  display: flex;
  flex-wrap: wrap;
  gap: 2px 6px;
  align-items: center;
  font-size: var(--font-size-caption);
  color: var(--map-ink);
  pointer-events: auto;
  background: var(--map-surface);
  border: 1px solid var(--map-node-border);
  border-radius: 12px;
  box-shadow: var(--map-node-shadow);
}

.map-legend {
  padding: 9px 10px;
}

.map-legend span {
  display: inline-flex;
  gap: 4px;
  align-items: center;
  white-space: nowrap;
}

.map-legend i {
  width: 7px;
  height: 7px;
  border-radius: 50%;
}

.map-tools {
  gap: 0;
  padding: 2px;
  margin-inline-start: auto;
}

.map-tools button {
  display: inline-flex;
  gap: 4px;
  align-items: center;
  padding: 7px 6px;
  white-space: nowrap;
  cursor: pointer;
  border-radius: 8px;
}

.map-tools button:hover:not(:disabled),
.map-tools button[aria-pressed="true"] {
  color: var(--map-icon);
  background: var(--map-icon-bg);
}

.map-tools button:focus-visible {
  outline: 2px solid var(--map-brand);
  outline-offset: -2px;
}

.map-tools button:disabled {
  cursor: default;
  opacity: 0.45;
}

.map-tools :deep(svg) {
  font-size: 15px;
}
@media (width <= 700px) {
  .map-tools button span {
    display: none;
  }
}
</style>
