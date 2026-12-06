<!--
  跨部门互评（P4）：按部门类型 Tab 分组 + 模板化评审表单。
  卡片的「已评价 / 待评价」是核心信息（一眼看出哪些部门还没评），不能用普通表格替代；
  维度模板与部门卡片均由后端返回，等级四档（优秀 / 良好 / 合格 / 待改进）。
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
          :placeholder="t('module_perf.crossReview.filterPeriod')"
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
      <template #keyword>
        <ElInput
          v-model="keyword"
          class="w-full"
          clearable
          :placeholder="t('module_perf.crossReview.searchPlaceholder')"
        />
      </template>
      <template #actions>
        <ElTooltip :content="t('module_perf.crossReview.desc')" placement="top">
          <ElButton link :icon="QuestionFilled" :aria-label="t('module_perf.crossReview.title')" />
        </ElTooltip>
        <ElButton :icon="Refresh" :loading="loading" @click="loadAll">{{
          t("module_perf.pageState.refresh")
        }}</ElButton>
      </template>
    </FaSearchBar>

    <ElCard class="fa-table-card" style="flex: 2">
      <ElTabs v-model="activeType" class="fa-tabs-fill">
        <ElTabPane
          v-for="tab in DEPT_TYPE_TABS"
          :key="tab.value"
          :label="tab.label"
          :name="tab.value"
        >
          <ElScrollbar v-loading="loading" class="min-h-0 flex-1 px-2 pb-2">
            <ElAlert v-if="error" type="error" :closable="false" show-icon>
              <template #title>{{ t("module_perf.pageState.errorTitle") }}</template>
              <ElButton size="small" type="primary" plain class="mt-2" @click="loadAll">{{
                t("module_perf.pageState.retry")
              }}</ElButton>
            </ElAlert>

            <div
              v-else-if="!loading"
              class="mb-3 flex flex-wrap items-center justify-between gap-2 pt-2 text-xs text-(--el-text-color-secondary)"
            >
              <span>{{
                t("module_perf.crossReview.deptCount", { count: filteredDepts.length })
              }}</span>
              <span>{{
                t("module_perf.crossReview.reviewedCount", { count: reviewedCount })
              }}</span>
            </div>

            <ElEmpty
              v-if="!loading && !error && filteredDepts.length === 0"
              :image-size="80"
              :description="t('module_perf.crossReview.empty')"
            />
            <div v-else class="grid grid-cols-1 gap-3 pt-1 md:grid-cols-2 xl:grid-cols-3">
              <div
                v-for="dept in filteredDepts"
                :key="dept.dept_id"
                class="flex flex-col rounded-md border bg-(--el-bg-color) p-4 transition-shadow hover:shadow-md"
                :class="
                  dept.reviewed
                    ? 'border-[var(--el-color-success-light-5)] opacity-80'
                    : 'border-(--el-border-color-lighter)'
                "
              >
                <div class="flex items-start justify-between gap-2">
                  <span class="text-sm font-medium">{{ dept.dept_name }}</span>
                  <ElTag :type="dept.reviewed ? 'success' : 'info'" size="small" effect="plain">
                    {{
                      dept.reviewed
                        ? t("module_perf.crossReview.reviewed")
                        : t("module_perf.crossReview.pending")
                    }}
                  </ElTag>
                </div>
                <div class="mt-1 text-xs text-(--el-text-color-secondary)">
                  {{ dept.dept_type }} · {{ dept.head_name || "—" }}
                </div>
                <div class="mt-2 text-xs text-(--el-text-color-secondary)">
                  {{ t("module_perf.crossReview.dimensions") }}：{{
                    template.map((dim) => `${dim.name}(${dim.weight}%)`).join(" / ")
                  }}
                </div>
                <div class="flex-1" />
                <div v-if="dept.reviewed" class="mt-3 text-xs text-(--el-text-color-secondary)">
                  {{ t("module_perf.crossReview.reviewedAt") }}：{{
                    formatDateTime(dept.reviewed_time)
                  }}
                </div>
                <ElButton
                  v-else
                  v-hasPerm="'module_perf:review:cross'"
                  class="mt-3"
                  type="primary"
                  plain
                  size="small"
                  @click="openReview(dept)"
                >
                  {{ t("module_perf.crossReview.fill") }}
                </ElButton>
              </div>
            </div>
          </ElScrollbar>
        </ElTabPane>
      </ElTabs>
    </ElCard>

    <ElCard class="fa-table-card mt-3" style="flex: 1">
      <template #header>
        <div class="flex items-center justify-between gap-2">
          <b>{{ t("module_perf.crossReview.submissionTitle") }}</b>
          <ElTag size="small" type="info">{{ submissions.length }}</ElTag>
        </div>
      </template>
      <ElScrollbar class="min-h-0 flex-1 px-3 pb-3">
        <ElEmpty
          v-if="submissions.length === 0"
          :image-size="60"
          :description="t('module_perf.crossReview.emptySubmissions')"
        />
        <ElTable v-else :data="submissions">
          <ElTableColumn
            prop="dept_name"
            :label="t('module_perf.crossReview.col.dept')"
            min-width="160"
          />
          <ElTableColumn :label="t('module_perf.crossReview.col.reviewedAt')" width="180">
            <template #default="{ row }">{{ formatDateTime(row.reviewed_time) }}</template>
          </ElTableColumn>
          <ElTableColumn
            v-for="dim in template"
            :key="dim.code"
            :label="dim.name"
            width="110"
            align="center"
          >
            <template #default="{ row }">
              <ElTag size="small" :type="gradeTagType(levelOf(row, dim.code))" effect="plain">
                {{ gradeLabel(levelOf(row, dim.code)) }}
              </ElTag>
            </template>
          </ElTableColumn>
          <ElTableColumn
            :label="t('module_perf.crossReview.col.remark')"
            min-width="200"
            show-overflow-tooltip
          >
            <template #default="{ row }">{{ row.remark || "—" }}</template>
          </ElTableColumn>
        </ElTable>
      </ElScrollbar>
    </ElCard>

    <FaDialog
      v-model="dialogVisible"
      :title="
        activeDept
          ? `${activeDept.dept_name} · ${t('module_perf.crossReview.formTitle')}`
          : t('module_perf.crossReview.formTitle')
      "
      width="620px"
    >
      <div class="max-h-[65vh] space-y-3 overflow-y-auto pr-1">
        <div class="text-xs text-(--el-text-color-secondary)">
          {{ t("module_perf.crossReview.formHint") }}
        </div>
        <div
          v-for="dim in template"
          :key="dim.code"
          class="flex items-center gap-3 rounded-md border border-(--el-border-color-lighter) p-3"
        >
          <div class="flex-1">
            <div class="text-sm font-medium">{{ dim.name }}</div>
            <div class="mt-0.5 text-xs text-(--el-text-color-secondary)">{{ dim.description }}</div>
          </div>
          <ElSelect v-model="grades[dim.code]" style="width: 128px">
            <ElOption
              v-for="opt in GRADE_OPTIONS"
              :key="opt.value"
              :label="opt.label"
              :value="opt.value"
            />
          </ElSelect>
        </div>
        <div>
          <div class="mb-1 text-sm">{{ t("module_perf.crossReview.col.remark") }}</div>
          <ElInput
            v-model="remark"
            type="textarea"
            :rows="3"
            :placeholder="t('module_perf.crossReview.remarkPlaceholder')"
          />
        </div>
      </div>
      <template #footer>
        <ElButton @click="dialogVisible = false">{{ t("common.cancel") }}</ElButton>
        <ElButton
          v-hasPerm="'module_perf:review:cross'"
          type="primary"
          :loading="submitting"
          @click="handleSubmit"
        >
          {{ t("module_perf.crossReview.submit") }}
        </ElButton>
      </template>
    </FaDialog>
  </div>
</template>

<script setup lang="ts">
defineOptions({
  name: "ModulePerfCrossReview",
  inheritAttrs: false,
});

import { QuestionFilled, Refresh } from "@element-plus/icons-vue";
import { formatToDateTime } from "@utils";
import { ElMessage } from "element-plus";
import PerfReviewAPI, {
  type CrossReviewLevel,
  type PerfCrossReviewDept,
  type PerfCrossReviewDimension,
  type PerfCrossReviewSubmission,
} from "@/api/module_perf/review";
import FaSearchBar from "@/components/forms/fa-search-bar/index.vue";
import FaDialog from "@/components/modal/fa-dialog/index.vue";
import type { SearchFormItem } from "@/components/forms/fa-search-bar/index.vue";
import { useReviewOptions } from "../useReviewOptions";

const { t } = useI18n();
/** 筛选项只提供栅格所占宽度，控件本体由具名插槽渲染，沿用页面既有筛选状态。 */
const searchItems = computed<SearchFormItem[]>(() => [
  { key: "period", label: "" },
  { key: "keyword", label: "" },
]);

const DEPT_TYPE_TABS = [
  { value: "all", label: t("module_perf.crossReview.tab.all") },
  { value: "经营体", label: t("module_perf.crossReview.tab.business") },
  { value: "一级部门", label: t("module_perf.crossReview.tab.firstLevel") },
  { value: "特殊二级部门", label: t("module_perf.crossReview.tab.specialSecond") },
];

const GRADE_OPTIONS: Array<{ value: CrossReviewLevel; label: string }> = [
  { value: "excellent", label: t("module_perf.crossReview.level.excellent") },
  { value: "good", label: t("module_perf.crossReview.level.good") },
  { value: "qualified", label: t("module_perf.crossReview.level.qualified") },
  { value: "needs_improvement", label: t("module_perf.crossReview.level.needsImprovement") },
];
const GRADE_LABELS = new Map(GRADE_OPTIONS.map((item) => [item.value, item.label]));

const { periods, loading: optionsLoading, loadOptions, defaultPeriodCode } = useReviewOptions();
const periodCode = ref("");
const keyword = ref("");
const activeType = ref("all");
const template = ref<PerfCrossReviewDimension[]>([]);
const depts = ref<PerfCrossReviewDept[]>([]);
const submissions = ref<PerfCrossReviewSubmission[]>([]);
const loading = ref(false);
const error = ref(false);

const dialogVisible = ref(false);
const activeDept = ref<PerfCrossReviewDept>();
const grades = reactive<Record<string, CrossReviewLevel>>({});
const remark = ref("");
const submitting = ref(false);

const filteredDepts = computed(() => {
  const type = activeType.value;
  if (type === "all") return depts.value;
  return depts.value.filter((dept) => dept.dept_type === type);
});
const reviewedCount = computed(() => depts.value.filter((dept) => dept.reviewed).length);

function formatDateTime(value?: string | null) {
  return value ? formatToDateTime(value) : "—";
}

function gradeLabel(level?: string) {
  return GRADE_LABELS.get(level as CrossReviewLevel) ?? level ?? "—";
}

function gradeTagType(level?: string) {
  return level === "excellent"
    ? "success"
    : level === "good"
      ? "primary"
      : level === "needs_improvement"
        ? "danger"
        : "info";
}

function levelOf(row: PerfCrossReviewSubmission, code: string) {
  return row.dimension_scores?.find((item) => item.code === code)?.level;
}

async function loadAll() {
  if (!periodCode.value) return;
  loading.value = true;
  error.value = false;
  try {
    const [templateRes, deptRes, submissionRes] = await Promise.all([
      PerfReviewAPI.listCrossReviewTemplate(),
      PerfReviewAPI.listCrossReviewDept({
        period_code: periodCode.value,
        keyword: keyword.value || undefined,
      }),
      PerfReviewAPI.listCrossReviewSubmission({ period_code: periodCode.value }),
    ]);
    template.value = templateRes.data.data ?? [];
    depts.value = deptRes.data.data ?? [];
    submissions.value = submissionRes.data.data ?? [];
  } catch {
    error.value = true;
  } finally {
    loading.value = false;
  }
}

function openReview(dept: PerfCrossReviewDept) {
  activeDept.value = dept;
  template.value.forEach((dim) => {
    grades[dim.code] = "good";
  });
  remark.value = "";
  dialogVisible.value = true;
}

async function handleSubmit() {
  if (!activeDept.value || submitting.value) return;
  submitting.value = true;
  try {
    await PerfReviewAPI.submitCrossReview({
      period_code: periodCode.value,
      dept_id: activeDept.value.dept_id,
      dimension_scores: template.value.map((dim) => ({
        code: dim.code,
        level: grades[dim.code] ?? "good",
      })),
      remark: remark.value,
    });
    ElMessage.success(t("module_perf.crossReview.submitSuccess"));
    dialogVisible.value = false;
    await loadAll();
  } finally {
    submitting.value = false;
  }
}

onMounted(async () => {
  await loadOptions();
  periodCode.value = defaultPeriodCode();
  await loadAll();
});

watch(periodCode, () => void loadAll());
let keywordTimer: ReturnType<typeof setTimeout> | undefined;
watch(keyword, () => {
  if (keywordTimer) clearTimeout(keywordTimer);
  keywordTimer = setTimeout(() => void loadAll(), 300);
});
</script>
