<!--
  经营合约校准（P7.3，1210 评审口径）：
  - 左侧部门级校准主表 10 列，校准调分值/说明行内编辑；
  - 右侧常驻完整合约指标与初评明细 + 初评/调分/校准后三格；
  - 分管 EMT / 管理员可提交校准，CEO/COO 只读；状态：待校准/已完成校准。
-->
<template>
  <div class="review-page score-page">
    <FaCard compact class="toolbar">
      <div class="toolbar-left">
        <ElSelect v-model="periodCode" class="toolbar-select" :loading="optionsLoading">
          <ElOption
            v-for="item in periods"
            :key="item.period_code"
            :label="periodShortLabel(item)"
            :value="item.period_code"
          />
        </ElSelect>
        <ElSelect v-model="statusFilter" class="toolbar-select">
          <ElOption
            v-for="option in statusOptions"
            :key="option.value"
            :label="option.label"
            :value="option.value"
          />
        </ElSelect>
        <ElInput
          v-model="keyword"
          clearable
          class="toolbar-search"
          :placeholder="t('module_perf.scoreReview.searchPlaceholder')"
          @keyup.enter="loadList"
          @clear="loadList"
        />
      </div>
      <ElButton
        plain
        :icon="Download"
        :loading="exporting"
        :disabled="loading || !list.length"
        @click="handleExport"
      >
        {{ t("module_perf.scoreReview.export") }}
      </ElButton>
    </FaCard>

    <div class="split-layout">
      <FaCard class="panel">
        <div class="panel-head">
          <div class="panel-head-title">
            <span>{{ t("module_perf.scoreReview.listTitle") }}</span>
            <span class="tag tag-gray">{{
              t("module_perf.scoreReview.countTag", { count: list.length })
            }}</span>
          </div>
          <span class="muted">{{
            canWrite
              ? t("module_perf.scoreReview.roleHintEdit")
              : t("module_perf.scoreReview.roleHintReadonly")
          }}</span>
        </div>
        <div v-loading="loading" class="table-wrap">
          <ElAlert v-if="error" type="error" :closable="false" show-icon class="m-3">
            <template #title>{{ t("module_perf.pageState.errorTitle") }}</template>
            <ElButton size="small" type="primary" plain class="mt-2" @click="loadList">
              {{ t("module_perf.pageState.retry") }}
            </ElButton>
          </ElAlert>
          <div v-else-if="!loading && list.length === 0" class="empty-cell">
            {{ t("module_perf.scoreReview.emptyList") }}
          </div>
          <table v-else>
            <thead>
              <tr>
                <th>{{ t("module_perf.scoreReview.col.dept") }}</th>
                <th>{{ t("module_perf.scoreReview.col.period") }}</th>
                <th>{{ t("module_perf.scoreReview.col.partyB") }}</th>
                <th>{{ t("module_perf.scoreReview.col.emt") }}</th>
                <th class="num">{{ t("module_perf.scoreReview.col.initialScore") }}</th>
                <th>{{ t("module_perf.scoreReview.col.delta") }}<span class="required">*</span></th>
                <th>{{ t("module_perf.scoreReview.col.note") }}</th>
                <th class="num">{{ t("module_perf.scoreReview.col.calibratedScore") }}</th>
                <th>{{ t("module_perf.scoreReview.col.status") }}</th>
                <th>{{ t("module_perf.scoreReview.col.action") }}</th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="row in list"
                :key="row.id"
                :class="{ 'row-active': row.id === activeId }"
                @click="selectItem(row)"
              >
                <td>
                  <strong>{{ row.dept_name }}</strong>
                </td>
                <td>{{ row.period_code }}</td>
                <td>{{ row.party_b_name || "—" }}</td>
                <td>{{ row.emt_name || "—" }}</td>
                <td class="num">
                  <strong>{{ formatScore(row.initial_score) }}</strong>
                </td>
                <td>
                  <ElInputNumber
                    v-if="canWrite"
                    v-model="row.calibration_delta"
                    :step="0.5"
                    :precision="1"
                    :controls="false"
                    size="small"
                    class="delta-input"
                    :class="{ missing: row.calibration_delta == null }"
                    :placeholder="t('module_perf.scoreReview.deltaPlaceholder')"
                    @click.stop
                  />
                  <strong v-else :class="deltaClass(row.calibration_delta)">
                    {{ deltaText(row.calibration_delta) }}
                  </strong>
                </td>
                <td>
                  <ElInput
                    v-if="canWrite"
                    v-model="row.calibration_note"
                    size="small"
                    class="note-input"
                    :placeholder="t('module_perf.scoreReview.notePlaceholder')"
                    @click.stop
                  />
                  <span v-else class="muted">{{ row.calibration_note || "—" }}</span>
                </td>
                <td class="num">
                  <strong class="final-score">{{ formatScore(calibratedScore(row)) }}</strong>
                </td>
                <td>
                  <span
                    class="tag"
                    :class="row.calibration_status === 'calibrated' ? 'tag-done' : 'tag-wait'"
                  >
                    {{ statusLabel(row.calibration_status) }}
                  </span>
                </td>
                <td>
                  <div class="ops-cell" @click.stop>
                    <ElButton size="small" @click="selectItem(row)">
                      {{ t("module_perf.scoreReview.viewContract") }}
                    </ElButton>
                    <ElButton
                      v-if="canWrite"
                      size="small"
                      type="primary"
                      :loading="submittingIds.has(row.id)"
                      @click="handleSubmit(row)"
                    >
                      {{ t("module_perf.scoreReview.submit") }}
                    </ElButton>
                  </div>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </FaCard>

      <FaCard v-if="activeItem" class="panel detail-pane">
        <div class="panel-head">
          <div class="panel-head-title">
            <span>{{ activeItem.dept_name }} · {{ t("module_perf.scoreReview.detailTitle") }}</span>
            <span
              class="tag"
              :class="activeItem.calibration_status === 'calibrated' ? 'tag-done' : 'tag-wait'"
            >
              {{ statusLabel(activeItem.calibration_status) }}
            </span>
          </div>
          <span class="muted">{{ activeItem.period_code }}</span>
        </div>
        <div class="detail-body">
          <div class="detail-meta">
            <span
              >{{ t("module_perf.scoreReview.col.partyB") }}：<strong>{{
                activeItem.party_b_name || "—"
              }}</strong></span
            >
            <span
              >{{ t("module_perf.scoreReview.col.emt") }}：<strong>{{
                activeItem.emt_name || "—"
              }}</strong></span
            >
            <span
              >{{ t("module_perf.scoreReview.indicatorCount") }}：<strong
                >{{ activeItem.indicators.length }} 项</strong
              ></span
            >
          </div>

          <div class="detail-section-title">{{ t("module_perf.scoreReview.indicatorTitle") }}</div>
          <div class="detail-table-wrap">
            <table>
              <thead>
                <tr>
                  <th>{{ t("module_perf.scoreReview.detailCol.code") }}</th>
                  <th>{{ t("module_perf.scoreReview.detailCol.name") }}</th>
                  <th>{{ t("module_perf.scoreReview.detailCol.type") }}</th>
                  <th>{{ t("module_perf.scoreReview.detailCol.target") }}</th>
                  <th>{{ t("module_perf.scoreReview.detailCol.actual") }}</th>
                  <th class="num">{{ t("module_perf.scoreReview.detailCol.initialItem") }}</th>
                  <th class="num">{{ t("module_perf.scoreReview.detailCol.calculated") }}</th>
                  <th>{{ t("module_perf.scoreReview.detailCol.comment") }}</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="item in activeItem.indicators" :key="item.index_code ?? item.index_name">
                  <td>
                    <strong>{{ item.index_code || "—" }}</strong>
                  </td>
                  <td>{{ item.index_name }}</td>
                  <td>
                    <span class="tag" :class="typeTagClass(item.index_category)">{{
                      item.index_category || "—"
                    }}</span>
                  </td>
                  <td>{{ item.annual_target || "—" }}</td>
                  <td>
                    <strong>{{ item.actual_value || "—" }}</strong>
                  </td>
                  <td class="num">{{ formatScore(item.initial_item_score) }}</td>
                  <td class="num">
                    <strong class="final-score">{{ formatScore(item.calculated_score) }}</strong>
                  </td>
                  <td class="muted">{{ item.initial_comment || "—" }}</td>
                </tr>
              </tbody>
            </table>
            <div v-if="!activeItem.indicators.length" class="empty-cell">
              {{ t("module_perf.scoreReview.noIndicators") }}
            </div>
          </div>
        </div>
        <FaSummaryBar inset :sticky="canWrite">
          <div class="score-box">
            <div class="k">{{ t("module_perf.scoreReview.col.initialScore") }}</div>
            <div class="v">{{ formatScore(activeItem.initial_score) }}</div>
          </div>
          <div class="score-box">
            <div class="k">{{ t("module_perf.scoreReview.col.delta") }}</div>
            <div class="v delta">{{ deltaText(activeItem.calibration_delta) }}</div>
          </div>
          <div class="score-box">
            <div class="k">{{ t("module_perf.scoreReview.col.calibratedScore") }}</div>
            <div class="v final">{{ formatScore(calibratedScore(activeItem)) }}</div>
          </div>
          <template v-if="canWrite" #actions>
            <ElButton
              type="primary"
              :loading="submittingIds.has(activeItem.id)"
              @click="handleSubmit(activeItem)"
            >
              {{ t("module_perf.scoreReview.submit") }}
            </ElButton>
          </template>
        </FaSummaryBar>
      </FaCard>
      <FaCard v-else class="panel detail-pane empty-detail">
        {{ t("module_perf.scoreReview.emptyDetail") }}
      </FaCard>
    </div>
  </div>
</template>

<script setup lang="ts">
import FaSummaryBar from "@/components/actions/fa-summary-bar/index.vue";
import "../review-layout.scss";
import FaCard from "@/components/cards/fa-card/index.vue";

defineOptions({
  name: "ModulePerfScoreReview",
  inheritAttrs: false,
});

import { Download } from "@element-plus/icons-vue";
import { ElMessage } from "element-plus";
import download from "@/utils/download";
import { useUserStore } from "@stores";
import PerfReviewAPI, {
  type PerfCalibrationItem,
  type PerfCalibrationQuery,
} from "@/api/module_perf/review";
import { useReviewOptions } from "../useReviewOptions";

const { t } = useI18n();
const userStore = useUserStore();

const statusOptions = computed(() => [
  { value: "all", label: t("module_perf.scoreReview.filterStatusAll") },
  { value: "pending_calibration", label: t("module_perf.scoreReview.status.pending") },
  { value: "calibrated", label: t("module_perf.scoreReview.status.calibrated") },
]);

const {
  periods,
  loading: optionsLoading,
  loadOptions,
  defaultPeriodCode,
  periodShortLabel,
} = useReviewOptions();
const periodCode = ref("");
const statusFilter = ref("all");
const keyword = ref("");
const initialized = ref(false);
const list = ref<PerfCalibrationItem[]>([]);
const activeId = ref<number>();
const loading = ref(false);
const error = ref(false);
const exporting = ref(false);
const submittingIds = ref(new Set<number>());

const roleCodes = computed(() =>
  (userStore.basicInfo.roles ?? []).map((role) => String(role.code ?? ""))
);
const isAdmin = computed(() => Boolean(userStore.basicInfo.admin_privilege));
const canWrite = computed(() => isAdmin.value || roleCodes.value.includes("emt"));
const activeItem = computed(() => list.value.find((item) => item.id === activeId.value));

function formatScore(value?: number | string | null) {
  const num = Number(value ?? 0);
  return Number.isFinite(num) ? num.toFixed(1) : "0.0";
}

function deltaText(value?: number | string | null) {
  if (value == null || value === "") return t("module_perf.scoreReview.deltaPending");
  const num = Number(value);
  if (!Number.isFinite(num)) return t("module_perf.scoreReview.deltaPending");
  return `${num > 0 ? "+" : ""}${num.toFixed(1)}`;
}

function deltaClass(value?: number | string | null) {
  const num = Number(value ?? 0);
  if (!Number.isFinite(num) || num === 0) return "delta-zero";
  return num > 0 ? "delta-positive" : "delta-negative";
}

function calibratedScore(item: PerfCalibrationItem) {
  if (item.calibration_delta != null) {
    return Number(item.initial_score ?? 0) + Number(item.calibration_delta);
  }
  return item.calibrated_score ?? 0;
}

function statusLabel(status: string) {
  return t(`module_perf.scoreReview.status.${status}`);
}

function typeTagClass(category?: string) {
  if (category === "战略指标") return "tag-strategy";
  if (category === "财务指标") return "tag-finance";
  if (category === "团队管理指标" || category === "团队管理与个人成长指标") return "tag-team";
  if (category === "业务指标") return "tag-business";
  return "tag-gray";
}

function selectItem(row: PerfCalibrationItem) {
  activeId.value = row.id;
}

async function loadList() {
  if (!periodCode.value) return;
  loading.value = true;
  error.value = false;
  try {
    const query: PerfCalibrationQuery = {
      period_code: periodCode.value,
      status: statusFilter.value === "all" ? undefined : statusFilter.value,
      keyword: keyword.value || undefined,
    };
    const res = await PerfReviewAPI.listCalibrations(query);
    list.value = res.data.data ?? [];
    if (!list.value.some((item) => item.id === activeId.value)) {
      activeId.value = list.value[0]?.id;
    }
  } catch {
    error.value = true;
  } finally {
    loading.value = false;
  }
}

async function handleSubmit(row: PerfCalibrationItem) {
  if (!canWrite.value || submittingIds.value.has(row.id)) return;
  if (row.calibration_delta == null) {
    ElMessage.warning(t("module_perf.scoreReview.deltaRequired"));
    return;
  }
  submittingIds.value.add(row.id);
  try {
    try {
      await confirmAction(t("module_perf.scoreReview.submitConfirm", { dept: row.dept_name }));
    } catch {
      return;
    }
    await PerfReviewAPI.updateCalibration(row.id, {
      calibration_delta: row.calibration_delta,
      calibration_note: row.calibration_note ?? "",
    });
    await PerfReviewAPI.submitCalibration(row.id);
    ElMessage.success(t("module_perf.scoreReview.submitSuccess"));
    await loadList();
  } finally {
    submittingIds.value.delete(row.id);
  }
}

async function handleExport() {
  if (exporting.value) return;
  exporting.value = true;
  try {
    const res = await PerfReviewAPI.exportCalibrations({
      period_code: periodCode.value,
      status: statusFilter.value === "all" ? undefined : statusFilter.value,
      keyword: keyword.value || undefined,
    });
    const stamp = new Date().toISOString().slice(0, 19).replace(/[-:T]/g, "");
    download.saveAs(new Blob([res.data]), `经营合约校准表_${stamp}.xlsx`);
    ElMessage.success(t("module_perf.scoreReview.exportSuccess"));
  } catch {
    ElMessage.error(t("module_perf.scoreReview.exportFailed"));
  } finally {
    exporting.value = false;
  }
}

onMounted(async () => {
  await loadOptions();
  periodCode.value = defaultPeriodCode();
  await nextTick();
  initialized.value = true;
  await loadList();
});

const debouncedLoad = useDebounceFn(loadList, 300);

watch([periodCode, statusFilter], () => {
  if (initialized.value) void loadList();
});

watch(keyword, () => {
  if (initialized.value) void debouncedLoad();
});
</script>

<style scoped>
.toolbar {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  align-items: center;
  justify-content: space-between;
}

.toolbar-left {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
}

.toolbar-select {
  width: 180px;
}

.toolbar-search {
  width: 220px;
}

.split-layout {
  display: grid;
  grid-template-columns: minmax(0, 1.35fr) minmax(0, 1fr);
  gap: var(--fa-card-gap);
  align-items: start;
}

.panel {
  overflow: hidden;
}

.panel-head {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  justify-content: space-between;
  padding: 12px 14px;
  border-bottom: 1px solid var(--el-border-color, #e4e7ed);
}

.panel-head-title {
  display: flex;
  gap: 8px;
  align-items: center;
  font-weight: 600;
}

.muted {
  font-size: 12px;
  color: var(--el-text-color-secondary, #909399);
}

.table-wrap {
  overflow-x: auto;
}

table {
  width: 100%;
  font-size: 13px;
  border-collapse: collapse;
}

th {
  padding: 10px;
  font-weight: 600;
  color: var(--el-text-color-secondary, #606266);
  text-align: left;
  white-space: nowrap;
  background: var(--review-header);
  border-bottom: 1px solid var(--el-border-color, #e4e7ed);
}

td {
  padding: 9px 10px;
  vertical-align: middle;
  border-bottom: 1px solid var(--el-border-color-lighter);
}

tbody tr {
  cursor: pointer;
}

tbody tr:hover td {
  background: var(--review-header);
}

tbody tr.row-active td {
  background: var(--review-blue-bg);
}

.num {
  text-align: right;
}

.required {
  color: var(--review-red);
}

.delta-input {
  width: 96px;
}

.delta-input.missing :deep(.el-input__wrapper) {
  box-shadow: 0 0 0 1px var(--review-red) inset;
}

.note-input {
  min-width: 130px;
}

.final-score {
  font-size: 14px;
  color: var(--review-blue);
}

.delta-positive {
  color: var(--review-green);
}

.delta-negative {
  color: var(--review-red);
}

.delta-zero {
  color: var(--el-text-color-secondary, #606266);
}

.ops-cell {
  display: flex;
  gap: 4px;
  align-items: center;
  white-space: nowrap;
}

.empty-cell,
.empty-detail {
  padding: 36px 16px;
  color: var(--el-text-color-secondary, #909399);
  text-align: center;
}

.detail-body {
  padding: 14px;
}

.panel.detail-pane {
  overflow: clip;
}

.detail-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 6px 18px;
  font-size: 12.5px;
  color: var(--el-text-color-secondary, #606266);
}

.score-box {
  flex: 1 1 96px;
}

.score-box .k {
  font-size: 12px;
  color: var(--el-text-color-secondary, #909399);
}

.score-box .v {
  margin-top: 3px;
  font-size: 20px;
  font-weight: 700;
}

.score-box .v.delta {
  color: var(--review-amber);
}

.score-box .v.final {
  color: var(--review-blue);
}

.detail-section-title {
  margin: 12px 0 8px;
  font-size: 13px;
  font-weight: 600;
}

.detail-table-wrap {
  overflow-x: auto;
  border: 1px solid var(--el-border-color-lighter, #ebeef5);
  border-radius: 6px;
}

.tag {
  display: inline-block;
  padding: 2px 8px;
  font-size: 12px;
  font-weight: 500;
  white-space: nowrap;
  border-radius: 4px;
}

.tag-strategy {
  color: var(--review-purple);
  background: var(--review-purple-bg);
}

.tag-finance {
  color: var(--review-amber);
  background: var(--review-amber-bg);
}

.tag-business {
  color: var(--review-blue);
  background: var(--review-blue-bg);
}

.tag-team {
  color: var(--review-teal);
  background: var(--review-teal-bg);
}

.tag-done {
  color: var(--review-green);
  background: var(--review-green-bg);
}

.tag-wait {
  color: var(--review-amber);
  background: var(--review-amber-bg);
}

.tag-gray {
  color: var(--el-text-color-regular);
  background: var(--review-muted);
}

@container (width < 1020px) {
  .split-layout {
    grid-template-columns: 1fr;
  }
}
</style>
