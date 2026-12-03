<!--
  绩效汇总（P5）：多级表头宽表 + PBC 分档 + 计算链。
  两套尺度并存（方案 §7.7）：0-100 分列保留 2 位小数，1.0~1.15 系数列保留 4 位小数；
  计算链 ①~⑤ 由后端重算，前端只读，校准只提交四类调整值与原因。
-->
<template>
  <div class="fa-full-height">
    <ElCard class="fa-card-xs mt-0 shrink-0" shadow="hover">
      <div class="flex flex-wrap items-center justify-between gap-3">
        <div class="min-w-0">
          <div class="flex items-center gap-2">
            <b class="text-base">{{ t("module_perf.perfSummary.title") }}</b>
            <ElTag size="small" type="info">{{ `P5 ${t("module_perf.phase.summary")}` }}</ElTag>
          </div>
          <p class="mt-1 mb-0 text-xs text-(--el-text-color-secondary)">
            {{ t("module_perf.perfSummary.desc") }}
          </p>
        </div>
        <div class="flex flex-wrap items-center gap-2">
          <ElSelect
            v-model="periodCode"
            style="width: 144px"
            :placeholder="t('module_perf.perfSummary.filterPeriod')"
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
            v-model="orgType"
            style="width: 160px"
            :placeholder="t('module_perf.perfSummary.filterDeptType')"
          >
            <ElOption
              v-for="item in ORG_TYPE_OPTIONS"
              :key="item.value"
              :label="item.label"
              :value="item.value"
            />
          </ElSelect>
          <ElButton :icon="Refresh" :loading="loading" @click="loadAll">{{
            t("module_perf.pageState.refresh")
          }}</ElButton>
          <ElButton
            v-hasPerm="'module_perf:review:recalculate'"
            plain
            type="primary"
            :loading="recalculating"
            @click="handleRecalculate"
          >
            {{ t("module_perf.perfSummary.recalculate") }}
          </ElButton>
          <ElButton
            v-hasPerm="'module_perf:review:archive'"
            type="danger"
            plain
            :loading="archiving"
            @click="archiveVisible = true"
          >
            {{ t("module_perf.perfSummary.archive") }}
          </ElButton>
        </div>
      </div>
    </ElCard>

    <div class="mt-3 grid grid-cols-2 gap-3 md:grid-cols-5">
      <ElCard class="fa-card-xs mt-0" shadow="never">
        <div class="text-xs text-(--el-text-color-secondary)">
          {{ t("module_perf.perfSummary.total") }}
        </div>
        <div class="mt-1 text-2xl font-bold">{{ stats?.total_count ?? 0 }}</div>
      </ElCard>
      <ElCard v-for="item in pbcCards" :key="item.grade" class="fa-card-xs mt-0" shadow="never">
        <div class="flex items-center justify-between">
          <ElTag :type="pbcTagType(item.grade)" effect="dark" size="small">{{ item.grade }}</ElTag>
          <span class="text-xs text-(--el-text-color-secondary)"
            >{{ formatNumber(item.percent) }}%</span
          >
        </div>
        <div class="mt-1 text-2xl font-bold">{{ item.count }}</div>
      </ElCard>
    </div>

    <ElCard class="fa-table-card mt-3">
      <template #header>
        <div class="flex flex-wrap items-center justify-between gap-2">
          <b>{{ t("module_perf.perfSummary.tableTitle") }}</b>
          <span class="text-xs text-(--el-text-color-secondary)">{{
            t("module_perf.perfSummary.tableHint")
          }}</span>
        </div>
      </template>
      <ElScrollbar v-loading="loading" class="min-h-0 flex-1 px-3 pb-3">
        <ElAlert v-if="error" type="error" :closable="false" show-icon>
          <template #title>{{ t("module_perf.pageState.errorTitle") }}</template>
          <ElButton size="small" type="primary" plain class="mt-2" @click="loadAll">{{
            t("module_perf.pageState.retry")
          }}</ElButton>
        </ElAlert>
        <ElEmpty
          v-else-if="!loading && list.length === 0"
          :image-size="80"
          :description="t('module_perf.perfSummary.empty')"
        />
        <ElTable v-else :data="list" border size="small" class="w-full">
          <ElTableColumn :label="t('module_perf.perfSummary.groupBase')" align="center">
            <ElTableColumn
              prop="dept_name"
              v-if="fieldVisible('deptName')"
              :label="t('module_perf.perfSummary.col.dept')"
              min-width="150"
              fixed="left"
            />
            <ElTableColumn
              prop="head_name"
              v-if="fieldVisible('deptHead')"
              :label="t('module_perf.perfSummary.col.assessee')"
              width="100"
            />
            <ElTableColumn
              prop="org_type"
              :label="t('module_perf.perfSummary.col.deptType')"
              width="110"
            />
          </ElTableColumn>

          <ElTableColumn :label="t('module_perf.perfSummary.groupScore')" align="center">
            <ElTableColumn
              :label="t('module_perf.perfSummary.col.contractScore')"
              width="120"
              align="right"
            >
              <template #default="{ row }">{{ scoreCell(row, row.contract_final_score) }}</template>
            </ElTableColumn>
            <ElTableColumn
              :label="t('module_perf.perfSummary.col.goalScore')"
              width="100"
              align="right"
            >
              <template #default="{ row }">{{ scoreCell(row, row.goal_score) }}</template>
            </ElTableColumn>
            <ElTableColumn
              :label="t('module_perf.perfSummary.col.teamScore')"
              width="100"
              align="right"
            >
              <template #default="{ row }">{{ scoreCell(row, row.team_score) }}</template>
            </ElTableColumn>
            <ElTableColumn
              :label="t('module_perf.perfSummary.col.aiScore')"
              width="100"
              align="right"
            >
              <template #default="{ row }">{{ scoreCell(row, row.ai_score) }}</template>
            </ElTableColumn>
          </ElTableColumn>

          <ElTableColumn :label="t('module_perf.perfSummary.groupChain')" align="center">
            <ElTableColumn
              v-if="fieldVisible('compositeScore')"
              :label="t('module_perf.perfSummary.col.comprehensive')"
              width="110"
              align="right"
            >
              <template #default="{ row }"
                ><b>{{ scoreCell(row, row.comprehensive_score) }}</b></template
              >
            </ElTableColumn>
            <ElTableColumn
              :label="t('module_perf.perfSummary.col.leveling')"
              width="120"
              align="right"
            >
              <template #default="{ row }">{{ coefCell(row, row.performance_leveling) }}</template>
            </ElTableColumn>
            <ElTableColumn
              :label="t('module_perf.perfSummary.col.accelerated')"
              width="110"
              align="right"
            >
              <template #default="{ row }">{{ coefCell(row, row.accelerated_score) }}</template>
            </ElTableColumn>
            <ElTableColumn
              :label="t('module_perf.perfSummary.col.emtAdjust')"
              width="100"
              align="right"
            >
              <template #default="{ row }"
                ><span :class="signedClass(row.emt_adjust)">{{
                  signedCell(row, row.emt_adjust)
                }}</span></template
              >
            </ElTableColumn>
            <ElTableColumn
              :label="t('module_perf.perfSummary.col.teamAdjust')"
              width="100"
              align="right"
            >
              <template #default="{ row }"
                ><span :class="signedClass(row.team_adjust)">{{
                  signedCell(row, row.team_adjust)
                }}</span></template
              >
            </ElTableColumn>
            <ElTableColumn
              :label="t('module_perf.perfSummary.col.aiAdjust')"
              width="100"
              align="right"
            >
              <template #default="{ row }"
                ><span :class="signedClass(row.ai_adjust)">{{
                  signedCell(row, row.ai_adjust)
                }}</span></template
              >
            </ElTableColumn>
            <ElTableColumn
              :label="t('module_perf.perfSummary.col.cooCapped')"
              width="130"
              align="right"
            >
              <template #default="{ row }">{{ coefCell(row, row.coo_capped_score) }}</template>
            </ElTableColumn>
            <ElTableColumn
              :label="t('module_perf.perfSummary.col.ceoAdjust')"
              width="100"
              align="right"
            >
              <template #default="{ row }"
                ><span :class="signedClass(row.ceo_adjust)">{{
                  signedCell(row, row.ceo_adjust)
                }}</span></template
              >
            </ElTableColumn>
          </ElTableColumn>

          <ElTableColumn :label="t('module_perf.perfSummary.groupGrade')" align="center">
            <ElTableColumn
              v-if="fieldVisible('finalScore')"
              :label="t('module_perf.perfSummary.col.final')"
              width="130"
              align="right"
            >
              <template #default="{ row }"
                ><b class="text-(--el-color-primary)">{{
                  coefCell(row, row.final_score)
                }}</b></template
              >
            </ElTableColumn>
            <ElTableColumn
              v-if="fieldVisible('finalScore')"
              :label="t('module_perf.perfSummary.col.pbc')"
              width="80"
              align="center"
            >
              <template #default="{ row }">
                <ElTag
                  v-if="row.pbc_grade"
                  :type="pbcTagType(row.pbc_grade)"
                  size="small"
                  effect="dark"
                  >{{ row.pbc_grade }}</ElTag
                >
                <span v-else>—</span>
              </template>
            </ElTableColumn>
            <ElTableColumn
              v-if="fieldVisible('ranking')"
              :label="t('module_perf.perfSummary.col.rank')"
              width="70"
              align="center"
            >
              <template #default="{ row }">{{ row.rank ?? "—" }}</template>
            </ElTableColumn>
          </ElTableColumn>

          <ElTableColumn
            v-if="fieldVisible('specialNote')"
            :label="t('module_perf.perfSummary.col.note')"
            min-width="160"
            show-overflow-tooltip
          >
            <template #default="{ row }">{{ row.special_note || "—" }}</template>
          </ElTableColumn>
          <ElTableColumn
            :label="t('module_perf.perfSummary.col.status')"
            width="100"
            align="center"
          >
            <template #default="{ row }">
              <ElTag :type="statusTagType(row.status)" size="small" effect="plain">{{
                t(STATUS_KEYS[row.status as string] ?? "module_perf.perfSummary.status.calculating")
              }}</ElTag>
            </template>
          </ElTableColumn>
          <ElTableColumn
            :label="t('module_perf.perfSummary.col.action')"
            width="90"
            fixed="right"
            align="center"
          >
            <template #default="{ row }">
              <ElButton
                v-hasPerm="'module_perf:review:calibrate'"
                link
                type="primary"
                :disabled="
                  row.archived ||
                  row.evaluated === false ||
                  !fieldEditable('finalScore') ||
                  !fieldEditable('specialNote')
                "
                @click="openCalibrate(row)"
              >
                {{ t("module_perf.perfSummary.calibrate") }}
              </ElButton>
            </template>
          </ElTableColumn>
        </ElTable>
      </ElScrollbar>
    </ElCard>

    <ElDialog v-model="archiveVisible" :title="t('module_perf.perfSummary.archive')" width="460px">
      <div class="text-sm text-(--el-text-color-secondary)">
        {{ t("module_perf.perfSummary.archiveConfirm", { period: periodCode }) }}
      </div>
      <template #footer>
        <ElButton @click="archiveVisible = false">{{ t("common.cancel") }}</ElButton>
        <ElButton type="danger" :loading="archiving" @click="handleArchive">{{
          t("module_perf.perfSummary.confirmArchive")
        }}</ElButton>
      </template>
    </ElDialog>

    <ElDialog
      v-model="calibrateVisible"
      :title="`${t('module_perf.perfSummary.calibrate')} — ${calibrateItem?.dept_name ?? ''}`"
      width="720px"
    >
      <div class="max-h-[65vh] space-y-3 overflow-y-auto pr-1">
        <div
          v-for="field in CALIBRATE_FIELDS"
          :key="field.key"
          class="grid grid-cols-1 items-center gap-2 md:grid-cols-[140px_140px_1fr]"
        >
          <span class="text-sm">{{ t(field.labelKey) }}</span>
          <ElInputNumber
            v-model="calibrateForm[field.key]"
            :step="0.01"
            :precision="2"
            size="small"
            controls-position="right"
            class="w-full"
          />
          <ElInput
            v-model="calibrateForm[field.reasonKey]"
            size="small"
            :placeholder="t('module_perf.perfSummary.reasonPlaceholder')"
          />
        </div>
        <div>
          <div class="mb-1 text-sm">{{ t("module_perf.perfSummary.specialNote") }}</div>
          <ElInput v-model="calibrateForm.special_note" type="textarea" :rows="3" />
        </div>
        <div
          class="rounded-md bg-(--el-fill-color-lighter) p-3 text-xs text-(--el-text-color-secondary)"
        >
          {{ t("module_perf.perfSummary.calibrateHint") }}
        </div>
      </div>
      <template #footer>
        <ElButton @click="calibrateVisible = false">{{ t("common.cancel") }}</ElButton>
        <ElButton type="primary" :loading="calibrating" @click="handleCalibrate">{{
          t("module_perf.perfSummary.saveCalibrate")
        }}</ElButton>
      </template>
    </ElDialog>
  </div>
</template>

<script setup lang="ts">
import { usePerfFieldPermissions } from "@/api/module_perf/field_perm";
const { loadFieldPermissions, fieldVisible, fieldEditable } =
  usePerfFieldPermissions("perf_summary");

defineOptions({
  name: "ModulePerfPerfSummary",
  inheritAttrs: false,
});

import { Refresh } from "@element-plus/icons-vue";
import { ElMessage } from "element-plus";
import PerfReviewAPI, {
  type PbcGrade,
  type PerfSummaryItem,
  type PerfSummaryStats,
} from "@/api/module_perf/review";
import { useReviewOptions } from "../useReviewOptions";

const { t } = useI18n();
const { periods, loading: optionsLoading, loadOptions, defaultPeriodCode } = useReviewOptions();

const ORG_TYPE_OPTIONS = [
  { value: "all", label: t("module_perf.perfSummary.filterAllOrg") },
  { value: "经营体", label: t("module_perf.crossReview.tab.business") },
  { value: "一级部门", label: t("module_perf.crossReview.tab.firstLevel") },
  { value: "特殊二级部门", label: t("module_perf.crossReview.tab.specialSecond") },
];

const STATUS_KEYS: Record<string, string> = {
  calculating: "module_perf.perfSummary.status.calculating",
  calibrated: "module_perf.perfSummary.status.calibrated",
  archived: "module_perf.perfSummary.status.archived",
  pending_evaluation: "module_perf.perfSummary.status.pendingEvaluation",
  not_evaluated: "module_perf.perfSummary.status.notEvaluated",
};

const CALIBRATE_FIELDS = [
  {
    key: "emt_adjust" as const,
    reasonKey: "emt_adjust_reason" as const,
    labelKey: "module_perf.perfSummary.col.emtAdjust",
  },
  {
    key: "team_adjust" as const,
    reasonKey: "team_adjust_reason" as const,
    labelKey: "module_perf.perfSummary.col.teamAdjust",
  },
  {
    key: "ai_adjust" as const,
    reasonKey: "ai_adjust_reason" as const,
    labelKey: "module_perf.perfSummary.col.aiAdjust",
  },
  {
    key: "ceo_adjust" as const,
    reasonKey: "ceo_adjust_reason" as const,
    labelKey: "module_perf.perfSummary.col.ceoAdjust",
  },
];

const periodCode = ref("");
const orgType = ref("all");
const list = ref<PerfSummaryItem[]>([]);
const stats = ref<PerfSummaryStats>();
const loading = ref(false);
const error = ref(false);
const recalculating = ref(false);
const archiving = ref(false);
const archiveVisible = ref(false);

const calibrateVisible = ref(false);
const calibrateItem = ref<PerfSummaryItem>();
const calibrating = ref(false);
const calibrateForm = reactive({
  emt_adjust: 0,
  emt_adjust_reason: "",
  team_adjust: 0,
  team_adjust_reason: "",
  ai_adjust: 0,
  ai_adjust_reason: "",
  ceo_adjust: 0,
  ceo_adjust_reason: "",
  special_note: "",
});

const pbcCards = computed(() => stats.value?.pbc_distribution ?? []);

function pbcTagType(grade?: PbcGrade | string | null) {
  return grade === "A"
    ? "success"
    : grade === "B+"
      ? "primary"
      : grade === "B"
        ? "warning"
        : "info";
}

function statusTagType(status?: string) {
  if (status === "archived") return "success";
  if (status === "calibrated") return "primary";
  if (status === "pending_evaluation") return "warning";
  return "info";
}

function formatScore(value?: number | string | null) {
  const num = Number(value ?? 0);
  return Number.isFinite(num) ? num.toFixed(2) : "0.00";
}

function formatCoefficient(value?: number | string | null) {
  const num = Number(value ?? 0);
  return Number.isFinite(num) ? num.toFixed(4) : "0.0000";
}

function formatNumber(value?: number | string | null) {
  const num = Number(value ?? 0);
  return Number.isFinite(num) ? String(Number(num.toFixed(2))) : "0";
}

function signed(value?: number | string | null) {
  const num = Number(value ?? 0);
  return `${num >= 0 ? "+" : ""}${num.toFixed(2)}`;
}

// 未/待评价部门的分数无意义，统一显示「—」，避免把占位 0 误读为真实零分。
function scoreCell(row: PerfSummaryItem, value?: number | string | null) {
  return row.evaluated === false ? "—" : formatScore(value);
}

function coefCell(row: PerfSummaryItem, value?: number | string | null) {
  return row.evaluated === false ? "—" : formatCoefficient(value);
}

function signedCell(row: PerfSummaryItem, value?: number | string | null) {
  return row.evaluated === false ? "—" : signed(value);
}

function signedClass(value?: number | string | null) {
  const num = Number(value ?? 0);
  return num > 0
    ? "text-[var(--el-color-success)]"
    : num < 0
      ? "text-[var(--el-color-danger)]"
      : "";
}

async function loadAll() {
  if (!periodCode.value) return;
  loading.value = true;
  error.value = false;
  const query = {
    period_code: periodCode.value,
    dept_type: orgType.value === "all" ? undefined : orgType.value,
  };
  try {
    const [listRes, statsRes] = await Promise.all([
      PerfReviewAPI.listSummary({ ...query, page_no: 1, page_size: 100 }),
      PerfReviewAPI.statsSummary(query),
    ]);
    list.value = listRes.data.data?.items ?? [];
    stats.value = statsRes.data.data;
  } catch {
    error.value = true;
  } finally {
    loading.value = false;
  }
}

async function handleRecalculate() {
  if (recalculating.value) return;
  try {
    await confirmAction(
      t("module_perf.perfSummary.recalculateConfirm", { period: periodCode.value })
    );
  } catch {
    return;
  }
  recalculating.value = true;
  try {
    const res = await PerfReviewAPI.recalculateSummary(periodCode.value);
    ElMessage.success(
      t("module_perf.perfSummary.recalculateSuccess", { count: res.data.data?.dept_count ?? 0 })
    );
    await loadAll();
  } finally {
    recalculating.value = false;
  }
}

async function handleArchive() {
  if (archiving.value) return;
  archiving.value = true;
  try {
    const res = await PerfReviewAPI.archiveSummary(periodCode.value);
    ElMessage.success(
      t("module_perf.perfSummary.archiveSuccess", { count: res.data.data?.archived_count ?? 0 })
    );
    archiveVisible.value = false;
    await loadAll();
  } finally {
    archiving.value = false;
  }
}

function openCalibrate(item: PerfSummaryItem) {
  calibrateItem.value = item;
  calibrateForm.emt_adjust = Number(item.emt_adjust ?? 0);
  calibrateForm.emt_adjust_reason = item.adjustment_records?.emtAdjust?.reason ?? "";
  calibrateForm.team_adjust = Number(item.team_adjust ?? 0);
  calibrateForm.team_adjust_reason = item.adjustment_records?.teamAdjust?.reason ?? "";
  calibrateForm.ai_adjust = Number(item.ai_adjust ?? 0);
  calibrateForm.ai_adjust_reason = item.adjustment_records?.aiAdjust?.reason ?? "";
  calibrateForm.ceo_adjust = Number(item.ceo_adjust ?? 0);
  calibrateForm.ceo_adjust_reason = item.adjustment_records?.ceoAdjust?.reason ?? "";
  calibrateForm.special_note = item.special_note ?? "";
  calibrateVisible.value = true;
}

async function handleCalibrate() {
  if (!calibrateItem.value?.id || calibrating.value) return;
  calibrating.value = true;
  try {
    await PerfReviewAPI.calibrateSummary(calibrateItem.value.id, { ...calibrateForm });
    ElMessage.success(t("module_perf.perfSummary.calibrateSuccess"));
    calibrateVisible.value = false;
    await loadAll();
  } finally {
    calibrating.value = false;
  }
}

onMounted(async () => {
  await loadFieldPermissions();
  await loadOptions();
  periodCode.value = defaultPeriodCode();
  await loadAll();
});

watch([periodCode, orgType], () => void loadAll());
</script>
