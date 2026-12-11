<!--
  跨部门互评（P7 预留模块，1210 原型管理员配置态）：
  - 本期默认关闭，权重 0%，下游组织绩效汇总忽略；
  - 仅系统管理员可见配置态，其余角色菜单隐藏，直访显示 403；
  - 配置权重、匿名/去极值规则、评分维度模板与上下游部门互评关系矩阵。
-->
<template>
  <div class="cross-page">
    <div v-if="!isAdmin" class="blocked-box">
      <h2>{{ t("module_perf.crossReview.forbiddenTitle") }}</h2>
      <p>{{ t("module_perf.crossReview.forbiddenHint") }}</p>
      <p class="blocked-sub">{{ t("module_perf.crossReview.forbiddenSub") }}</p>
    </div>

    <div v-else v-loading="loading" class="cross-container">
      <div class="page-header">
        <div>
          <h1>{{ t("module_perf.crossReview.pageTitle") }}</h1>
          <p>{{ t("module_perf.crossReview.pageDesc") }}</p>
        </div>
        <ElButton type="primary" :loading="saving" @click="handleSave">
          {{ t("module_perf.crossReview.save") }}
        </ElButton>
      </div>

      <ElAlert v-if="error" type="error" :closable="false" show-icon class="mb-3">
        <template #title>{{ t("module_perf.pageState.errorTitle") }}</template>
        <div class="flex flex-wrap items-center gap-2">
          <span>{{ t("module_perf.pageState.errorDesc") }}</span>
          <ElButton size="small" type="primary" plain @click="loadConfig">
            {{ t("module_perf.pageState.retry") }}
          </ElButton>
        </div>
      </ElAlert>

      <template v-else>
        <div class="status-banner" :class="enabled ? 'on' : 'off'">
          <div>
            <strong>{{
              enabled
                ? t("module_perf.crossReview.moduleOn")
                : t("module_perf.crossReview.moduleOff")
            }}</strong>
            <div class="banner-sub">
              {{
                enabled
                  ? t("module_perf.crossReview.moduleOnHint", { weight: peerWeight })
                  : t("module_perf.crossReview.moduleOffHint")
              }}
            </div>
          </div>
          <ElButton @click="toggleModule">
            {{
              enabled
                ? t("module_perf.crossReview.toggleOff")
                : t("module_perf.crossReview.toggleOn")
            }}
          </ElButton>
        </div>

        <div class="grid-2">
          <div class="panel">
            <h2>{{ t("module_perf.crossReview.weightTitle") }}</h2>
            <div class="form-row">
              <div>
                <strong>{{ t("module_perf.crossReview.weightLabel") }}</strong>
                <div class="desc">{{ t("module_perf.crossReview.weightDesc") }}</div>
              </div>
              <div class="weight-input">
                <ElInputNumber
                  v-model="peerWeight"
                  :min="0"
                  :max="30"
                  :precision="0"
                  :disabled="!enabled"
                  controls-position="right"
                />
                <span>%</span>
              </div>
            </div>
            <div class="form-row">
              <div>
                <strong>{{ t("module_perf.crossReview.anonymousTitle") }}</strong>
                <div class="desc">{{ t("module_perf.crossReview.anonymousDesc") }}</div>
              </div>
              <ElCheckbox v-model="anonymous" />
            </div>
            <div class="form-row">
              <div>
                <strong>{{ t("module_perf.crossReview.trimTitle") }}</strong>
                <div class="desc">{{ t("module_perf.crossReview.trimDesc") }}</div>
              </div>
              <ElCheckbox v-model="trimExtremes" />
            </div>
          </div>

          <div class="panel">
            <h2>
              <span>{{ t("module_perf.crossReview.dimensionsTitle") }}</span>
              <span class="muted">{{
                t("module_perf.crossReview.dimensionsTotal", { total: dimensionTotal })
              }}</span>
            </h2>
            <div v-for="dimension in dimensions" :key="dimension.code" class="form-row">
              <div>
                <strong>{{ dimension.name }}</strong>
                <div class="desc">{{ dimension.description }}</div>
              </div>
              <span class="dimension-weight">{{ dimension.weight }}%</span>
            </div>
          </div>
        </div>

        <div class="panel matrix-panel">
          <h2>
            <span>{{ t("module_perf.crossReview.matrixTitle") }}</span>
            <span class="muted">{{ t("module_perf.crossReview.matrixHint") }}</span>
          </h2>
          <div class="table-wrap">
            <table class="matrix-table">
              <thead>
                <tr>
                  <th>{{ t("module_perf.crossReview.matrixRater") }}</th>
                  <th v-for="dept in depts" :key="dept.id">{{ dept.name }}</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="dept in depts" :key="dept.id">
                  <td class="dept-col">{{ dept.name }}</td>
                  <td
                    v-for="target in depts"
                    :key="target.id"
                    :class="{ 'self-cell': dept.id === target.id }"
                  >
                    <span v-if="dept.id === target.id">{{
                      t("module_perf.crossReview.selfCell")
                    }}</span>
                    <ElCheckbox
                      v-else
                      :model-value="isChecked(dept.id, target.id)"
                      @change="toggleTarget(dept.id, target.id)"
                    />
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
      </template>
    </div>
  </div>
</template>

<script setup lang="ts">
defineOptions({
  name: "ModulePerfCrossReview",
  inheritAttrs: false,
});

import { ElMessage } from "element-plus";
import { useUserStore } from "@stores";
import PerfReviewAPI, {
  type PerfCrossReviewConfig,
  type PerfCrossReviewDimension,
  type PerfCrossReviewMatrixRow,
} from "@/api/module_perf/review";

const { t } = useI18n();
const userStore = useUserStore();
const isAdmin = computed(() => Boolean(userStore.basicInfo.admin_privilege));

const loading = ref(false);
const saving = ref(false);
const error = ref(false);
const periodCode = ref("");
const enabled = ref(false);
const peerWeight = ref(0);
const anonymous = ref(true);
const trimExtremes = ref(true);
const dimensions = ref<PerfCrossReviewDimension[]>([]);
const depts = ref<PerfCrossReviewConfig["depts"]>([]);
const matrix = ref<PerfCrossReviewMatrixRow[]>([]);

const dimensionTotal = computed(() =>
  dimensions.value.reduce((sum, item) => sum + Number(item.weight || 0), 0)
);

function applyConfig(data: PerfCrossReviewConfig) {
  periodCode.value = data.period_code;
  enabled.value = Boolean(data.enabled);
  peerWeight.value = Number(data.peer_weight ?? 0);
  anonymous.value = Boolean(data.anonymous);
  trimExtremes.value = Boolean(data.trim_extremes);
  dimensions.value = data.dimensions ?? [];
  depts.value = data.depts ?? [];
  matrix.value = (data.matrix ?? []).map((row) => ({
    rater_id: row.rater_id,
    target_ids: [...(row.target_ids ?? [])],
  }));
}

function rowOf(raterId: number) {
  let row = matrix.value.find((item) => item.rater_id === raterId);
  if (!row) {
    row = { rater_id: raterId, target_ids: [] };
    matrix.value.push(row);
  }
  return row;
}

function isChecked(raterId: number, targetId: number) {
  return rowOf(raterId).target_ids.includes(targetId);
}

function toggleTarget(raterId: number, targetId: number) {
  const row = rowOf(raterId);
  const index = row.target_ids.indexOf(targetId);
  if (index >= 0) row.target_ids.splice(index, 1);
  else row.target_ids.push(targetId);
}

function toggleModule() {
  enabled.value = !enabled.value;
  if (enabled.value && peerWeight.value <= 0) peerWeight.value = 10;
  if (!enabled.value) peerWeight.value = 0;
}

async function loadConfig() {
  if (!isAdmin.value) return;
  loading.value = true;
  error.value = false;
  try {
    const res = await PerfReviewAPI.getCrossReviewConfig();
    applyConfig(res.data.data);
  } catch {
    error.value = true;
  } finally {
    loading.value = false;
  }
}

async function handleSave() {
  if (saving.value) return;
  if (enabled.value && peerWeight.value <= 0) {
    ElMessage.warning(t("module_perf.crossReview.weightRequired"));
    return;
  }
  saving.value = true;
  try {
    const res = await PerfReviewAPI.saveCrossReviewConfig({
      period_code: periodCode.value || undefined,
      enabled: enabled.value,
      peer_weight: Number(peerWeight.value ?? 0),
      anonymous: anonymous.value,
      trim_extremes: trimExtremes.value,
      dimensions: dimensions.value,
      matrix: matrix.value,
    });
    applyConfig(res.data.data);
    ElMessage.success(
      t("module_perf.crossReview.saveSuccess", { period: res.data.data.period_code })
    );
  } catch {
    ElMessage.error(t("module_perf.crossReview.saveFailed"));
  } finally {
    saving.value = false;
  }
}

onMounted(loadConfig);
</script>

<style scoped>
.cross-page {
  min-height: 100%;
  padding: 16px 20px 36px;
  font-size: 13.5px;
  color: var(--el-text-color-primary, #303133);
  background: var(--el-bg-color-page, #f5f7fa);
}

.cross-container {
  max-width: 1440px;
  margin: 0 auto;
}

.page-header {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  align-items: flex-end;
  justify-content: space-between;
  margin-bottom: 16px;
}

.page-header h1 {
  margin: 0;
  font-size: 20px;
  font-weight: 600;
  line-height: 1.4;
}

.page-header p {
  margin: 2px 0 0;
  font-size: 13px;
  color: var(--el-text-color-secondary, #606266);
}

.status-banner {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  align-items: center;
  justify-content: space-between;
  padding: 14px 18px;
  margin-bottom: 16px;
  border-radius: 8px;
}

.status-banner.off {
  color: #92400e;
  background: #fef3c7;
  border: 1px solid #fde68a;
}

.status-banner.on {
  color: #166534;
  background: #dcfce7;
  border: 1px solid #86efac;
}

.banner-sub {
  margin-top: 2px;
  font-size: 12px;
}

.grid-2 {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 16px;
  margin-bottom: 16px;
}

.panel {
  padding: 18px 20px;
  background: #fff;
  border: 1px solid var(--el-border-color, #e4e7ed);
  border-radius: 8px;
}

.panel h2 {
  display: flex;
  gap: 8px;
  align-items: center;
  justify-content: space-between;
  margin: 0 0 12px;
  font-size: 15px;
  font-weight: 600;
}

.muted {
  font-size: 12px;
  font-weight: 400;
  color: var(--el-text-color-secondary, #909399);
}

.form-row {
  display: flex;
  gap: 12px;
  align-items: center;
  justify-content: space-between;
  padding: 10px 0;
  border-bottom: 1px solid #f1f5f9;
}

.form-row:last-child {
  border-bottom: none;
}

.form-row .desc {
  margin-top: 2px;
  font-size: 12px;
  color: var(--el-text-color-secondary, #909399);
}

.weight-input {
  display: flex;
  gap: 6px;
  align-items: center;
}

.weight-input :deep(.el-input-number) {
  width: 104px;
}

.dimension-weight {
  font-weight: 700;
  color: #2563eb;
}

.matrix-panel {
  margin-bottom: 16px;
}

.table-wrap {
  overflow-x: auto;
}

.matrix-table {
  width: 100%;
  font-size: 13px;
  border-collapse: collapse;
}

.matrix-table th,
.matrix-table td {
  padding: 10px;
  text-align: center;
  white-space: nowrap;
  border: 1px solid var(--el-border-color-lighter, #ebeef5);
}

.matrix-table th {
  font-weight: 600;
  color: var(--el-text-color-secondary, #606266);
  background: #f8fafc;
}

.matrix-table .dept-col {
  font-weight: 600;
  text-align: left;
  background: #f8fafc;
}

.matrix-table .self-cell {
  font-size: 12px;
  color: var(--el-text-color-secondary, #909399);
  background: #f1f5f9;
}

.blocked-box {
  max-width: 600px;
  padding: 64px 24px;
  margin: 48px auto;
  text-align: center;
  background: #fff;
  border: 1px solid var(--el-border-color, #e4e7ed);
  border-radius: 10px;
}

.blocked-box h2 {
  margin: 0 0 8px;
  font-size: 18px;
  color: #dc2626;
}

.blocked-box p {
  margin: 0;
  font-size: 13px;
  color: var(--el-text-color-secondary, #606266);
}

.blocked-box .blocked-sub {
  margin-top: 10px;
  color: var(--el-text-color-secondary, #909399);
}

@media (width <= 900px) {
  .grid-2 {
    grid-template-columns: 1fr;
  }
}
</style>
