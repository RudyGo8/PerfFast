<template>
  <ElCollapse
    class="gencode-help-collapse overflow-hidden border border-(--el-border-color-lighter) rounded mb-4"
    accordion
  >
    <ElCollapseItem name="rules">
      <template #title>
        <span class="inline-flex gap-1.5 items-center">
          <ElIcon class="shrink-0"><InfoFilled /></ElIcon>
          {{ t("module_generator.gencode.helpTitle") }}
        </span>
      </template>
      <FaTable disable-row-drag empty-height="auto" height="auto" :data="rows" border size="small">
        <ElTableColumn
          prop="parent"
          :label="t('module_generator.gencode.helpParent')"
          min-width="88"
        />
        <ElTableColumn
          prop="sidebar"
          :label="t('module_generator.gencode.helpSidebar')"
          min-width="200"
        />
        <ElTableColumn
          prop="page"
          :label="t('module_generator.gencode.helpPage')"
          min-width="160"
        />
        <ElTableColumn prop="api" :label="t('module_generator.gencode.helpApi')" min-width="160" />
      </FaTable>
      <i18n-t
        keypath="module_generator.gencode.helpFootnote"
        tag="p"
        class="gencode-help-footnote mt-2.5 text-xs leading-relaxed text-(--el-text-color-secondary)"
      >
        <template #pkg><code>module_example</code></template>
        <template #demo><code>demo</code></template>
        <template #demoSub><code>demo/subdir</code></template>
        <template #genDemo><code>gen_demo</code></template>
        <template #perm
          ><code>{{ t("module_generator.gencode.helpPermFormat") }}</code></template
        >
        <template #query><code>query</code></template>
        <template #create><code>create</code></template>
        <template #moduleXxx><code>module_xxx</code></template>
        <template #apiPrefix><code>/xxx</code></template>
      </i18n-t>
    </ElCollapseItem>
  </ElCollapse>
</template>

<script setup lang="ts">
import { InfoFilled } from "@element-plus/icons-vue";

const { t } = useI18n();

defineOptions({ name: "GencodeHelpPanel" });

const rows = [
  {
    parent: t("module_generator.gencode.helpSelected"),
    sidebar: t("module_generator.gencode.helpSelectedSidebar"),
    page: t("module_generator.gencode.helpSelectedPage"),
    api: t("module_generator.gencode.helpApiPath"),
  },
  {
    parent: t("module_generator.gencode.helpUnselected"),
    sidebar: t("module_generator.gencode.helpUnselectedSidebar"),
    page: t("module_generator.gencode.helpUnselectedPage"),
    api: t("module_generator.gencode.helpApiPath"),
  },
];
</script>

<style scoped lang="scss">
.gencode-help-collapse :deep(.el-collapse-item__header) {
  padding: 8px 12px;
  font-size: var(--font-size-data);
  font-weight: var(--font-weight-medium);
  background: var(--el-fill-color-light);
}

.gencode-help-collapse :deep(.el-collapse-item__wrap) {
  border-top: 1px solid var(--el-border-color-lighter);
}

.gencode-help-collapse :deep(.el-collapse-item__content) {
  padding: 10px 12px 12px;
}

.gencode-help-footnote code {
  padding: 0 4px;
  font-size: var(--font-size-caption);
  background: var(--el-fill-color);
  border-radius: 3px;
}
</style>
