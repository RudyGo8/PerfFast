<!--
  指标自评（P4）：按指标类别分组的分组表格，行内编辑进度评价 / 完成情况 / 下季度改进计划。
  不渲染原系统的「单项得分 / 加权得分 / 封顶分」三列（看板 §6.3 陷阱 3、§6.4 G7）：
  后端与 targets 表均无这三个字段，原页面也只有表头没有单元格，照抄即列错位。
-->
<template>
  <div class="fa-full-height">
    <ElCard class="fa-card-xs mt-0 shrink-0" shadow="hover">
      <div class="flex flex-wrap items-start justify-between gap-3">
        <div class="min-w-0">
          <div class="flex flex-wrap items-center gap-2">
            <b class="text-base">{{ t("module_perf.selfEvaluation.title") }}</b>
            <ElTag size="small" type="info">{{
              `${PHASE} ${t("module_perf.phase.review")}`
            }}</ElTag>
            <ElTag
              v-if="overallStatus"
              size="small"
              effect="plain"
              :type="statusTagType(overallStatus)"
            >
              {{ t(SELF_EVAL_STATUS_KEYS[overallStatus]) }}
            </ElTag>
          </div>
          <p class="mt-1 mb-0 text-xs text-(--el-text-color-secondary)">
            {{ t("module_perf.selfEvaluation.desc") }}
          </p>
        </div>
        <div class="flex flex-wrap items-center gap-2">
          <ElSelect
            v-model="periodCode"
            style="width: 144px"
            :placeholder="t('module_perf.selfEvaluation.filterPeriod')"
            :loading="optionsLoading"
          >
            <ElOption
              v-for="item in periods"
              :key="item.period_code"
              :label="item.name || item.period_code"
              :value="item.period_code"
            />
          </ElSelect>
          <ElSelect
            v-model="deptId"
            style="width: 208px"
            :placeholder="t('module_perf.selfEvaluation.filterDept')"
            :loading="optionsLoading"
          >
            <ElOption v-for="item in depts" :key="item.id" :label="item.name" :value="item.id" />
          </ElSelect>
          <ElButton :icon="Refresh" :loading="loading" @click="loadData">{{
            t("module_perf.pageState.refresh")
          }}</ElButton>
          <ElButton
            v-if="editable"
            v-hasPerm="'module_perf:review:save'"
            type="primary"
            plain
            :loading="saving"
            :disabled="writableItems.length === 0"
            @click="handleSave"
          >
            {{ t("module_perf.selfEvaluation.saveDraft") }}
          </ElButton>
          <ElButton
            v-if="editable"
            v-hasPerm="'module_perf:review:submit'"
            type="primary"
            :loading="submitting"
            :disabled="writableItems.length === 0"
            @click="handleSubmit"
          >
            {{ t("module_perf.selfEvaluation.submit") }}
          </ElButton>
          <ElButton
            v-if="canLaunch"
            v-hasPerm="'module_perf:review:launch'"
            type="warning"
            :loading="launching"
            @click="handleLaunch"
          >
            {{ t("module_perf.selfEvaluation.launchReview") }}
          </ElButton>
        </div>
      </div>
    </ElCard>

    <ElCard class="fa-table-card">
      <template #header>
        <div class="flex flex-wrap items-center justify-between gap-2">
          <b>{{ data?.dept_name || "—" }} · {{ t("module_perf.selfEvaluation.groupTitle") }}</b>
          <span class="text-xs text-(--el-text-color-secondary)">
            {{ data?.period_code || "—" }} ·
            {{ t("module_perf.selfEvaluation.groupCount", { count: itemCount }) }}
          </span>
        </div>
      </template>

      <ElScrollbar v-loading="loading" class="min-h-0 flex-1 px-3 pb-3">
        <ElAlert v-if="error" type="error" :closable="false" show-icon>
          <template #title>{{ t("module_perf.pageState.errorTitle") }}</template>
          <div class="flex flex-wrap items-center gap-2">
            <span>{{ t("module_perf.pageState.errorDesc") }}</span>
            <ElButton size="small" type="primary" plain @click="loadData">{{
              t("module_perf.pageState.retry")
            }}</ElButton>
          </div>
        </ElAlert>

        <ElAlert
          v-else-if="overallStatus === 'rejected' && rejectReason"
          type="error"
          :closable="false"
          show-icon
          class="mt-1"
        >
          <template #title>{{ t("module_perf.selfEvaluation.rejectReason") }}</template>
          {{ rejectReason }}
        </ElAlert>

        <ElAlert
          v-else-if="data && !editable && itemCount > 0"
          type="info"
          :closable="false"
          show-icon
          class="mt-1"
        >
          <template #title>{{
            t("module_perf.selfEvaluation.readonly", {
              status: t(
                SELF_EVAL_STATUS_KEYS[overallStatus as SelfEvalStatus] ??
                  "module_perf.reviewStatus.draft"
              ),
            })
          }}</template>
        </ElAlert>

        <ElEmpty
          v-if="!loading && !error && itemCount === 0"
          :image-size="80"
          :description="t('module_perf.selfEvaluation.empty')"
        />

        <div v-else class="flex flex-col gap-3 pt-2">
          <div
            v-for="group in groups"
            :key="group.category"
            class="rounded-md border border-(--el-border-color-lighter)"
          >
            <div
              class="flex flex-wrap items-center justify-between gap-2 rounded-t-md bg-(--el-fill-color-light) px-3 py-1.5"
            >
              <span class="text-sm font-medium">{{
                group.category || t("module_perf.selfEvaluation.groupPlaceholder")
              }}</span>
              <span class="text-xs text-(--el-text-color-secondary)"
                >{{ group.items.length }} 项</span
              >
            </div>
            <ElTable :data="group.items" border size="small" class="w-full">
              <ElTableColumn
                v-if="fieldVisible('indexName')"
                prop="index_name"
                :label="t('module_perf.selfEvaluation.col.index')"
                min-width="180"
              />
              <ElTableColumn
                prop="annual_target"
                :label="t('module_perf.selfEvaluation.col.target')"
                min-width="120"
              />
              <ElTableColumn
                :label="t('module_perf.selfEvaluation.col.weight')"
                width="90"
                align="center"
              >
                <template #default="{ row }">{{ formatNumber(row.weight) }}%</template>
              </ElTableColumn>
              <ElTableColumn
                v-if="fieldVisible('itemScore')"
                :label="t('module_perf.selfEvaluation.col.progress')"
                width="150"
              >
                <template #default="{ row }">
                  <ElSelect
                    v-if="editable && rowWritable(row) && fieldEditable('itemScore')"
                    v-model="row.progress_grade"
                    size="small"
                    class="w-full"
                  >
                    <ElOption
                      v-for="opt in PROGRESS_GRADE_OPTIONS"
                      :key="opt.value"
                      :label="`${opt.label}（${opt.range}）`"
                      :value="opt.value"
                    />
                  </ElSelect>
                  <span v-else>{{ progressLabel(row.progress_grade) }}</span>
                </template>
              </ElTableColumn>
              <ElTableColumn
                v-if="fieldVisible('selfEvalDesc')"
                :label="t('module_perf.selfEvaluation.col.completion')"
                min-width="240"
              >
                <template #default="{ row }">
                  <ElInput
                    v-if="editable && rowWritable(row) && fieldEditable('selfEvalDesc')"
                    v-model="row.completion_description"
                    type="textarea"
                    :rows="2"
                    :placeholder="t('module_perf.selfEvaluation.completionPlaceholder')"
                  />
                  <span v-else class="whitespace-pre-wrap">{{
                    row.completion_description || "—"
                  }}</span>
                </template>
              </ElTableColumn>
              <ElTableColumn
                v-if="fieldVisible('selfEvalDesc')"
                :label="t('module_perf.selfEvaluation.col.plan')"
                min-width="240"
              >
                <template #default="{ row }">
                  <ElInput
                    v-if="editable && rowWritable(row) && fieldEditable('selfEvalDesc')"
                    v-model="row.next_quarter_plan"
                    type="textarea"
                    :rows="2"
                    :placeholder="t('module_perf.selfEvaluation.planPlaceholder')"
                  />
                  <span v-else class="whitespace-pre-wrap">{{ row.next_quarter_plan || "—" }}</span>
                </template>
              </ElTableColumn>
            </ElTable>
          </div>
        </div>
      </ElScrollbar>
    </ElCard>
  </div>
</template>

<script setup lang="ts">
import { usePerfFieldPermissions } from "@/api/module_perf/field_perm";
const { loadFieldPermissions, fieldVisible, fieldEditable } =
  usePerfFieldPermissions("self_evaluation");

defineOptions({
  name: "ModulePerfSelfEvaluation",
  inheritAttrs: false,
});

import { Refresh } from "@element-plus/icons-vue";
import { ElMessage } from "element-plus";
import PerfReviewAPI, {
  PERF_REVIEW_API_READY,
  type PerfSelfEvalItem,
  type PerfSelfEvalList,
  type PerfSelfEvalPayload,
  type ProgressGrade,
  type SelfEvalStatus,
} from "@/api/module_perf/review";
import { useReviewOptions } from "../useReviewOptions";

const { t } = useI18n();
const { hasAuth } = useAuth();

const PHASE = "P4";

const SELF_EVAL_STATUS_KEYS: Record<SelfEvalStatus, string> = {
  draft: "module_perf.reviewStatus.draft",
  submitted: "module_perf.reviewStatus.submitted",
  reviewing: "module_perf.reviewStatus.reviewing",
  rejected: "module_perf.reviewStatus.rejected",
  approved: "module_perf.reviewStatus.approved",
  finalized: "module_perf.reviewStatus.finalized",
};

const PROGRESS_GRADE_OPTIONS: Array<{ value: ProgressGrade; label: string; range: string }> = [
  { value: "not_started", label: t("module_perf.progressGrade.not_started"), range: "0%" },
  { value: "planning", label: t("module_perf.progressGrade.planning"), range: "0-25%" },
  { value: "mid_execution", label: t("module_perf.progressGrade.mid_execution"), range: "25-50%" },
  {
    value: "steady_progress",
    label: t("module_perf.progressGrade.steady_progress"),
    range: "50-75%",
  },
  { value: "final_stage", label: t("module_perf.progressGrade.final_stage"), range: "75-100%" },
  { value: "completed", label: t("module_perf.progressGrade.completed"), range: "100%" },
  { value: "exceeded", label: t("module_perf.progressGrade.exceeded"), range: ">100%" },
];
const PROGRESS_LABEL_MAP = new Map(PROGRESS_GRADE_OPTIONS.map((item) => [item.value, item.label]));

const {
  periods,
  depts,
  loading: optionsLoading,
  loadOptions,
  defaultPeriodCode,
} = useReviewOptions();
const periodCode = ref("");
const deptId = ref<number>();
const data = ref<PerfSelfEvalList>();
const groups = computed(() => data.value?.groups ?? []);
const itemCount = computed(() => groups.value.reduce((sum, group) => sum + group.items.length, 0));
/** 受限角色（财务/人力BP）只写本角色指标类型；null 表示不限 */
const indexWriteTypes = computed<string[] | null>(() => data.value?.index_write_types ?? null);
const writableItems = computed(() =>
  groups.value.flatMap((group) => group.items.filter((item) => rowWritable(item)))
);

/** 财务只写财务指标、人力BP 只写团队管理指标；其余类型整行只读 */
function rowWritable(item: PerfSelfEvalItem): boolean {
  return !indexWriteTypes.value || indexWriteTypes.value.includes(item.index_category ?? "");
}
const overallStatus = computed<SelfEvalStatus>(() => data.value?.overall_status ?? "draft");
const rejectReason = computed(
  () =>
    groups.value.flatMap((group) => group.items).find((item) => item.reject_reason)
      ?.reject_reason ?? ""
);

const loading = ref(false);
const error = ref(false);
const saving = ref(false);
const submitting = ref(false);
const launching = ref(false);

/** 只有草稿/被驳回且拥有保存权限时可编辑 */
const editable = computed(
  () =>
    (overallStatus.value === "draft" || overallStatus.value === "rejected") &&
    hasAuth("module_perf:review:save")
);
/** 已提交后由被考核人发起评审 */
const canLaunch = computed(
  () => overallStatus.value === "submitted" && hasAuth("module_perf:review:launch")
);

function statusTagType(status: SelfEvalStatus) {
  return {
    draft: "info",
    submitted: "primary",
    reviewing: "warning",
    rejected: "danger",
    approved: "success",
    finalized: "success",
  }[status] as "info" | "primary" | "warning" | "danger" | "success";
}

function progressLabel(grade?: ProgressGrade) {
  if (!grade) return "—";
  return PROGRESS_LABEL_MAP.get(grade) ?? grade;
}

function formatNumber(value?: number | string | null) {
  const num = Number(value ?? 0);
  return Number.isFinite(num) ? String(Number(num.toFixed(2))) : "0";
}

function buildPayload(): PerfSelfEvalPayload {
  return {
    period_code: periodCode.value,
    dept_id: Number(deptId.value),
    items: writableItems.value.map((item: PerfSelfEvalItem) => ({
      contract_target_id: item.contract_target_id ?? null,
      index_name: item.index_name ?? "",
      progress_grade: fieldEditable("itemScore")
        ? ((item.progress_grade ?? "not_started") as ProgressGrade)
        : undefined,
      completion_description: fieldEditable("selfEvalDesc")
        ? (item.completion_description ?? "")
        : undefined,
      next_quarter_plan: fieldEditable("selfEvalDesc") ? (item.next_quarter_plan ?? "") : undefined,
    })),
  };
}

async function loadData() {
  if (!PERF_REVIEW_API_READY || !periodCode.value || !deptId.value) return;
  loading.value = true;
  error.value = false;
  try {
    const res = await PerfReviewAPI.listSelfEvaluation({
      period_code: periodCode.value,
      dept_id: Number(deptId.value),
    });
    data.value = res.data.data;
    if (!data.value?.dept_id) error.value = true;
  } catch {
    error.value = true;
  } finally {
    loading.value = false;
  }
}

async function handleSave() {
  if (saving.value || writableItems.value.length === 0) return;
  saving.value = true;
  try {
    await PerfReviewAPI.saveSelfEvaluation(buildPayload());
    ElMessage.success(t("module_perf.selfEvaluation.saveSuccess"));
    await loadData();
  } finally {
    saving.value = false;
  }
}

async function handleSubmit() {
  if (submitting.value || writableItems.value.length === 0) return;
  try {
    await confirmAction(t("module_perf.selfEvaluation.submitConfirm"));
  } catch {
    return;
  }
  submitting.value = true;
  try {
    const res = await PerfReviewAPI.submitSelfEvaluation(buildPayload());
    ElMessage.success(
      t("module_perf.selfEvaluation.submitSuccess", { count: res.data.data?.submitted_count ?? 0 })
    );
    await loadData();
  } finally {
    submitting.value = false;
  }
}

async function handleLaunch() {
  if (launching.value) return;
  try {
    await confirmAction(t("module_perf.selfEvaluation.launchConfirm"));
  } catch {
    return;
  }
  launching.value = true;
  try {
    await PerfReviewAPI.launchReview(buildPayload());
    ElMessage.success(t("module_perf.selfEvaluation.launchSuccess"));
    await loadData();
  } finally {
    launching.value = false;
  }
}

onMounted(async () => {
  await loadFieldPermissions();
  await loadOptions();
  periodCode.value = defaultPeriodCode();
  deptId.value = depts.value[0]?.id;
  await loadData();
});

watch([periodCode, deptId], () => void loadData());
</script>
