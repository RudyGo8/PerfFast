<!--
  述职打分（P4）：评委按目标达成 / 团队建设 / AI 建设三维度打分，去极值后综合。
  去极值口径逐字复刻妙搭 trimmedAverage：≤2 位评委取算术平均；≥3 位去掉一个最高分和
  一个最低分后取平均（注意不是原页面 calcTrimmed 的"永远去极值"——那会把 2 位评委算成 0）。
-->
<template>
  <div class="fa-full-height">
    <FaSearchBar
      :items="searchItems"
      :span="4"
      :show-search="false"
      :show-reset="false"
      class="shrink-0"
    >
      <template #period>
        <ElSelect
          v-model="periodCode"
          class="w-full"
          :placeholder="t('module_perf.presentationScore.filterPeriod')"
          :loading="optionsLoading"
        >
          <ElOption
            v-for="item in periods"
            :key="item.period_code"
            :label="item.name || item.period_code"
            :value="item.period_code"
          />
        </ElSelect>
      </template>
      <template #dept>
        <ElSelect
          v-model="deptFilter"
          class="w-full"
          clearable
          :placeholder="t('module_perf.presentationScore.filterDept')"
        >
          <ElOption v-for="item in depts" :key="item.id" :label="item.name" :value="item.id" />
        </ElSelect>
      </template>
      <template #actions>
        <ElTooltip :content="t('module_perf.presentationScore.desc')" placement="top">
          <ElButton
            link
            :icon="QuestionFilled"
            :aria-label="t('module_perf.presentationScore.title')"
          />
        </ElTooltip>
        <ElButton :icon="Refresh" :loading="loading" @click="fetchList">{{
          t("module_perf.pageState.refresh")
        }}</ElButton>
        <ElButton v-hasPerm="'module_perf:review:present'" type="primary" @click="openCreate">{{
          t("module_perf.presentationScore.create")
        }}</ElButton>
      </template>
    </FaSearchBar>

    <ElCard class="fa-table-card">
      <template #header>
        <div class="flex flex-wrap items-center justify-between gap-2">
          <b>{{ t("module_perf.presentationScore.listTitle") }}</b>
          <span class="text-xs text-(--el-text-color-secondary)">{{
            t("module_perf.presentationScore.listHint")
          }}</span>
        </div>
      </template>
      <ElScrollbar v-loading="loading" class="min-h-0 flex-1 px-3 pb-3">
        <ElAlert v-if="error" type="error" :closable="false" show-icon>
          <template #title>{{ t("module_perf.pageState.errorTitle") }}</template>
          <ElButton size="small" type="primary" plain class="mt-2" @click="fetchList">{{
            t("module_perf.pageState.retry")
          }}</ElButton>
        </ElAlert>
        <ElEmpty
          v-else-if="!loading && list.length === 0"
          :image-size="80"
          :description="t('module_perf.presentationScore.empty')"
        />
        <ElTable v-else :data="list">
          <ElTableColumn
            prop="dept_name"
            :label="t('module_perf.presentationScore.col.dept')"
            min-width="160"
          />
          <ElTableColumn
            prop="presenter_name"
            :label="t('module_perf.presentationScore.col.presenter')"
            width="110"
          />
          <ElTableColumn
            prop="org_type"
            :label="t('module_perf.presentationScore.col.orgType')"
            width="110"
          />
          <ElTableColumn
            :label="t('module_perf.presentationScore.col.goal')"
            width="150"
            align="center"
          >
            <template #default="{ row }">{{ formatScore(row.goal_trimmed_score) }}</template>
          </ElTableColumn>
          <ElTableColumn
            :label="t('module_perf.presentationScore.col.team')"
            width="150"
            align="center"
          >
            <template #default="{ row }">{{ formatScore(row.team_trimmed_score) }}</template>
          </ElTableColumn>
          <ElTableColumn
            :label="t('module_perf.presentationScore.col.ai')"
            width="150"
            align="center"
          >
            <template #default="{ row }">{{ formatScore(row.ai_trimmed_score) }}</template>
          </ElTableColumn>
          <ElTableColumn
            :label="t('module_perf.presentationScore.col.final')"
            width="120"
            align="center"
          >
            <template #default="{ row }"
              ><b class="text-(--el-color-primary)">{{ formatScore(row.final_score) }}</b></template
            >
          </ElTableColumn>
          <ElTableColumn
            :label="t('module_perf.presentationScore.col.comment')"
            min-width="200"
            show-overflow-tooltip
          >
            <template #default="{ row }">{{ row.overall_comment || "—" }}</template>
          </ElTableColumn>
          <ElTableColumn
            :label="t('module_perf.presentationScore.col.action')"
            width="140"
            fixed="right"
            align="center"
          >
            <template #default="{ row }">
              <ElButton link type="primary" @click="openScore(row, true)">{{
                t("module_perf.presentationScore.view")
              }}</ElButton>
              <ElButton
                v-hasPerm="'module_perf:review:present'"
                link
                type="primary"
                @click="openScore(row, false)"
              >
                {{ t("module_perf.presentationScore.score") }}
              </ElButton>
            </template>
          </ElTableColumn>
        </ElTable>
      </ElScrollbar>
    </ElCard>

    <FaDialog v-model="dialogVisible" :title="dialogTitle" width="1000px" top="6vh">
      <div class="max-h-[70vh] space-y-4 overflow-y-auto pr-1">
        <div v-if="createMode" class="flex items-center gap-2">
          <span class="text-sm">{{ t("module_perf.presentationScore.selectDept") }}</span>
          <ElSelect
            v-model="createDeptId"
            style="width: 256px"
            :placeholder="t('module_perf.presentationScore.selectDept')"
          >
            <ElOption
              v-for="item in depts"
              :key="item.id"
              :label="`${item.name}（${item.dept_type}）`"
              :value="item.id"
            />
          </ElSelect>
        </div>

        <div class="flex items-center justify-between">
          <span class="text-sm font-medium">{{
            t("module_perf.presentationScore.judgeTitle")
          }}</span>
          <div class="flex items-center gap-2">
            <span class="text-xs text-(--el-text-color-secondary)">{{
              t("module_perf.presentationScore.judgeHint")
            }}</span>
            <ElButton size="small" plain :disabled="readonly" @click="addJudge">{{
              t("module_perf.presentationScore.addJudge")
            }}</ElButton>
          </div>
        </div>

        <ElTable :data="judgeScores">
          <ElTableColumn :label="t('module_perf.presentationScore.col.judge')" width="180">
            <template #default="{ row }">
              <ElInput
                v-model="row.judge_name"
                size="small"
                :disabled="readonly"
                :placeholder="t('module_perf.presentationScore.judgeName')"
              />
            </template>
          </ElTableColumn>
          <ElTableColumn :label="t('module_perf.presentationScore.col.goalScore')" width="130">
            <template #default="{ row }">
              <ElInputNumber
                v-model="row.score1"
                :min="0"
                :max="150"
                :step="1"
                :precision="1"
                size="small"
                controls-position="right"
                :disabled="readonly"
                class="w-full"
              />
            </template>
          </ElTableColumn>
          <ElTableColumn :label="t('module_perf.presentationScore.col.teamScore')" width="130">
            <template #default="{ row }">
              <ElInputNumber
                v-model="row.score2"
                :min="0"
                :max="150"
                :step="1"
                :precision="1"
                size="small"
                controls-position="right"
                :disabled="readonly"
                class="w-full"
              />
            </template>
          </ElTableColumn>
          <ElTableColumn :label="t('module_perf.presentationScore.col.aiScore')" width="130">
            <template #default="{ row }">
              <ElInputNumber
                v-model="row.score3"
                :min="0"
                :max="150"
                :step="1"
                :precision="1"
                size="small"
                controls-position="right"
                :disabled="readonly"
                class="w-full"
              />
            </template>
          </ElTableColumn>
          <ElTableColumn :label="t('module_perf.presentationScore.col.remark')" min-width="180">
            <template #default="{ row }"
              ><ElInput v-model="row.comment" size="small" :disabled="readonly"
            /></template>
          </ElTableColumn>
          <ElTableColumn
            :label="t('module_perf.presentationScore.col.action')"
            width="80"
            align="center"
          >
            <template #default="{ $index }">
              <ElButton
                link
                type="danger"
                :disabled="readonly || judgeScores.length <= 1"
                @click="removeJudge($index)"
              >
                {{ t("module_perf.presentationScore.removeJudge") }}
              </ElButton>
            </template>
          </ElTableColumn>
        </ElTable>

        <div
          class="rounded-md border border-(--el-border-color-lighter) bg-(--el-fill-color-lighter) p-3"
        >
          <div class="mb-2 flex items-center justify-between">
            <span class="text-sm font-medium">{{
              t("module_perf.presentationScore.trimmedTitle")
            }}</span>
            <span class="text-xs text-(--el-text-color-secondary)">{{
              t("module_perf.presentationScore.trimmedRule")
            }}</span>
          </div>
          <div
            v-for="dim in TRIM_DIMENSIONS"
            :key="dim.key"
            class="mt-1 flex flex-wrap items-center gap-2 text-xs"
          >
            <span class="w-32 shrink-0">{{ t(dim.labelKey) }}：</span>
            <span class="font-mono">{{ scoreFormula(dim.key) }}</span>
            <span class="font-semibold text-(--el-color-primary)"
              >{{ formatScore(trimmedResult[dim.key])
              }}{{ t("module_perf.presentationScore.point") }}</span
            >
          </div>
          <div
            class="mt-2 flex items-end justify-between border-t border-dashed border-(--el-border-color) pt-2"
          >
            <span class="text-sm">{{ t("module_perf.presentationScore.finalFormula") }}</span>
            <span class="text-2xl font-bold text-(--el-color-primary)">{{
              formatScore(finalScore)
            }}</span>
          </div>
        </div>

        <div>
          <div class="mb-1 text-sm font-medium">
            {{ t("module_perf.presentationScore.col.comment") }}
          </div>
          <ElInput
            v-model="overallComment"
            type="textarea"
            :rows="3"
            :disabled="readonly"
            :placeholder="t('module_perf.presentationScore.commentPlaceholder')"
          />
        </div>
      </div>
      <template #footer>
        <ElButton @click="dialogVisible = false">{{
          readonly ? t("common.close") : t("common.cancel")
        }}</ElButton>
        <ElButton
          v-if="!readonly"
          v-hasPerm="'module_perf:review:present'"
          type="primary"
          :loading="saving"
          @click="handleSave"
        >
          {{ t("module_perf.presentationScore.save") }}
        </ElButton>
      </template>
    </FaDialog>
  </div>
</template>

<script setup lang="ts">
defineOptions({
  name: "ModulePerfPresentationScore",
  inheritAttrs: false,
});

import { QuestionFilled, Refresh } from "@element-plus/icons-vue";
import { ElMessage } from "element-plus";
import { useUserStore } from "@stores";
import PerfReviewAPI, {
  type PerfPresentationJudgeScore,
  type PerfPresentationScoreItem,
} from "@/api/module_perf/review";
import FaSearchBar from "@/components/forms/fa-search-bar/index.vue";
import FaDialog from "@/components/modal/fa-dialog/index.vue";
import type { SearchFormItem } from "@/components/forms/fa-search-bar/index.vue";
import { useReviewOptions } from "../useReviewOptions";

const { t } = useI18n();
const userStore = useUserStore();
/** 筛选项只提供栅格所占宽度，控件本体由具名插槽渲染，沿用页面既有筛选状态。 */
const searchItems = computed<SearchFormItem[]>(() => [
  { key: "period", label: "" },
  { key: "dept", label: "" },
]);

const TRIM_DIMENSIONS = [
  { key: "goal" as const, labelKey: "module_perf.presentationScore.col.goalScore" },
  { key: "team" as const, labelKey: "module_perf.presentationScore.col.teamScore" },
  { key: "ai" as const, labelKey: "module_perf.presentationScore.col.aiScore" },
];

const {
  periods,
  depts,
  loading: optionsLoading,
  loadOptions,
  defaultPeriodCode,
} = useReviewOptions();
const periodCode = ref("");
/** 初始化期间下拉默认值的赋值不应触发二次加载 */
let initialized = false;
const deptFilter = ref<number>();
const list = ref<PerfPresentationScoreItem[]>([]);
const loading = ref(false);
const error = ref(false);

const dialogVisible = ref(false);
const createMode = ref(false);
const createDeptId = ref<number>();
const currentItem = ref<PerfPresentationScoreItem>();
const judgeScores = ref<PerfPresentationJudgeScore[]>([]);
const overallComment = ref("");
const readonly = ref(false);
const saving = ref(false);

const roleCodes = computed(() =>
  (userStore.basicInfo.roles ?? []).map((role) => String(role.code ?? ""))
);
const canScore = computed(
  () =>
    Boolean(userStore.basicInfo.admin_privilege) ||
    ["emt", "coo", "ceo", "president_office_ops"].some((code) => roleCodes.value.includes(code))
);

const dialogTitle = computed(() => {
  if (createMode.value) return t("module_perf.presentationScore.create");
  return `${currentItem.value?.dept_name ?? ""} · ${t("module_perf.presentationScore.title")}`;
});

const trimmedResult = computed(() => ({
  goal: trimmedAverage(judgeScores.value.map((item) => Number(item.score1 ?? 0))),
  team: trimmedAverage(judgeScores.value.map((item) => Number(item.score2 ?? 0))),
  ai: trimmedAverage(judgeScores.value.map((item) => Number(item.score3 ?? 0))),
}));

const finalScore = computed(() => {
  const values = [trimmedResult.value.goal, trimmedResult.value.team, trimmedResult.value.ai];
  return Number((values.reduce((sum, value) => sum + value, 0) / values.length).toFixed(2));
});

/** 去极值：空→0；≤2 取算术平均；≥3 去掉一个最高分和一个最低分后平均 */
function trimmedAverage(scores: number[]) {
  const values = scores.filter((score) => Number.isFinite(score));
  if (values.length === 0) return 0;
  if (values.length <= 2)
    return Number((values.reduce((sum, value) => sum + value, 0) / values.length).toFixed(2));
  const sorted = [...values].sort((a, b) => a - b);
  const trimmed = sorted.slice(1, -1);
  return Number((trimmed.reduce((sum, value) => sum + value, 0) / trimmed.length).toFixed(2));
}

function scoreFormula(key: "goal" | "team" | "ai") {
  const field = key === "goal" ? "score1" : key === "team" ? "score2" : "score3";
  const values = judgeScores.value.map((item) => Number(item[field] ?? 0));
  if (values.length === 0) return "—";
  if (values.length <= 2) return `(${values.join(" + ")}) ÷ ${values.length}`;
  const sorted = [...values].sort((a, b) => a - b);
  const max = sorted[sorted.length - 1] ?? 0;
  const min = sorted[0] ?? 0;
  const sum = values.reduce((acc, value) => acc + value, 0);
  return `(${values.join(" + ")}) − max(${max}) − min(${min}) = ${sum - max - min} → ÷ ${values.length - 2}`;
}

function formatScore(value?: number | string | null) {
  const num = Number(value ?? 0);
  return Number.isFinite(num) ? num.toFixed(2) : "0.00";
}

function defaultJudges(): PerfPresentationJudgeScore[] {
  return Array.from({ length: 3 }, (_, index) => ({
    judge_name: `评委${index + 1}`,
    score1: 0,
    score2: 0,
    score3: 0,
    comment: "",
  }));
}

function openScore(item: PerfPresentationScoreItem, viewOnly: boolean) {
  createMode.value = false;
  currentItem.value = item;
  judgeScores.value = item.judge_scores?.length
    ? item.judge_scores.map((judge) => ({ ...judge }))
    : defaultJudges();
  overallComment.value = item.overall_comment ?? "";
  readonly.value = viewOnly || !canScore.value;
  dialogVisible.value = true;
}

function openCreate() {
  if (!canScore.value) {
    ElMessage.warning(t("module_perf.presentationScore.noPermission"));
    return;
  }
  createMode.value = true;
  currentItem.value = undefined;
  createDeptId.value = depts.value[0]?.id;
  judgeScores.value = defaultJudges();
  overallComment.value = "";
  readonly.value = false;
  dialogVisible.value = true;
}

function addJudge() {
  judgeScores.value.push({
    judge_name: `评委${judgeScores.value.length + 1}`,
    score1: 0,
    score2: 0,
    score3: 0,
    comment: "",
  });
}

function removeJudge(index: number) {
  if (judgeScores.value.length <= 1) return;
  judgeScores.value.splice(index, 1);
}

/** 请求序号：快速切换周期/部门时，只允许最新一轮响应落到页面 */
let loadSeq = 0;

async function fetchList() {
  if (!periodCode.value) return;
  const seq = ++loadSeq;
  loading.value = true;
  error.value = false;
  try {
    const res = await PerfReviewAPI.listPresentationScore({
      period_code: periodCode.value,
      dept_id: deptFilter.value,
    });
    if (seq !== loadSeq) return;
    list.value = res.data.data ?? [];
  } catch {
    if (seq === loadSeq) error.value = true;
  } finally {
    if (seq === loadSeq) loading.value = false;
  }
}

async function handleSave() {
  if (saving.value) return;
  const deptId = createMode.value ? createDeptId.value : currentItem.value?.dept_id;
  if (!deptId) {
    ElMessage.warning(t("module_perf.presentationScore.selectDept"));
    return;
  }
  if (judgeScores.value.length === 0) {
    ElMessage.warning(t("module_perf.presentationScore.judgeRequired"));
    return;
  }
  const judgeNames = judgeScores.value.map((item) => item.judge_name.trim());
  if (judgeNames.some((name) => !name)) {
    ElMessage.warning(t("module_perf.presentationScore.judgeNameRequired"));
    return;
  }
  if (new Set(judgeNames).size !== judgeNames.length) {
    ElMessage.warning(t("module_perf.presentationScore.judgeDuplicate"));
    return;
  }
  saving.value = true;
  try {
    await PerfReviewAPI.savePresentationScore({
      dept_id: deptId,
      period_code: periodCode.value,
      judge_scores: judgeScores.value,
      overall_comment: overallComment.value,
    });
    ElMessage.success(t("module_perf.presentationScore.saveSuccess"));
    dialogVisible.value = false;
    await fetchList();
  } finally {
    saving.value = false;
  }
}

onMounted(async () => {
  await loadOptions();
  periodCode.value = defaultPeriodCode();
  await nextTick();
  initialized = true;
  await fetchList();
});

watch([periodCode, deptFilter], () => {
  if (initialized) void fetchList();
});
</script>
