<!--
  指标选择弹窗：三大操作卡片点「指标变更 / 指标废弃」时先选目标生效指标（1207 评审原型口径）。
  只列出生效指标；选中后交给页面打开对应的申请弹窗。
-->
<template>
  <FaDialog
    v-model="visible"
    :title="title"
    width="620px"
    form-mode="create"
    :confirm-text="t('module_perf.index.common.nextStep')"
    @cancel="visible = false"
    @confirm="handleConfirm"
  >
    <div class="flex flex-col gap-3">
      <p class="text-xs text-(--el-text-color-secondary)">{{ labels.pickerHint }}</p>
      <ElSelect
        v-model="picked"
        filterable
        remote
        clearable
        :remote-method="search"
        :loading="loading"
        :placeholder="labels.pickerPlaceholder"
        class="w-full"
      >
        <ElOption
          v-for="item in options"
          :key="item.id"
          :label="optionLabel(item)"
          :value="Number(item.id)"
        />
      </ElSelect>
    </div>
  </FaDialog>
</template>

<script setup lang="ts">
defineOptions({ name: "PerfIndexPickerDialog" });

import PerfIndexAPI, { type PerfIndexItem } from "@/api/module_perf/index";
import FaDialog from "@/components/modal/fa-dialog/index.vue";
import { ElMessage, ElOption, ElSelect } from "element-plus";
import { useIndexFieldLabels } from "./index-labels";

const props = withDefaults(defineProps<{ mode?: "update" | "waste" }>(), { mode: "update" });
const emit = defineEmits<{ select: [row: PerfIndexItem] }>();
const visible = defineModel<boolean>({ default: false });

const { t } = useI18n();
const labels = useIndexFieldLabels();
const options = ref<PerfIndexItem[]>([]);
const picked = ref<number>();
const loading = ref(false);
let requestId = 0;

const title = computed(() =>
  props.mode === "waste" ? labels.value.pickerTitleWaste : labels.value.pickerTitleUpdate
);

function optionLabel(item: PerfIndexItem): string {
  const base = `${item.code || "—"} · ${item.name}（v${item.version ?? 1}.0`;
  return props.mode === "waste"
    ? `${base} · ${t("module_perf.index.labels.usageCount")} ${item.usage_count ?? 0}）`
    : `${base}）`;
}

async function load(keyword = "") {
  const current = ++requestId;
  loading.value = true;
  try {
    const res = await PerfIndexAPI.listIndex({
      page_no: 1,
      page_size: 20,
      status: 0,
      keyword: keyword.trim() || undefined,
    });
    if (current !== requestId) return;
    options.value = res.data.data?.items ?? [];
  } catch {
    if (current === requestId) options.value = [];
  } finally {
    if (current === requestId) loading.value = false;
  }
}

function search(keyword: string) {
  void load(keyword);
}

watch(visible, (open) => {
  if (!open) return;
  picked.value = undefined;
  void load();
});

function handleConfirm() {
  const row = options.value.find((item) => Number(item.id) === Number(picked.value));
  if (!row) {
    ElMessage.warning(labels.value.pickerRequired);
    return;
  }
  visible.value = false;
  emit("select", row);
}
</script>
