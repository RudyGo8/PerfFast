<template>
  <ElInput
    v-model="draft"
    :data-workflow-pending="draft !== modelValue"
    @change="emit('change', $event)"
  />
</template>

<script setup lang="ts">
const props = withDefaults(defineProps<{ modelValue?: string }>(), { modelValue: "" });
const emit = defineEmits<{ change: [value: string] }>();
const draft = ref(props.modelValue);
watch(
  () => props.modelValue,
  (value) => {
    draft.value = value;
  }
);
</script>
