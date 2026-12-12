<!--
  跨部门互评（P7.6）：
  - 管理员：配置开启/匿名/去极值、评分维度权重与互评关系矩阵，保存后评价部门才会收到任务；
  - 评价部门负责人：在互评任务里对被评部门逐维度打分（百分制），同一被评部门每周期一次；
  - 结果：按维度权重加权，评价方 ≥ 5 且开启去极值时去掉总分最高与最低的评价方；匿名保护下被评部门只看综合均分。
-->
<template>
  <div class="review-page cross-page">
    <ElResult
      v-if="forbidden"
      icon="warning"
      :title="t('module_perf.crossReview.forbiddenTitle')"
      :sub-title="t('module_perf.crossReview.forbiddenHint')"
    />

    <template v-else>
      <FaSearchBar :items="searchItems" :span="6" :show-search="false" :show-reset="false">
        <template #period>
          <ElSelect v-model="periodCode" class="w-full" :loading="optionsLoading">
            <ElOption
              v-for="item in periods"
              :key="item.period_code"
              :label="periodLabel(item)"
              :value="item.period_code"
            />
          </ElSelect>
        </template>
        <template #actions>
          <ElTag :type="enabled ? 'success' : 'info'" effect="plain">
            {{
              enabled
                ? t("module_perf.crossReview.statusOnWeighted", {
                    weight: workspace?.peer_weight ?? 0,
                  })
                : t("module_perf.crossReview.statusOff")
            }}
          </ElTag>
          <ElButton :icon="Refresh" :loading="loading" @click="loadAll">
            {{ t("module_perf.pageState.refresh") }}
          </ElButton>
        </template>
      </FaSearchBar>

      <ElAlert
        v-if="loadError"
        type="error"
        :closable="false"
        show-icon
        :title="t('module_perf.pageState.errorTitle')"
      >
        <ElButton size="small" type="primary" plain class="mt-2" @click="loadAll">
          {{ t("module_perf.pageState.retry") }}
        </ElButton>
      </ElAlert>

      <div v-if="enabled || canConfigure" class="stats-grid">
        <FaStatsCard
          v-for="card in statCards"
          :key="card.key"
          compact
          :title="card.title"
          :value="card.value"
          :description="card.description"
          :tone="card.tone"
          :loading="loading"
        />
      </div>

      <FaCard class="review-tabs">
        <ElTabs v-model="activeTab">
          <ElTabPane :label="t('module_perf.crossReview.tabTasks')" name="tasks">
            <div v-if="!enabled" class="cross-empty">
              {{ t("module_perf.crossReview.tasksDisabled") }}
            </div>
            <template v-else-if="tasks.length">
              <div v-for="task in tasks" :key="task.rater_id" class="mb-4">
                <div class="mb-2 text-sm font-medium">
                  {{ t("module_perf.crossReview.taskTitle", { name: task.rater_name }) }}
                </div>
                <div class="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-3">
                  <FaCard v-for="target in task.targets" :key="target.dept_id" class="target-card">
                    <div class="flex items-start justify-between gap-2">
                      <div class="min-w-0">
                        <div class="truncate font-medium">{{ target.dept_name }}</div>
                        <div class="text-xs text-(--el-text-color-secondary)">
                          {{ orgTypeLabel(target.dept_type) || "—" }} ·
                          {{ t("module_perf.crossReview.head") }}：{{ target.head_name || "—" }}
                        </div>
                      </div>
                      <ElTag
                        size="small"
                        :type="target.submitted ? 'success' : 'warning'"
                        effect="plain"
                      >
                        {{
                          target.submitted
                            ? t("module_perf.crossReview.submitted")
                            : t("module_perf.crossReview.pending")
                        }}
                      </ElTag>
                    </div>
                    <div class="mt-3 flex items-center justify-between gap-2">
                      <span class="text-xs text-(--el-text-color-secondary)">
                        {{
                          target.submitted
                            ? t("module_perf.crossReview.myScore", {
                                score: formatScore(target.score),
                              })
                            : t("module_perf.crossReview.notScored")
                        }}
                      </span>
                      <ElButton
                        size="small"
                        :type="target.submitted ? 'default' : 'primary'"
                        @click="openScoring(task, target)"
                      >
                        {{
                          target.submitted
                            ? t("module_perf.crossReview.viewMine")
                            : t("module_perf.crossReview.startReview")
                        }}
                      </ElButton>
                    </div>
                  </FaCard>
                </div>
              </div>
            </template>
            <ElEmpty v-else :image-size="80" :description="t('module_perf.crossReview.noTasks')" />
          </ElTabPane>

          <ElTabPane :label="t('module_perf.crossReview.tabResults')" name="results">
            <FaTable
              disable-row-drag
              empty-height="auto"
              height="auto"
              v-if="results.length"
              :data="results"
              border
              class="w-full"
            >
              <ElTableColumn
                prop="dept_name"
                :label="t('module_perf.crossReview.colDept')"
                min-width="150"
                fixed
                show-overflow-tooltip
              />
              <ElTableColumn
                :label="t('module_perf.crossReview.colType')"
                width="150"
                show-overflow-tooltip
              >
                <template #default="{ row }">{{ orgTypeLabel(row.dept_type) || "—" }}</template>
              </ElTableColumn>
              <ElTableColumn
                prop="head_name"
                :label="t('module_perf.crossReview.colHead')"
                width="100"
                show-overflow-tooltip
              />
              <ElTableColumn
                :label="t('module_perf.crossReview.colProgress')"
                width="110"
                align="center"
              >
                <template #default="{ row }"
                  >{{ row.submitted_count }} / {{ row.expected_count }}</template
                >
              </ElTableColumn>
              <ElTableColumn
                v-for="dimension in dimensions"
                :key="dimension.code"
                :label="dimension.name"
                min-width="125"
                align="right"
              >
                <template #default="{ row }">{{
                  formatScore(dimensionScore(row as PerfCrossReviewResult, dimension.code))
                }}</template>
              </ElTableColumn>
              <ElTableColumn
                :label="t('module_perf.crossReview.colScore')"
                width="140"
                align="right"
              >
                <template #default="{ row }">
                  <b class="text-(--el-color-primary)">{{ formatScore(row.score) }}</b>
                  <ElTag v-if="row.trimmed" size="small" type="info" effect="plain" class="ml-1">
                    {{ t("module_perf.crossReview.trimmed") }}
                  </ElTag>
                </template>
              </ElTableColumn>
              <ElTableColumn
                :label="t('module_perf.crossReview.colAction')"
                width="90"
                fixed="right"
                align="center"
              >
                <template #default="{ row }">
                  <ElButton
                    link
                    type="primary"
                    size="small"
                    @click="openResult(row as PerfCrossReviewResult)"
                  >
                    {{ t("module_perf.crossReview.detail") }}
                  </ElButton>
                </template>
              </ElTableColumn>
            </FaTable>
            <ElEmpty
              v-else
              :image-size="80"
              :description="t('module_perf.crossReview.resultsEmpty')"
            />
          </ElTabPane>

          <ElTabPane
            v-if="canConfigure"
            :label="t('module_perf.crossReview.tabConfig')"
            name="config"
          >
            <ElAlert
              v-if="config && !config.configured"
              class="mb-3"
              type="info"
              :closable="false"
              show-icon
              :title="t('module_perf.crossReview.notConfigured')"
            />
            <div class="config-grid">
              <FaCard class="config-panel">
                <h3>{{ t("module_perf.crossReview.configRulesTitle") }}</h3>
                <div class="rule-row">
                  <div>
                    <strong>{{ t("module_perf.crossReview.enableTitle") }}</strong>
                    <div class="desc">{{ t("module_perf.crossReview.enableDesc") }}</div>
                  </div>
                  <ElSwitch v-model="form.enabled" @change="handleEnableChange" />
                </div>
                <div class="rule-row">
                  <div>
                    <strong>{{ t("module_perf.crossReview.weightTitle") }}</strong>
                    <div class="desc">{{ t("module_perf.crossReview.weightDesc") }}</div>
                    <div class="desc" :class="{ danger: form.enabled && weightTotal !== 100 }">
                      {{
                        rule
                          ? t("module_perf.crossReview.weightRule", {
                              other: otherWeight,
                              contract: Number(rule.contract_weight),
                              presentation: presentationWeight,
                            })
                          : t("module_perf.crossReview.weightRuleMissing")
                      }}
                      <template v-if="rule">
                        ·
                        {{
                          t("module_perf.crossReview.weightTotal", {
                            total: form.enabled ? weightTotal : 0,
                          })
                        }}
                      </template>
                    </div>
                  </div>
                  <div class="weight-input">
                    <ElInputNumber
                      v-model="form.peer_weight"
                      :min="0"
                      :max="30"
                      :precision="0"
                      :disabled="!form.enabled"
                      size="small"
                      controls-position="right"
                    />
                    <span>%</span>
                  </div>
                </div>
                <div class="rule-row">
                  <div>
                    <strong>{{ t("module_perf.crossReview.anonymousTitle") }}</strong>
                    <div class="desc">{{ t("module_perf.crossReview.anonymousDesc") }}</div>
                  </div>
                  <ElSwitch v-model="form.anonymous" />
                </div>
                <div class="rule-row">
                  <div>
                    <strong>{{ t("module_perf.crossReview.trimTitle") }}</strong>
                    <div class="desc">{{ t("module_perf.crossReview.trimDesc") }}</div>
                  </div>
                  <ElSwitch v-model="form.trim_extremes" />
                </div>
              </FaCard>

              <FaCard class="config-panel">
                <h3>
                  <span>{{ t("module_perf.crossReview.dimensionsTitle") }}</span>
                  <span class="muted" :class="{ danger: dimensionTotal !== 100 }">
                    {{ t("module_perf.crossReview.dimensionsTotal", { total: dimensionTotal }) }}
                  </span>
                </h3>
                <div
                  v-for="dimension in form.dimensions"
                  :key="dimension.code"
                  class="dimension-row"
                >
                  <ElInput
                    v-model="dimension.name"
                    size="small"
                    class="dimension-name"
                    :placeholder="t('module_perf.crossReview.dimensionNamePlaceholder')"
                  />
                  <ElInput
                    v-model="dimension.description"
                    size="small"
                    class="dimension-desc"
                    :placeholder="t('module_perf.crossReview.dimensionDescPlaceholder')"
                  />
                  <ElInputNumber
                    v-model="dimension.weight"
                    :min="0"
                    :max="100"
                    :precision="0"
                    size="small"
                    controls-position="right"
                    class="dimension-weight"
                  />
                  <span class="muted">%</span>
                </div>
              </FaCard>
            </div>

            <FaCard class="config-panel mt-3">
              <div class="matrix-toolbar">
                <h3 class="mb-0">{{ t("module_perf.crossReview.matrixTitle") }}</h3>
                <span class="muted">{{
                  t("module_perf.crossReview.matrixHint", { count: relationCount })
                }}</span>
                <FaSearchBar
                  bare
                  class="ml-auto"
                  :items="[{ key: 'keyword', label: t('table.searchBar.keyword') }]"
                  :show-search="false"
                  :show-reset="false"
                  :show-expand="false"
                >
                  <template #keyword>
                    <ElInput
                      v-model="matrixKeyword"
                      clearable
                      :placeholder="t('module_perf.crossReview.matrixSearch')"
                    />
                  </template>
                  <template #actions>
                    <ElCheckbox v-model="onlyConfigured" size="small">
                      {{ t("module_perf.crossReview.onlyConfigured") }}
                    </ElCheckbox>
                    <ElButton v-if="canCopyPrevious" size="small" @click="copyPrevious">
                      {{ t("module_perf.crossReview.copyPrevious") }}
                    </ElButton>
                  </template>
                </FaSearchBar>
              </div>
              <div class="matrix-wrap">
                <FaMatrixTable grid class="matrix-table">
                  <thead>
                    <tr>
                      <th class="sticky-col">{{ t("module_perf.crossReview.matrixRater") }}</th>
                      <th v-for="dept in matrixColumns" :key="dept.id" :title="dept.name">
                        {{ dept.name }}
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr v-for="rater in matrixRows" :key="rater.id">
                      <td
                        class="sticky-col"
                        :title="`${orgTypeLabel(rater.dept_type)} · ${rater.head_name || ''}`"
                      >
                        <label class="rater-cell">
                          <input
                            type="checkbox"
                            :checked="rowAllChecked(rater.id)"
                            :indeterminate.prop="rowIndeterminate(rater.id)"
                            :aria-label="
                              t('module_perf.crossReview.selectAllAria', { name: rater.name })
                            "
                            @change="
                              toggleRow(rater.id, ($event.target as HTMLInputElement).checked)
                            "
                          />
                          <span>{{ rater.name }}</span>
                        </label>
                      </td>
                      <td
                        v-for="target in matrixColumns"
                        :key="target.id"
                        :class="{ 'self-cell': rater.id === target.id }"
                      >
                        <span v-if="rater.id === target.id">—</span>
                        <input
                          v-else
                          type="checkbox"
                          :checked="isChecked(rater.id, target.id)"
                          :aria-label="
                            t('module_perf.crossReview.rateAria', {
                              rater: rater.name,
                              target: target.name,
                            })
                          "
                          @change="toggleTarget(rater.id, target.id)"
                        />
                      </td>
                    </tr>
                  </tbody>
                </FaMatrixTable>
                <div v-if="!matrixRows.length" class="cross-empty">
                  {{ t("module_perf.crossReview.matrixEmpty") }}
                </div>
              </div>
            </FaCard>

            <div class="mt-3 flex justify-end gap-2">
              <ElButton :disabled="saving" @click="loadConfig">{{
                t("module_perf.crossReview.reset")
              }}</ElButton>
              <ElButton type="primary" :loading="saving" @click="handleSave">
                {{ t("module_perf.crossReview.save") }}
              </ElButton>
            </div>
          </ElTabPane>
        </ElTabs>
      </FaCard>
    </template>

    <FaDialog
      v-model="scoring.visible"
      :title="
        scoring.readonly
          ? t('module_perf.crossReview.scoringReadonlyTitle', {
              name: scoring.target?.dept_name ?? '',
            })
          : t('module_perf.crossReview.scoringTitle', { name: scoring.target?.dept_name ?? '' })
      "
      width="680px"
      @close="scoring.visible = false"
    >
      <div v-if="scoring.target" class="flex flex-col gap-3">
        <div v-for="dimension in dimensions" :key="dimension.code" class="score-row">
          <div class="min-w-0 flex-1">
            <div class="flex items-center gap-2">
              <strong class="text-sm">{{ dimension.name }}</strong>
              <ElTag size="small" type="info" effect="plain">
                {{ t("module_perf.crossReview.dimensionWeight", { weight: dimension.weight }) }}
              </ElTag>
            </div>
            <div class="text-xs text-(--el-text-color-secondary)">{{ dimension.description }}</div>
          </div>
          <ElInputNumber
            v-model="scoring.scores[dimension.code]"
            :min="0"
            :max="100"
            :precision="1"
            :step="1"
            :controls="false"
            :disabled="scoring.readonly"
            size="small"
            class="score-input"
            :placeholder="t('module_perf.crossReview.scorePlaceholder')"
          />
        </div>
        <div class="total-preview">
          <span>{{ t("module_perf.crossReview.totalPreview") }}</span>
          <b>{{ formatScore(scoringTotal) }}</b>
        </div>
        <div>
          <div class="mb-1 text-sm">{{ t("module_perf.crossReview.remark") }}</div>
          <ElInput
            v-model="scoring.remark"
            type="textarea"
            :rows="3"
            :disabled="scoring.readonly"
            :placeholder="t('module_perf.crossReview.remarkPlaceholder')"
          />
        </div>
      </div>
      <template #footer>
        <ElButton @click="scoring.visible = false">{{ t("common.close") }}</ElButton>
        <ElButton
          v-if="!scoring.readonly"
          type="primary"
          :loading="submitting"
          @click="handleSubmit"
        >
          {{ t("module_perf.crossReview.submit") }}
        </ElButton>
      </template>
    </FaDialog>

    <FaDialog
      v-model="detailVisible"
      :title="t('module_perf.crossReview.detailTitle', { name: detailRow?.dept_name ?? '' })"
      width="760px"
      @close="detailVisible = false"
    >
      <div v-if="detailRow" class="flex flex-col gap-3">
        <ElDescriptions :column="3" border size="small">
          <ElDescriptionsItem :label="t('module_perf.crossReview.colType')">
            {{ orgTypeLabel(detailRow.dept_type) || "—" }}
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="t('module_perf.crossReview.colProgress')">
            {{ detailRow.submitted_count }} / {{ detailRow.expected_count }}
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="t('module_perf.crossReview.colScore')">
            <b>{{ formatScore(detailRow.score) }}</b>
            <ElTag v-if="detailRow.trimmed" size="small" type="info" effect="plain" class="ml-1">
              {{ t("module_perf.crossReview.trimmed") }}
            </ElTag>
          </ElDescriptionsItem>
        </ElDescriptions>
        <ElAlert
          v-if="detailRow.unscored_count"
          type="warning"
          :closable="false"
          show-icon
          :title="t('module_perf.crossReview.unscoredHint', { count: detailRow.unscored_count })"
        />
        <div class="text-sm font-medium">{{ t("module_perf.crossReview.detailDimensions") }}</div>
        <FaTable
          disable-row-drag
          empty-height="auto"
          height="auto"
          :data="detailRow.dimension_scores"
          size="small"
          border
        >
          <ElTableColumn
            prop="name"
            :label="t('module_perf.crossReview.detailDimension')"
            min-width="150"
          />
          <ElTableColumn
            prop="weight"
            :label="t('module_perf.crossReview.detailWeight')"
            width="90"
            align="right"
          >
            <template #default="{ row }">{{ row.weight }}%</template>
          </ElTableColumn>
          <ElTableColumn
            :label="t('module_perf.crossReview.detailAverage')"
            width="110"
            align="right"
          >
            <template #default="{ row }">{{ formatScore(row.score) }}</template>
          </ElTableColumn>
        </FaTable>
        <div class="text-xs text-(--el-text-color-secondary)">
          {{ t("module_perf.crossReview.detailFormula") }}
        </div>
        <template v-if="detailRow.details">
          <div class="text-sm font-medium">{{ t("module_perf.crossReview.detailReviewers") }}</div>
          <FaTable
            disable-row-drag
            empty-height="auto"
            height="auto"
            :data="detailRow.details"
            size="small"
            border
          >
            <ElTableColumn
              prop="rater_dept_name"
              :label="t('module_perf.crossReview.detailRater')"
              min-width="140"
              show-overflow-tooltip
            />
            <ElTableColumn
              prop="reviewer_name"
              :label="t('module_perf.crossReview.detailReviewer')"
              width="100"
              show-overflow-tooltip
            />
            <ElTableColumn :label="t('module_perf.crossReview.colScore')" width="110" align="right">
              <template #default="{ row }">{{ formatScore(row.score) }}</template>
            </ElTableColumn>
            <ElTableColumn
              prop="remark"
              :label="t('module_perf.crossReview.remark')"
              min-width="160"
              show-overflow-tooltip
            />
            <ElTableColumn :label="t('module_perf.crossReview.detailTime')" width="160">
              <template #default="{ row }">{{ formatDateTime(row.submitted_at) }}</template>
            </ElTableColumn>
          </FaTable>
        </template>
        <ElAlert
          v-else
          type="info"
          :closable="false"
          show-icon
          :title="t('module_perf.crossReview.detailAnonymous')"
        />
      </div>
      <template #footer>
        <ElButton type="primary" @click="detailVisible = false">{{ t("common.close") }}</ElButton>
      </template>
    </FaDialog>
  </div>
</template>

<script setup lang="ts">
import "../review-layout.scss";
import FaCard from "@/components/cards/fa-card/index.vue";

defineOptions({
  name: "ModulePerfCrossReview",
  inheritAttrs: false,
});

import { Refresh } from "@element-plus/icons-vue";
import { ElMessage } from "element-plus";
import { formatToDateTime } from "@utils";
import { useUserStore } from "@stores";
import PerfReviewAPI, {
  type PerfCrossReviewConfig,
  type PerfCrossReviewConfigDept,
  type PerfCrossReviewDimension,
  type PerfCrossReviewMatrixRow,
  type PerfCrossReviewResult,
  type PerfCrossReviewTarget,
  type PerfCrossReviewTask,
  type PerfCrossReviewWorkspace,
  type PerfSummaryRule,
} from "@/api/module_perf/review";
import type { SearchFormItem } from "@/components/forms/fa-search-bar/index.vue";
import FaDialog from "@/components/modal/fa-dialog/index.vue";
import FaSearchBar from "@/components/forms/fa-search-bar/index.vue";
import { orgTypeLabel } from "../org-type";
import { useReviewOptions } from "../useReviewOptions";

const { t } = useI18n();
const userStore = useUserStore();
const {
  periods,
  loading: optionsLoading,
  loadOptions,
  defaultPeriodCode,
  periodLabel,
} = useReviewOptions();

const searchItems = computed<SearchFormItem[]>(() => [
  { key: "period", label: t("module_perf.contract.filter.period") },
]);

const periodCode = ref("");
const activeTab = ref<"tasks" | "results" | "config">("tasks");
const workspace = ref<PerfCrossReviewWorkspace>();
const config = ref<PerfCrossReviewConfig>();
const loading = ref(false);
const loadError = ref(false);
const forbidden = ref(false);
const saving = ref(false);
const submitting = ref(false);
const detailVisible = ref(false);
const detailRow = ref<PerfCrossReviewResult>();
const matrixKeyword = ref("");
const onlyConfigured = ref(false);
const configDepts = ref<PerfCrossReviewConfigDept[]>([]);
const rule = ref<PerfSummaryRule | null>(null);
const form = reactive<{
  enabled: boolean;
  peer_weight: number;
  anonymous: boolean;
  trim_extremes: boolean;
  dimensions: PerfCrossReviewDimension[];
  matrix: PerfCrossReviewMatrixRow[];
}>({
  enabled: false,
  peer_weight: 0,
  anonymous: true,
  trim_extremes: true,
  dimensions: [],
  matrix: [],
});
const scoring = reactive<{
  visible: boolean;
  readonly: boolean;
  raterId: number;
  target?: PerfCrossReviewTarget;
  scores: Record<string, number | undefined>;
  remark: string;
}>({ visible: false, readonly: false, raterId: 0, scores: {}, remark: "" });

const enabled = computed(() => workspace.value?.enabled === true);
const tasks = computed(() => workspace.value?.tasks ?? []);
const results = computed(() => workspace.value?.results ?? []);
const dimensions = computed(() => workspace.value?.dimensions ?? []);
const canConfigure = computed(
  () => workspace.value?.can_configure ?? Boolean(userStore.basicInfo.admin_privilege)
);
const dimensionTotal = computed(() =>
  form.dimensions.reduce((sum, item) => sum + Number(item.weight || 0), 0)
);
const otherWeight = computed(() =>
  rule.value
    ? Number(rule.value.contract_weight) +
      Number(rule.value.goal_weight) +
      Number(rule.value.team_weight) +
      Number(rule.value.ai_weight)
    : 0
);
const presentationWeight = computed(() =>
  rule.value
    ? Number(rule.value.goal_weight) + Number(rule.value.team_weight) + Number(rule.value.ai_weight)
    : 0
);
const weightTotal = computed(() => otherWeight.value + Number(form.peer_weight || 0));
const relationCount = computed(() =>
  form.matrix.reduce((sum, row) => sum + row.target_ids.length, 0)
);
const previousPeriod = computed(() => {
  const index = periods.value.findIndex((item) => item.period_code === periodCode.value);
  return index > 0 ? periods.value[index - 1] : undefined;
});
const canCopyPrevious = computed(() =>
  Boolean(config.value && !config.value.configured && previousPeriod.value)
);
const matrixColumns = computed(() => {
  const keyword = matrixKeyword.value.trim().toLowerCase();
  return keyword
    ? configDepts.value.filter((dept) => dept.name.toLowerCase().includes(keyword))
    : configDepts.value;
});
const matrixRows = computed(() => {
  if (!onlyConfigured.value) return matrixColumns.value;
  return matrixColumns.value.filter((dept) => rowOf(dept.id).target_ids.length > 0);
});
const scoringTotal = computed(
  () =>
    dimensions.value.reduce(
      (sum, item) => sum + (Number(scoring.scores[item.code]) || 0) * item.weight,
      0
    ) / 100
);
const statCards = computed(() => {
  const stats = workspace.value?.stats;
  const expected = stats?.expected ?? 0;
  const submitted = stats?.submitted ?? 0;
  return [
    {
      key: "relations",
      title: t("module_perf.crossReview.statRelations"),
      value: stats?.relations ?? 0,
      description: t("module_perf.crossReview.statRelationsHint", {
        raters: stats?.rater_count ?? 0,
        targets: stats?.target_count ?? 0,
      }),
      tone: "primary" as const,
    },
    {
      key: "expected",
      title: t("module_perf.crossReview.statExpected"),
      value: expected,
      description: t("module_perf.crossReview.statExpectedHint"),
      tone: "info" as const,
    },
    {
      key: "submitted",
      title: t("module_perf.crossReview.statSubmitted"),
      value: submitted,
      description: t("module_perf.crossReview.statSubmittedHint"),
      tone: "success" as const,
    },
    {
      key: "rate",
      title: t("module_perf.crossReview.statRate"),
      value: expected ? `${Math.round((submitted / expected) * 100)}%` : "0%",
      description: t("module_perf.crossReview.statRateHint"),
      tone: "warning" as const,
    },
  ];
});

function formatScore(value?: number | null) {
  return value == null || !Number.isFinite(Number(value)) ? "—" : Number(value).toFixed(2);
}

function formatDateTime(value?: string | null) {
  return value ? formatToDateTime(value) : "—";
}

function dimensionScore(row: PerfCrossReviewResult, code: string) {
  return row.dimension_scores.find((item) => item.code === code)?.score;
}

function rowOf(raterId: number) {
  let row = form.matrix.find((item) => item.rater_id === raterId);
  if (!row) {
    row = { rater_id: raterId, target_ids: [] };
    form.matrix.push(row);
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

function rowAllChecked(raterId: number) {
  const candidates = matrixColumns.value.filter((dept) => dept.id !== raterId);
  return candidates.length > 0 && candidates.every((dept) => isChecked(raterId, dept.id));
}

function rowIndeterminate(raterId: number) {
  const selected = rowOf(raterId).target_ids.length;
  return selected > 0 && !rowAllChecked(raterId);
}

function toggleRow(raterId: number, checked: boolean) {
  const row = rowOf(raterId);
  if (!checked) {
    row.target_ids = [];
    return;
  }
  row.target_ids = matrixColumns.value.filter((dept) => dept.id !== raterId).map((dept) => dept.id);
}

function applyConfig(data: PerfCrossReviewConfig) {
  config.value = data;
  configDepts.value = data.depts;
  form.enabled = data.enabled;
  form.peer_weight = data.peer_weight;
  form.anonymous = data.anonymous;
  form.trim_extremes = data.trim_extremes;
  form.dimensions = data.dimensions.map((item) => ({ ...item }));
  form.matrix = data.matrix.map((row) => ({
    rater_id: row.rater_id,
    target_ids: [...row.target_ids],
  }));
}

async function loadConfig() {
  if (!canConfigure.value) return;
  const res = await PerfReviewAPI.getCrossReviewConfig(periodCode.value || undefined);
  applyConfig(res.data.data);
  try {
    const ruleRes = await PerfReviewAPI.getSummaryRule(periodCode.value || undefined);
    rule.value = ruleRes.data.data ?? null;
  } catch {
    rule.value = null;
  }
}

function handleEnableChange(enabled: string | number | boolean) {
  if (enabled) {
    if (form.peer_weight <= 0) form.peer_weight = 10;
  } else {
    form.peer_weight = 0;
  }
}

async function loadAll() {
  loading.value = true;
  loadError.value = false;
  try {
    const res = await PerfReviewAPI.getCrossReviewWorkspace(periodCode.value || undefined);
    const periodChanged = workspace.value?.period_code !== res.data.data.period_code;
    workspace.value = res.data.data;
    if (periodChanged) {
      const { enabled, tasks, results } = workspace.value;
      activeTab.value = enabled && !tasks.length && results.length ? "results" : "tasks";
    }
    forbidden.value = false;
    if (workspace.value.can_configure) {
      await loadConfig();
      if (!workspace.value.enabled && !workspace.value.tasks.length) activeTab.value = "config";
    } else {
      config.value = undefined;
      if (activeTab.value === "config") activeTab.value = "tasks";
    }
  } catch (error) {
    if ((error as { code?: number }).code === 403) forbidden.value = true;
    else loadError.value = true;
  } finally {
    loading.value = false;
  }
}

async function copyPrevious() {
  if (!previousPeriod.value) return;
  const res = await PerfReviewAPI.getCrossReviewConfig(previousPeriod.value.period_code);
  const source = res.data.data;
  form.anonymous = source.anonymous;
  form.trim_extremes = source.trim_extremes;
  form.dimensions = source.dimensions.map((item) => ({ ...item }));
  form.matrix = source.matrix.map((row) => ({
    rater_id: row.rater_id,
    target_ids: [...row.target_ids],
  }));
  ElMessage.success(
    t("module_perf.crossReview.copyPreviousSuccess", { period: previousPeriod.value.period_code })
  );
}

async function handleSave() {
  if (saving.value) return;
  saving.value = true;
  try {
    const res = await PerfReviewAPI.saveCrossReviewConfig({
      period_code: periodCode.value || undefined,
      enabled: form.enabled,
      peer_weight: form.enabled ? Number(form.peer_weight || 0) : 0,
      anonymous: form.anonymous,
      trim_extremes: form.trim_extremes,
      dimensions: form.dimensions,
      matrix: form.matrix,
    });
    applyConfig(res.data.data);
    ElMessage.success(
      t("module_perf.crossReview.saveSuccess", { period: res.data.data.period_code })
    );
    await loadAll();
  } catch {
    // 接口拦截器已提示具体原因（如权重合计不为 100%、开启时无互评关系）
  } finally {
    saving.value = false;
  }
}

function openScoring(task: PerfCrossReviewTask, target: PerfCrossReviewTarget) {
  scoring.raterId = task.rater_id;
  scoring.target = target;
  scoring.readonly = target.submitted;
  scoring.remark = target.remark ?? "";
  scoring.scores = Object.fromEntries(
    target.dimension_scores.map((item) => [item.code, item.score])
  );
  scoring.visible = true;
}

async function handleSubmit() {
  const target = scoring.target;
  if (!target || submitting.value) return;
  const scores = dimensions.value.map((item) => ({
    code: item.code,
    score: scoring.scores[item.code],
  }));
  if (scores.some((item) => item.score == null || !Number.isFinite(Number(item.score)))) {
    ElMessage.warning(t("module_perf.crossReview.scoreIncomplete"));
    return;
  }
  try {
    await confirmAction(t("module_perf.crossReview.submitConfirm", { name: target.dept_name }));
  } catch {
    return;
  }
  submitting.value = true;
  try {
    const res = await PerfReviewAPI.submitCrossReview({
      period_code: periodCode.value,
      rater_id: scoring.raterId,
      dept_id: target.dept_id,
      dimension_scores: scores.map((item) => ({ code: item.code, score: Number(item.score) })),
      remark: scoring.remark,
    });
    ElMessage.success(
      t("module_perf.crossReview.submitSuccess", { score: formatScore(res.data.data.score) })
    );
    scoring.visible = false;
    await loadAll();
  } finally {
    submitting.value = false;
  }
}

function openResult(row: PerfCrossReviewResult) {
  detailRow.value = row;
  detailVisible.value = true;
}

onMounted(async () => {
  await loadOptions();
  periodCode.value = defaultPeriodCode();
  await loadAll();
});

watch(periodCode, () => {
  void loadAll();
});
</script>

<style scoped>
.cross-empty {
  padding: 36px 16px;
  color: var(--el-text-color-secondary, #909399);
  text-align: center;
}

.config-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: var(--fa-card-gap);
}

.config-panel h3 {
  display: flex;
  gap: 8px;
  align-items: center;
  justify-content: space-between;
  margin: 0 0 12px;
  font-size: var(--font-size-h3);
  font-weight: 600;
}

.muted {
  font-size: var(--font-size-caption);
  font-weight: 400;
  color: var(--el-text-color-secondary, #909399);
}

.muted.danger {
  color: var(--el-color-danger, #dc2626);
}

.rule-row {
  display: flex;
  gap: 12px;
  align-items: center;
  justify-content: space-between;
  padding: 10px 0;
  border-bottom: 1px solid var(--el-border-color-lighter);
}

.rule-row:last-child {
  border-bottom: none;
}

.rule-row .desc {
  margin-top: 2px;
  font-size: var(--font-size-caption);
  color: var(--el-text-color-secondary, #909399);
}

.rule-row .desc.danger {
  color: var(--el-color-danger, #dc2626);
}

.weight-input {
  display: flex;
  flex-shrink: 0;
  gap: 6px;
  align-items: center;
}

.weight-input :deep(.el-input-number) {
  width: 104px;
}

.dimension-row {
  display: flex;
  gap: 8px;
  align-items: center;
  padding: 6px 0;
}

.dimension-name {
  width: 150px;
}

.dimension-desc {
  flex: 1;
  min-width: 0;
}

.dimension-weight {
  width: 96px;
}

.matrix-toolbar {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  align-items: center;
  margin-bottom: 10px;
}

.matrix-wrap {
  max-height: 520px;
  overflow: auto;
  border: 1px solid var(--el-border-color-lighter, #ebeef5);
  border-radius: 6px;
}

.matrix-table th,
.matrix-table td {
  text-align: center;
}

.matrix-table thead th {
  position: sticky;
  top: 0;
  z-index: 1;
  font-weight: 600;
  color: var(--el-text-color-regular);
  background: var(--review-header);
}

.matrix-table .sticky-col {
  position: sticky;
  left: 0;
  z-index: 2;
  min-width: 180px;
  text-align: left;
  background: var(--review-surface);
}

.matrix-table thead .sticky-col {
  z-index: 3;
  background: var(--review-header);
}

.matrix-table tbody tr:hover td:not(.self-cell) {
  background: var(--review-header);
}

.matrix-table .self-cell {
  color: var(--el-text-color-secondary, #909399);
  background: var(--el-fill-color-darker);
}

.matrix-table input[type="checkbox"] {
  width: 16px;
  height: 16px;
  accent-color: var(--el-color-primary, #2563eb);
  cursor: pointer;
}

.rater-cell {
  display: inline-flex;
  gap: 6px;
  align-items: center;
  cursor: pointer;
}

.score-row {
  display: flex;
  gap: 12px;
  align-items: center;
  padding: 8px 0;
  border-bottom: 1px solid var(--el-border-color-lighter);
}

.score-input {
  width: 96px;
}

.total-preview {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 10px 14px;
  color: var(--review-blue);
  background: var(--review-blue-bg);
  border: 1px solid color-mix(in srgb, var(--review-blue) 35%, var(--review-surface));
  border-radius: 8px;
}

.total-preview b {
  font-size: var(--font-size-h2);
  color: var(--review-blue);
}

@media (width <= 1100px) {
  .config-grid {
    grid-template-columns: 1fr;
  }
}
</style>
