<template>
  <ol v-if="timeline.length" class="workbench-cycle" :aria-label="t('workbench.cycle')">
    <li
      v-for="stage in timeline"
      :key="stage.code"
      :class="`is-${stage.state}`"
      :aria-current="stage.available !== false && stage.status === 'current' ? 'step' : undefined"
    >
      <span class="cycle-marker" aria-hidden="true">
        <FaSvgIcon v-if="stage.state === 'done'" icon="ri:check-line" />
      </span>
      <strong>{{ t(`workbench.stages.${stage.code}`, stage.name) }}</strong>
      <span class="cycle-status">{{
        t(
          stage.state === "unknown"
            ? "workbench.stageUnknown"
            : `workbench.stageStatus.${stage.state}`
        )
      }}</span>
      <span
        v-if="stage.available && stage.total_count && stage.completed_count != null"
        class="cycle-count"
      >
        {{ stage.completed_count }}/{{ stage.total_count }}
      </span>
      <time v-if="stage.deadline" :datetime="stage.deadline">{{ stage.deadline }}</time>
    </li>
  </ol>
  <p v-else class="workbench-empty">{{ t("workbench.noSchedule") }}</p>
</template>

<script setup lang="ts">
import { computed } from "vue";
import { useI18n } from "vue-i18n";
import type { WorkbenchDetails } from "@/api/module_perf/dashboard";

const props = defineProps<{ stages?: WorkbenchDetails["cycle"] }>();
const { t } = useI18n();
const timeline = computed(() =>
  (props.stages ?? []).map((stage) => ({
    ...stage,
    state: stage.available === false ? "unknown" : stage.overdue ? "overdue" : stage.status,
  }))
);
</script>
