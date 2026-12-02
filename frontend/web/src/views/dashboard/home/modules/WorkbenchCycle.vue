<template>
  <ol v-if="stages?.length" class="workbench-cycle" :aria-label="t('workbench.cycle')">
    <li
      v-for="stage in stages"
      :key="stage.code"
      :class="`is-${stage.status}`"
      :aria-current="stage.status === 'current' ? 'step' : undefined"
    >
      <span class="cycle-marker">
        <FaSvgIcon v-if="stage.status === 'done'" icon="ri:check-line" />
      </span>
      <strong>{{ t(`workbench.stages.${stage.code}`, stage.name) }}</strong>
      <span class="cycle-status">{{
        t(
          stage.available === false
            ? "workbench.stageUnknown"
            : `workbench.stageStatus.${stage.status}`
        )
      }}</span>
      <time v-if="stage.deadline" :datetime="stage.deadline">{{ stage.deadline }}</time>
    </li>
  </ol>
  <p v-else class="workbench-empty">{{ t("workbench.noSchedule") }}</p>
</template>

<script setup lang="ts">
import { useI18n } from "vue-i18n";
import type { WorkbenchDetails } from "@/api/module_perf/dashboard";

defineProps<{ stages?: WorkbenchDetails["cycle"] }>();
const { t } = useI18n();
</script>
