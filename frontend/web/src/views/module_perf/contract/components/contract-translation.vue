<template>
  <div v-if="eligible" class="mt-1 whitespace-normal text-left">
    <ElButton
      v-hasPerm="'module_perf:contract:query'"
      link
      type="primary"
      size="small"
      :loading="loading"
      :aria-expanded="expanded"
      @click.stop="toggle"
    >
      {{
        t(
          expanded
            ? "module_perf.contractTarget.hideTranslation"
            : "module_perf.contractTarget.translate"
        )
      }}
    </ElButton>
    <div
      v-if="expanded"
      aria-live="polite"
      class="mt-1 rounded bg-(--el-fill-color-light) p-2 text-(--el-text-color-primary)"
    >
      <div class="text-xs text-(--el-text-color-secondary)">
        {{ t("module_perf.contractTarget.translationNote") }}
      </div>
      <p class="mt-1 text-sm whitespace-pre-wrap wrap-anywhere">{{ translation }}</p>
    </div>
    <div v-else-if="failed" role="status" class="text-xs text-(--el-text-color-secondary)">
      {{ t("module_perf.contractTarget.translationFailed") }}
    </div>
  </div>
</template>

<script setup lang="ts">
import PerfContractAiAPI from "@/api/module_perf/contract-ai";

const props = defineProps<{
  contractId: number;
  source: string;
  targetUuid?: string;
}>();
const { t, locale } = useI18n();
const eligible = computed(() => locale.value === "en" && /\p{Script=Han}/u.test(props.source));
const loading = ref(false);
const failed = ref(false);
const translation = ref("");
const expanded = ref(false);
let revision = 0;
watch(
  () => [props.contractId, props.targetUuid, props.source, locale.value],
  () => {
    revision++;
    loading.value = failed.value = expanded.value = false;
    translation.value = "";
  },
  { flush: "sync" }
);

async function toggle() {
  if (loading.value) return;
  if (expanded.value) {
    expanded.value = false;
    translation.value = "";
    return;
  }
  const current = revision;
  loading.value = true;
  failed.value = false;
  try {
    const response = await PerfContractAiAPI.translate({
      contract_id: props.contractId,
      field: props.targetUuid ? "measure_dimension" : "rejection",
      target_uuid: props.targetUuid,
    });
    if (current !== revision) return;
    const data = response.data.data;
    if (data.source !== props.source.trim()) {
      failed.value = true;
      return;
    }
    translation.value = data.translation;
    expanded.value = true;
  } catch {
    if (current === revision) failed.value = true;
  } finally {
    if (current === revision) loading.value = false;
  }
}
</script>
