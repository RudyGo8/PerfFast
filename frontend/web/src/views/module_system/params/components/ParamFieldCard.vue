<template>
  <FaCard
    as="div"
    compact
    class="flex flex-wrap items-start gap-(--fa-card-gap)"
    :class="{ 'is-modified': modified }"
  >
    <div
      class="param-field-label w-28 shrink-0 text-sm font-medium leading-9 text-right text-(--el-text-color-regular)"
    >
      {{ label }}
      <ElTag v-if="modified" size="small" type="warning" class="ml-0.5">{{
        t("module_system.params.field.modified")
      }}</ElTag>
    </div>
    <div class="param-field-control flex-1 min-w-0">
      <slot />
    </div>
    <div class="param-field-actions shrink-0 flex flex-col gap-2">
      <ElButton text size="small" :disabled="!modified" @click="$emit('save')">
        <FaSvgIcon icon="ri:save-line" class="mr-0.5" />
        {{ t("common.save") }}
      </ElButton>
    </div>
  </FaCard>
</template>

<script setup lang="ts">
defineOptions({ name: "ParamFieldCard" });

const { t } = useI18n();

interface Props {
  label: string;
  modified: boolean;
}

defineProps<Props>();

interface Emits {
  (e: "save"): void;
}

defineEmits<Emits>();
</script>

<style scoped>
.fa-card.is-modified {
  --fa-card-surface-border: var(--el-color-primary);
}
</style>
