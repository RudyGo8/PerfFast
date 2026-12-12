<!--
  同步战略指标至经营合约（P4 1211 文档）：选择目标合约周期（26H1 / 26H2）→ 实时预览 → 幂等同步。
  H1 抽取二级策略的 Q2 目标，H2 抽取年度目标；Q2 目标为空时阻断提交并列出明细。
-->
<template>
  <FaDialog
    v-model="visible"
    :title="label('syncTitle')"
    width="960px"
    :close-on-click-modal="false"
  >
    <div class="sync-panel">
      <section class="sync-step">
        <div class="sync-step__title">{{ label("syncStepPeriod") }}</div>
        <ElRadioGroup v-if="periods.length" v-model="periodCode" @change="loadPreview">
          <ElRadioButton v-for="item in periods" :key="item.period_code" :value="item.period_code">
            {{ item.period_code }} ·
            {{ item.half === "H1" ? label("syncHalfH1") : label("syncHalfH2") }}
          </ElRadioButton>
        </ElRadioGroup>
        <ElEmpty
          v-else-if="!periodsLoading"
          :image-size="60"
          :description="label('syncNoPeriod')"
        />
      </section>

      <section class="sync-step">
        <div class="sync-step__title">{{ label("syncStepPreview") }}</div>
        <template v-if="preview">
          <div class="sync-summary">
            <span>{{ label("syncTotal", { count: preview.total }) }}</span>
            <span>{{ label("syncDeptCount", { count: preview.dept_count }) }}</span>
            <span>{{ label("syncCreated", { count: preview.created }) }}</span>
            <span>{{ label("syncUpdated", { count: preview.updated }) }}</span>
            <span v-if="preview.skipped">{{
              label("syncSkipped", { count: preview.skipped })
            }}</span>
          </div>
          <ElAlert
            v-if="preview.blocked"
            type="error"
            :title="label('syncBlocked', { count: preview.blocked })"
            :closable="false"
            show-icon
          />
          <FaTable
            disable-row-drag
            height="auto"
            empty-height="auto"
            :data="preview.items"
            max-height="360"
          >
            <ElTableColumn
              prop="code"
              :label="label('colL2Code')"
              width="110"
              show-overflow-tooltip
            />
            <ElTableColumn
              prop="indicator_code"
              :label="label('colIndicator')"
              width="90"
              show-overflow-tooltip
            />
            <ElTableColumn
              prop="name"
              :label="label('colL2Name')"
              min-width="160"
              show-overflow-tooltip
            />
            <ElTableColumn
              prop="dept_name"
              :label="label('colDept')"
              width="110"
              show-overflow-tooltip
            />
            <ElTableColumn
              prop="target_value"
              :label="label('syncColTarget')"
              min-width="160"
              show-overflow-tooltip
            />
            <ElTableColumn :label="label('syncColRule')" width="130">
              <template #default>
                <ElTag size="small" effect="plain">{{ ruleLabel }}</ElTag>
              </template>
            </ElTableColumn>
            <ElTableColumn :label="label('syncColAction')" width="90">
              <template #default="{ row }">
                <FaInfoTip v-if="row.message" :content="row.message" placement="top">
                  <ElTag size="small" :type="actionTag(row.action)" effect="light">
                    {{ actionLabel(row.action) }}
                  </ElTag>
                </FaInfoTip>
                <ElTag v-else size="small" :type="actionTag(row.action)" effect="light">
                  {{ actionLabel(row.action) }}
                </ElTag>
              </template>
            </ElTableColumn>
          </FaTable>
        </template>
      </section>
    </div>

    <template #footer>
      <ElButton @click="visible = false">{{ t("common.cancel") }}</ElButton>
      <ElButton
        type="primary"
        :loading="saving"
        :disabled="previewLoading || !preview || preview.blocked > 0 || preview.total === 0"
        @click="commit"
      >
        {{ label("syncConfirm") }}
      </ElButton>
    </template>
  </FaDialog>
</template>

<script setup lang="ts">
import FaTable from "@/components/tables/fa-table/index.vue";
import { ElMessage } from "element-plus";
import PerfStrategyAPI, {
  type StrategySyncItem,
  type StrategySyncPeriodOption,
  type StrategySyncPreview,
} from "@/api/module_perf/strategy";
import FaDialog from "@/components/modal/fa-dialog/index.vue";

defineOptions({ name: "PerfStrategySyncDialog" });

const props = defineProps<{ modelValue: boolean; year: number | null }>();
const emit = defineEmits<{ "update:modelValue": [value: boolean]; synced: [] }>();

const ACTION_TAGS = {
  create: "success",
  update: "primary",
  skip: "info",
  blocked: "danger",
} as const;

const { t } = useI18n();
const label = (key: string, params?: Record<string, unknown>) =>
  t(`module_perf.strategy.management.${key}`, params ?? {});

const visible = computed({
  get: () => props.modelValue,
  set: (value: boolean) => emit("update:modelValue", value),
});
const periods = ref<StrategySyncPeriodOption[]>([]);
const periodsLoading = ref(false);
const periodCode = ref("");
const preview = ref<StrategySyncPreview>();
const previewLoading = ref(false);
const saving = ref(false);

const ruleLabel = computed(() =>
  label(preview.value?.rule === "q2_target" ? "syncRuleQ2" : "syncRuleAnnual")
);

function actionTag(action: StrategySyncItem["action"]) {
  return ACTION_TAGS[action];
}

function actionLabel(action: StrategySyncItem["action"]) {
  return label(`syncAction${action[0]!.toUpperCase()}${action.slice(1)}`);
}

async function loadPeriods() {
  if (!props.year) return;
  periodsLoading.value = true;
  try {
    const res = await PerfStrategyAPI.getSyncPeriods(props.year);
    periods.value = res.data.data;
    periodCode.value = periods.value[0]?.period_code ?? "";
  } finally {
    periodsLoading.value = false;
  }
}

/** 切换周期后实时刷新汇总与明细；失败时清空预览，错误由请求拦截器提示 */
async function loadPreview() {
  preview.value = undefined;
  if (!props.year || !periodCode.value) return;
  previewLoading.value = true;
  try {
    const res = await PerfStrategyAPI.previewSyncContracts(props.year, periodCode.value);
    preview.value = res.data.data;
  } catch {
    preview.value = undefined;
  } finally {
    previewLoading.value = false;
  }
}

watch(visible, async (open) => {
  if (!open) return;
  preview.value = undefined;
  await loadPeriods();
  await loadPreview();
});

async function commit() {
  if (!props.year || !periodCode.value) return;
  saving.value = true;
  try {
    const res = await PerfStrategyAPI.syncContracts({
      year: props.year,
      period_code: periodCode.value,
    });
    const data = res.data.data;
    ElMessage.success(
      label("syncSuccess", { created: data.created, updated: data.updated, skipped: data.skipped })
    );
    visible.value = false;
    emit("synced");
  } finally {
    saving.value = false;
  }
}
</script>

<style scoped>
.sync-panel {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.sync-step {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.sync-step__title {
  font-size: var(--font-size-body);
  font-weight: var(--font-weight-semibold);
}

.sync-summary {
  display: flex;
  flex-wrap: wrap;
  gap: 16px;
  font-size: var(--font-size-data);
  color: var(--el-text-color-regular);
}
</style>
