<!--
  跨部门互评（P4）：按部门类型 Tab 分组 + 模板化评审表单。
  部门以紧凑任务列表展示（部门 / 类型 / 负责人 / 评价状态 / 操作），互评维度在全页只说明一次；
  顶部展示已评价进度，我的提交记录默认折叠。维度模板与部门数据均由后端返回，等级四档。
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

    <ElCard class="fa-table-card" :body-style="{ padding: '0' }">
      <!-- 卡片头：标题 + 互评维度（全页只展示一次）+ 已评价进度 -->
      <div
        class="flex shrink-0 flex-wrap items-center justify-between gap-2 border-b border-(--el-border-color-lighter) px-4 py-2.5"
      >
        <div class="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-1">
          <b class="text-sm">{{ t("module_perf.crossReview.title") }}</b>
          <span v-if="dimensionLine" class="text-xs text-(--el-text-color-secondary)">
            {{ t("module_perf.crossReview.dimensions") }}：{{ dimensionLine }}
          </span>
        </div>
        <div class="flex shrink-0 items-center gap-2">
          <span class="text-xs text-(--el-text-color-secondary)">
            {{ t("module_perf.crossReview.reviewed") }} {{ reviewedCount }} / {{ depts.length }}
          </span>
          <ElProgress
            :percentage="reviewPercent"
            :show-text="false"
            :stroke-width="6"
            style="width: 120px"
          />
        </div>
      </div>

      <ElTabs v-model="activeType" class="fa-tabs-fill min-h-0 flex-1 px-4">
        <ElTabPane
          v-for="tab in DEPT_TYPE_TABS"
          :key="tab.value"
          :label="tab.label"
          :name="tab.value"
        >
          <!-- 只渲染当前 Tab 的表格：此前 4 个面板各挂一张完整表格，DOM 与渲染开销翻 4 倍 -->
          <div v-if="activeType === tab.value" class="flex min-h-0 flex-1 flex-col pb-3">
            <ElAlert v-if="error" type="error" :closable="false" show-icon class="mb-2">
              <template #title>{{ t("module_perf.pageState.errorTitle") }}</template>
              <ElButton size="small" type="primary" plain class="mt-2" @click="loadAll">
                {{ t("module_perf.pageState.retry") }}
              </ElButton>
            </ElAlert>

            <FaTable
              :loading="loading"
              row-key="dept_id"
              :data="filteredDepts"
              :columns="columns"
              :empty-text="t('module_perf.crossReview.empty')"
            >
              <template #status="{ row }">
                <ElTag size="small" :type="row.reviewed ? 'success' : 'info'" effect="plain">
                  {{
                    row.reviewed
                      ? t("module_perf.crossReview.reviewed")
                      : t("module_perf.crossReview.pending")
                  }}
                </ElTag>
              </template>
              <template #operation="{ row }">
                <ElButton
                  v-if="!row.reviewed"
                  v-hasPerm="'module_perf:review:cross'"
                  link
                  type="primary"
                  @click="openReview(row)"
                >
                  {{ t("module_perf.crossReview.fill") }}
                </ElButton>
                <span v-else class="text-xs text-(--el-text-color-secondary)">—</span>
              </template>
            </FaTable>
          </div>
        </ElTabPane>
      </ElTabs>
    </ElCard>

    <!-- 我的提交记录：默认折叠，展开后按维度展示已提交等级 -->
    <ElCard class="fa-card-xs mt-3 shrink-0" :body-style="{ padding: '0 16px' }">
      <ElCollapse v-model="openSubmissions" class="borderless-collapse">
        <ElCollapseItem name="submissions">
          <template #title>
            <span class="flex items-center gap-2">
              <b class="text-sm font-medium">
                {{ t("module_perf.crossReview.submissionTitle") }}
              </b>
              <ElTag size="small" type="info">{{ submissions.length }}</ElTag>
            </span>
          </template>
          <ElEmpty
            v-if="submissions.length === 0"
            :image-size="60"
            :description="t('module_perf.crossReview.emptySubmissions')"
          />
          <ElTable v-else :data="submissions" size="small" max-height="320">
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
        </ElCollapseItem>
      </ElCollapse>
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
import FaTable from "@/components/tables/fa-table/index.vue";
import type { ColumnOption } from "@/types/component";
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
/** 模板在周期内不变，只在首次进入或手动刷新时拉取 */
let templateLoaded = false;
/** 初始化期间 periodCode 的赋值不应触发重复加载 */
let initialized = false;

/** 我的提交记录默认折叠 */
const openSubmissions = ref<string[]>([]);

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
const reviewPercent = computed(() =>
  depts.value.length ? Math.round((reviewedCount.value / depts.value.length) * 100) : 0
);
/** 互评维度全页只说明一次，避免每行重复 */
const dimensionLine = computed(() =>
  template.value.map((dim) => `${dim.name} ${dim.weight}%`).join(" · ")
);

const columns = computed<ColumnOption[]>(() => [
  {
    prop: "dept_name",
    label: t("module_perf.crossReview.col.deptName"),
    minWidth: 200,
    showOverflowTooltip: true,
    formatter: (row: PerfCrossReviewDept) => row.dept_name || "—",
  },
  {
    prop: "dept_type",
    label: t("module_perf.crossReview.col.deptType"),
    width: 130,
    formatter: (row: PerfCrossReviewDept) => row.dept_type || "—",
  },
  {
    prop: "head_name",
    label: t("module_perf.crossReview.col.head"),
    minWidth: 140,
    formatter: (row: PerfCrossReviewDept) => row.head_name || "—",
  },
  {
    prop: "status",
    label: t("module_perf.crossReview.col.status"),
    width: 120,
    useSlot: true,
  },
  {
    prop: "reviewed_time",
    label: t("module_perf.crossReview.col.reviewedAt"),
    width: 170,
    formatter: (row: PerfCrossReviewDept) =>
      row.reviewed ? formatDateTime(row.reviewed_time) : "—",
  },
  {
    prop: "operation",
    label: t("module_perf.crossReview.col.operation"),
    width: 110,
    align: "center" as const,
    useSlot: true,
  },
]);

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

/** 请求序号：快速切换周期/关键词时，只允许最新一轮响应落到页面 */
let requestSeq = 0;

async function loadTemplate(force = false) {
  if (templateLoaded && !force) return;
  const res = await PerfReviewAPI.listCrossReviewTemplate();
  template.value = res.data.data ?? [];
  templateLoaded = true;
}

/** 部门列表随周期/关键词变化；模板与提交记录不依赖关键词。 */
async function loadDepts(seq: number) {
  const res = await PerfReviewAPI.listCrossReviewDept({
    period_code: periodCode.value,
    keyword: keyword.value || undefined,
  });
  if (seq === requestSeq) depts.value = res.data.data ?? [];
}

async function loadSubmissions(seq: number) {
  const res = await PerfReviewAPI.listCrossReviewSubmission({
    period_code: periodCode.value,
  });
  if (seq === requestSeq) submissions.value = res.data.data ?? [];
}

/** 关键词只过滤部门列表，模板与提交记录保持不动 */
async function searchDepts() {
  if (!periodCode.value) return;
  const seq = ++requestSeq;
  loading.value = true;
  error.value = false;
  try {
    await loadDepts(seq);
  } catch {
    if (seq === requestSeq) error.value = true;
  } finally {
    if (seq === requestSeq) loading.value = false;
  }
}

async function loadPeriodScoped() {
  if (!periodCode.value) return;
  const seq = ++requestSeq;
  loading.value = true;
  error.value = false;
  try {
    await Promise.all([loadDepts(seq), loadSubmissions(seq)]);
  } catch {
    if (seq === requestSeq) error.value = true;
  } finally {
    if (seq === requestSeq) loading.value = false;
  }
}

/** 刷新按钮：模板、部门、提交记录全部重新拉取。 */
async function loadAll() {
  if (!periodCode.value) return;
  const seq = ++requestSeq;
  loading.value = true;
  error.value = false;
  try {
    await Promise.all([loadTemplate(true), loadDepts(seq), loadSubmissions(seq)]);
  } catch {
    if (seq === requestSeq) error.value = true;
  } finally {
    if (seq === requestSeq) loading.value = false;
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
    await loadPeriodScoped();
  } finally {
    submitting.value = false;
  }
}

onMounted(async () => {
  await loadOptions();
  periodCode.value = defaultPeriodCode();
  // 初始化赋值触发的 watcher 在微任务里执行，先让它跑完（此时守卫仍关闭）
  await nextTick();
  initialized = true;
  await loadAll();
});

watch(periodCode, () => {
  if (initialized) void loadPeriodScoped();
});
let keywordTimer: ReturnType<typeof setTimeout> | undefined;
watch(keyword, () => {
  if (!initialized) return;
  if (keywordTimer) clearTimeout(keywordTimer);
  keywordTimer = setTimeout(() => void searchDepts(), 300);
});
</script>

<style scoped>
/* 折叠面板贴在卡片里：去掉 ElCollapse 自带的上下分隔线，保持与卡片一致的密度 */
.borderless-collapse :deep(.el-collapse) {
  border-top: none;
  border-bottom: none;
}

.borderless-collapse :deep(.el-collapse-item__header) {
  height: 42px;
  font-size: var(--font-size-data);
  background: transparent;
}

.borderless-collapse :deep(.el-collapse-item__wrap) {
  background: transparent;
}

.borderless-collapse :deep(.el-collapse-item__content) {
  padding-bottom: 12px;
}
</style>
