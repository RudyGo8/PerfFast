<template>
  <div class="flex flex-col h-full">
    <div
      class="flex items-center justify-between px-4 py-3 font-semibold border-b border-(--el-border-color-lighter)"
    >
      <span>{{ t("module_task.workflow.edge.configTitle") }}</span>
      <ElButton type="text" class="p-1" @click="handleClose">
        <ElIcon><Close /></ElIcon>
      </ElButton>
    </div>

    <ElScrollbar class="flex-1" view-class="p-4">
      <div
        class="mb-3 flex items-center gap-2 rounded-lg border border-(--el-border-color-lighter) bg-(--el-fill-color-light) px-3 py-2 text-xs text-(--el-text-color-regular)"
      >
        <ElIcon :size="14" :color="edgeColor"><Share /></ElIcon>
        <span class="min-w-0 truncate">{{ sourceLabel }} → {{ targetLabel }}</span>
      </div>

      <FaForm
        v-model="formData"
        :items="edgeFormItems"
        label-width="80px"
        size="small"
        label-position="right"
        :span="24"
        :gutter="12"
        :show-reset="false"
        :show-submit="false"
        class="panel-art-form"
      >
        <template #color>
          <ElColorPicker v-model="formData.color" />
        </template>
      </FaForm>

      <div
        class="mt-3 rounded-lg border border-dashed border-(--el-border-color) bg-(--el-fill-color-lighter) px-3 py-2 text-xs text-(--el-text-color-secondary)"
      >
        {{ t("module_task.workflow.edge.tip1") }}
        {{ t("module_task.workflow.edge.tip2") }}
      </div>

      <div
        class="flex gap-2 pt-4 border-t border-(--el-border-color-lighter) [&_.el-button]:flex-1"
      >
        <ElButton type="primary" size="small" @click="handleSave">{{ t("common.save") }}</ElButton>
        <ElButton type="danger" size="small" @click="handleDelete">{{
          t("module_task.workflow.edge.delete")
        }}</ElButton>
      </div>
    </ElScrollbar>
  </div>
</template>

<script setup lang="ts">
import { Close, Share } from "@element-plus/icons-vue";
import FaForm from "@/components/forms/fa-form/index.vue";

const { t } = useI18n();

interface Props {
  edge?: Record<string, any>;
}

const props = withDefaults(defineProps<Props>(), {
  edge: () => ({}),
});

const emit = defineEmits(["close", "save", "delete"]);

const formData = ref({
  transfer_mode: (props.edge?.data?.transfer_mode as string) || "stream",
  multipart_part_size: (props.edge?.data?.multipart_part_size as number) ?? 50,
  multipart_concurrency: (props.edge?.data?.multipart_concurrency as number) ?? 6,
  enabled: props.edge?.data?.enabled !== false,
  color: props.edge?.style?.stroke || "var(--vi-brand-teal)",
  animated: props.edge?.animated !== false,
});

const edgeColor = computed(() => formData.value.color);

const sourceLabel = computed(
  () => props.edge?.data?.source_label || t("module_task.workflow.label.sourceNode")
);
const targetLabel = computed(
  () => props.edge?.data?.target_label || t("module_task.workflow.label.targetNode")
);

const edgeFormItems = computed(() => [
  {
    label: t("module_task.workflow.edge.enable"),
    key: "enabled",
    type: "switch",
    span: 24,
    props: {
      activeText: t("module_task.workflow.status.enabled"),
      inactiveText: t("module_task.workflow.status.inactive"),
      activeValue: true,
      inactiveValue: false,
    },
  },
  {
    label: t("module_task.workflow.label.transferMode"),
    key: "transfer_mode",
    type: "radiogroup",
    span: 24,
    props: {
      options: [
        { label: t("module_task.workflow.mode.stream"), value: "stream" },
        { label: t("module_task.workflow.mode.multipart"), value: "multipart" },
      ],
    },
  },
  {
    label: t("module_task.workflow.edge.partSize"),
    key: "multipart_part_size",
    type: "number",
    span: 24,
    hidden: formData.value.transfer_mode !== "multipart",
    props: {
      min: 5,
      max: 5000,
      step: 1,
      placeholder: t("module_task.workflow.edge.partSizePlaceholder"),
    },
  },
  {
    label: t("module_task.workflow.edge.concurrency"),
    key: "multipart_concurrency",
    type: "number",
    span: 24,
    hidden: formData.value.transfer_mode !== "multipart",
    props: {
      min: 1,
      max: 64,
      step: 1,
      placeholder: t("module_task.workflow.edge.concurrencyPlaceholder"),
    },
  },
  {
    label: t("module_task.workflow.edge.color"),
    key: "color",
    type: "input",
    span: 24,
    placeholder: "",
  },
  {
    label: t("module_task.workflow.edge.animate"),
    key: "animated",
    type: "switch",
    span: 24,
  },
]);

watch(
  () => props.edge,
  (newEdge) => {
    if (newEdge) {
      formData.value = {
        transfer_mode: (newEdge.data?.transfer_mode as string) || "stream",
        multipart_part_size: (newEdge.data?.multipart_part_size as number) ?? 50,
        multipart_concurrency: (newEdge.data?.multipart_concurrency as number) ?? 6,
        enabled: newEdge.data?.enabled !== false,
        color: newEdge.style?.stroke || "var(--vi-brand-teal)",
        animated: newEdge.animated !== false,
      };
    }
  },
  { deep: true }
);

function handleClose() {
  emit("close");
}

function handleSave() {
  emit("save", {
    animated: formData.value.animated,
    style: { stroke: formData.value.color },
    data: {
      enabled: formData.value.enabled,
      transfer_mode: formData.value.transfer_mode,
      multipart_part_size:
        formData.value.transfer_mode === "multipart"
          ? formData.value.multipart_part_size
          : undefined,
      multipart_concurrency:
        formData.value.transfer_mode === "multipart"
          ? formData.value.multipart_concurrency
          : undefined,
    },
  });
}

function handleDelete() {
  emit("delete");
}
</script>

<style scoped lang="scss">
.panel-art-form :deep(.el-row > .el-col:last-child) {
  display: none;
}

.panel-art-form :deep(.el-form-item__content) {
  max-width: 100%;
}

.panel-art-form :deep(section) {
  padding: 0;
}
</style>
