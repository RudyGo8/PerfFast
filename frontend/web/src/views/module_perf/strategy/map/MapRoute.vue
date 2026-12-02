<template>
  <path class="map-route" :class="{ 'is-path': active }" :d="path" />
  <path v-if="active" class="map-route-signal" :d="path" />
</template>

<script setup lang="ts">
import { computed } from "vue";

const props = defineProps<{
  sourceX: number;
  sourceY: number;
  targetX: number;
  targetY: number;
  active: boolean;
}>();
const path = computed(() => {
  const { sourceX, sourceY, targetX, targetY } = props;
  const dx = targetX - sourceX;
  const dy = targetY - sourceY;
  const bend = Math.min(20, Math.hypot(dx, dy) * 0.12);
  const direction = Math.atan2(dy, dx);
  const middleX = (sourceX + targetX) / 2 - Math.sin(direction) * bend;
  const middleY = (sourceY + targetY) / 2 + Math.cos(direction) * bend;
  return `M ${sourceX} ${sourceY} Q ${middleX} ${middleY} ${targetX} ${targetY}`;
});
</script>

<style scoped>
.map-route,
.map-route-signal {
  pointer-events: none;
  fill: none;
  stroke-linecap: round;
}

.map-route {
  opacity: 0.72;
  stroke: var(--map-edge);
  stroke-width: 1.3;
}

.map-route.is-path {
  opacity: 1;
  filter: drop-shadow(0 1px 3px var(--map-path-glow));
  stroke: var(--map-brand);
  stroke-width: 2.1;
}

.map-route-signal {
  stroke: #ffd58a;
  stroke-width: 2.3;
  stroke-dasharray: 9 44;
  animation: map-route-flow 1.8s linear infinite;
}
@keyframes map-route-flow {
  to {
    stroke-dashoffset: -53;
  }
}
@media (prefers-reduced-motion: reduce) {
  .map-route-signal {
    display: none;
    animation: none;
  }
}
</style>
