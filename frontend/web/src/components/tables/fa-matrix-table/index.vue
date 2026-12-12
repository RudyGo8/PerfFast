<!-- 保留原生表格语义，支持多级表头、合并单元格、行内编辑和汇总行。 -->
<template>
  <table class="fa-matrix-table" :class="{ 'is-grid': grid }">
    <slot />
  </table>
</template>
<script setup lang="ts">
defineOptions({ name: "FaMatrixTable" });
defineProps<{ grid?: boolean }>();
</script>
<style scoped>
.fa-matrix-table {
  width: 100%;
  font-size: var(--font-size-data);
  line-height: var(--line-height-data);
  border-spacing: 0;
  border-collapse: collapse;
}

.fa-matrix-table.is-grid {
  border-collapse: separate;
}

.fa-matrix-table :deep(> :is(thead, tbody, tfoot) > tr > :is(th, td)) {
  padding: 10px;
  vertical-align: middle;
  border-bottom: 1px solid var(--el-border-color-lighter);
}

.fa-matrix-table.is-grid :deep(> :is(thead, tbody, tfoot) > tr > :is(th, td)) {
  padding: 8px 10px;
  white-space: nowrap;
  border-right: 1px solid var(--el-border-color-lighter);
}

.fa-matrix-table :deep(> thead > tr > th) {
  font-weight: var(--font-weight-semibold);
  color: var(--el-text-color-secondary);
  text-align: start;
  white-space: nowrap;
  background: var(--el-fill-color-light);
}

.fa-matrix-table:not(.is-grid) :deep(> tbody > tr:hover > td) {
  background: var(--el-fill-color-lighter);
}
</style>
