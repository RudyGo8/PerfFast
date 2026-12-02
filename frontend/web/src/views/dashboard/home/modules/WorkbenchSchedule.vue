<template>
  <ul v-if="items?.length" class="workbench-list workbench-schedule">
    <li v-for="item in items" :key="item.id">
      <FaSvgIcon :icon="isOverdue(item) ? 'ri:alarm-line' : 'ri:calendar-check-line'" aria-hidden="true" />
      <span class="schedule-copy">
        <strong>{{ item.task_name }}</strong>
        <small v-if="item.phase">{{ item.phase }}</small>
      </span>
      <ElTag size="small" :type="tagType(item)">{{ statusText(item) }}</ElTag>
      <time v-if="item.end_date" :datetime="item.end_date">{{ item.end_date }}</time>
    </li>
  </ul>
  <p v-else class="workbench-empty">
    {{ t(items == null ? "workbench.sourceUnavailable" : "workbench.noSchedule") }}
  </p>
</template>

<script setup lang="ts">
import { useI18n } from "vue-i18n";
import type { WorkbenchScheduleItem } from "@/api/module_perf/dashboard";

defineProps<{ items?: WorkbenchScheduleItem[] | null }>();
const { t } = useI18n();

const today = () => {
  const date = new Date();
  const month = String(date.getMonth() + 1).padStart(2, "0");
  const day = String(date.getDate()).padStart(2, "0");
  return `${date.getFullYear()}-${month}-${day}`;
};
const isOverdue = (item: WorkbenchScheduleItem) =>
  item.status !== "completed" && !!item.end_date && item.end_date < today();
const statusText = (item: WorkbenchScheduleItem) =>
  t(`module_perf.scheduleStatus.${isOverdue(item) ? "overdue" : item.status}`, item.status);
const tagType = (item: WorkbenchScheduleItem) => {
  if (item.status === "completed") return "success";
  if (isOverdue(item)) return "danger";
  return item.status === "in_progress" ? "warning" : "info";
};
</script>

<style scoped>
.schedule-copy {
  display: grid;
  flex: 1;
  gap: 2px;
  min-width: 0;
}

.schedule-copy strong {
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: 14px;
  font-weight: 500;
  white-space: nowrap;
}

.schedule-copy small {
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: 12px;
  color: var(--el-text-color-secondary);
  white-space: nowrap;
}
</style>
