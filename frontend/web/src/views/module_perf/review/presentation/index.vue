<!--
  述职情况汇总（P7.4，1210 评审口径）：
  - 4 张统计卡 + 12 列述职得分台账（原始分 + 去极值分 + 整体平均分）；
  - 系统管理员录入/编辑/删除/Excel 导入，CEO/COO 只读并导出台账；
  - 整体平均分 = 三项去极值分等权平均，后端自动计算。
-->
<template>
  <div class="review-page presentation-page">
    <div class="page-header">
      <div>
        <h1>
          {{ t("module_perf.presentationScore.title") }}
          <span class="role-pill" :class="isAdmin ? 'admin' : 'readonly'">
            {{
              isAdmin
                ? t("module_perf.presentationScore.rolePillAdmin")
                : t("module_perf.presentationScore.rolePillReadonly")
            }}
          </span>
        </h1>
        <p>{{ t("module_perf.presentationScore.desc") }}</p>
      </div>
      <div class="header-actions">
        <template v-if="isAdmin">
          <ElButton :icon="Upload" @click="importVisible = true">
            {{ t("module_perf.presentationScore.import") }}
          </ElButton>
          <ElButton type="primary" :icon="Plus" @click="openCreate">
            {{ t("module_perf.presentationScore.create") }}
          </ElButton>
          <ElButton
            :icon="Download"
            :loading="exporting"
            :disabled="loading || !list.length"
            @click="handleExport"
          >
            {{ t("module_perf.presentationScore.export") }}
          </ElButton>
        </template>
        <ElButton
          v-else
          :icon="Download"
          :loading="exporting"
          :disabled="loading || !list.length"
          @click="handleExport"
        >
          {{ t("module_perf.presentationScore.exportReadonly") }}
        </ElButton>
      </div>
    </div>

    <div class="stats-grid">
      <FaStatsCard
        v-for="card in statCards"
        :key="card.key"
        :title="card.title"
        :description="card.description"
        :value="card.value"
        :style="{ '--review-value': card.color }"
      />
    </div>

    <FaCard compact class="filter-card">
      <div class="filter-bar">
        <ElSelect
          v-model="periodCode"
          class="filter-select period-select"
          :loading="optionsLoading"
        >
          <ElOption
            v-for="item in periods"
            :key="item.period_code"
            :label="periodLabel(item)"
            :value="item.period_code"
          />
        </ElSelect>
        <ElSelect
          v-model="orgType"
          class="filter-select"
          clearable
          :placeholder="t('module_perf.presentationScore.filterOrgType')"
        >
          <ElOption
            v-for="type in orgTypes"
            :key="type.value"
            :label="type.label"
            :value="type.value"
          />
        </ElSelect>
        <ElSelect
          v-model="deptId"
          class="filter-select wide"
          clearable
          :placeholder="t('module_perf.presentationScore.filterOrg')"
        >
          <ElOption v-for="dept in depts" :key="dept.id" :label="dept.name" :value="dept.id" />
        </ElSelect>
        <ElInput
          v-model="keyword"
          clearable
          class="filter-search"
          :placeholder="t('module_perf.presentationScore.searchPlaceholder')"
          @keyup.enter="loadAll"
          @clear="loadAll"
        />
        <span class="sync-tip">{{ t("module_perf.presentationScore.syncTip") }}</span>
      </div>
    </FaCard>

    <FaCard class="table-card">
      <div v-loading="loading" class="table-wrap">
        <ElAlert v-if="error" type="error" :closable="false" show-icon class="m-3">
          <template #title>{{ t("module_perf.pageState.errorTitle") }}</template>
          <ElButton size="small" type="primary" plain class="mt-2" @click="loadAll">
            {{ t("module_perf.pageState.retry") }}
          </ElButton>
        </ElAlert>
        <div v-else-if="!loading && list.length === 0" class="empty-cell">
          {{ t("module_perf.presentationScore.empty") }}
        </div>
        <table v-else>
          <thead>
            <tr>
              <th>{{ t("module_perf.presentationScore.col.presenter") }}</th>
              <th>{{ t("module_perf.presentationScore.col.dept") }}</th>
              <th>{{ t("module_perf.presentationScore.col.org") }}</th>
              <th class="num">{{ t("module_perf.presentationScore.col.goalRaw") }}</th>
              <th class="num">{{ t("module_perf.presentationScore.col.goalTrimmed") }}</th>
              <th class="num">{{ t("module_perf.presentationScore.col.teamRaw") }}</th>
              <th class="num">{{ t("module_perf.presentationScore.col.teamTrimmed") }}</th>
              <th class="num">{{ t("module_perf.presentationScore.col.aiRaw") }}</th>
              <th class="num">{{ t("module_perf.presentationScore.col.aiTrimmed") }}</th>
              <th class="num avg-col">{{ t("module_perf.presentationScore.col.overall") }}</th>
              <th>{{ t("module_perf.presentationScore.col.remark") }}</th>
              <th>{{ t("module_perf.presentationScore.col.action") }}</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="row in list"
              :key="row.id ?? `dept-${row.dept_id}`"
              :class="{ 'pending-row': row.status === 'pending' }"
            >
              <td>
                <strong>{{ row.presenter_name || "—" }}</strong>
              </td>
              <td>{{ row.dept_name || "—" }}</td>
              <td>
                <span class="org-chip">{{ row.contract_org_name || row.dept_name || "—" }}</span>
              </td>
              <td class="num raw">{{ scoreCell(row, "goal_raw_score") }}</td>
              <td class="num trimmed">{{ scoreCell(row, "goal_trimmed_score") }}</td>
              <td class="num raw">{{ scoreCell(row, "team_raw_score") }}</td>
              <td class="num trimmed">{{ scoreCell(row, "team_trimmed_score") }}</td>
              <td class="num raw">{{ scoreCell(row, "ai_raw_score") }}</td>
              <td class="num trimmed">{{ scoreCell(row, "ai_trimmed_score") }}</td>
              <td class="num avg-col">
                <span v-if="row.status === 'pending'" class="tag tag-wait">{{
                  t("module_perf.presentationScore.pending")
                }}</span>
                <strong v-else>{{ scoreCell(row, "overall_avg_score") }}</strong>
              </td>
              <td class="remark-col">{{ row.remark || "—" }}</td>
              <td class="ops-cell">
                <template v-if="isAdmin">
                  <ElButton link type="primary" size="small" @click="openEdit(row)">
                    {{
                      row.status === "recorded"
                        ? t("module_perf.presentationScore.edit")
                        : t("module_perf.presentationScore.entry")
                    }}
                  </ElButton>
                  <ElButton
                    v-if="row.status === 'recorded' && row.id"
                    link
                    type="danger"
                    size="small"
                    @click="handleDelete(row)"
                  >
                    {{ t("module_perf.presentationScore.delete") }}
                  </ElButton>
                </template>
                <ElButton v-else link type="primary" size="small" @click="openDetail(row)">
                  {{ t("module_perf.presentationScore.view") }}
                </ElButton>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <div class="table-footer">
        <span>{{ t("module_perf.presentationScore.tableFooter", { count: list.length }) }}</span>
        <span>{{ t("module_perf.presentationScore.permissionHint") }}</span>
      </div>
    </FaCard>

    <FaDialog
      v-model="formVisible"
      :title="formTitle"
      width="min(800px, 94vw)"
      @close="formVisible = false"
    >
      <ElForm label-position="top" class="presentation-form">
        <div class="form-grid">
          <ElFormItem :label="t('module_perf.presentationScore.form.presenter')" required>
            <ElInput
              v-model="form.presenter_name"
              :placeholder="t('module_perf.presentationScore.form.presenterPlaceholder')"
            />
          </ElFormItem>
          <ElFormItem :label="t('module_perf.presentationScore.form.org')" required>
            <ElSelect
              v-model="form.dept_id"
              class="w-full"
              :disabled="!!form.id"
              :placeholder="t('module_perf.presentationScore.form.orgPlaceholder')"
              @change="handleDeptChange"
            >
              <ElOption
                v-for="dept in depts"
                :key="dept.id"
                :label="`${dept.name}（${dept.dept_type}）`"
                :value="dept.id"
              />
            </ElSelect>
          </ElFormItem>
          <ElFormItem :label="t('module_perf.presentationScore.form.orgType')">
            <ElInput :model-value="selectedOrgType" disabled />
          </ElFormItem>
          <ElFormItem :label="t('module_perf.presentationScore.form.dept')">
            <ElInput :model-value="selectedDeptName" disabled />
          </ElFormItem>
        </div>

        <ElDivider content-position="left">{{
          t("module_perf.presentationScore.form.scoreTitle")
        }}</ElDivider>
        <div class="form-grid score-grid">
          <ElFormItem :label="t('module_perf.presentationScore.col.goalRaw')">
            <ElInputNumber
              v-model="form.goal_raw_score"
              :min="0"
              :max="100"
              :step="0.01"
              :precision="2"
              class="w-full"
            />
          </ElFormItem>
          <ElFormItem :label="t('module_perf.presentationScore.col.goalTrimmed')">
            <ElInputNumber
              v-model="form.goal_trimmed_score"
              :min="0"
              :max="100"
              :step="0.01"
              :precision="2"
              class="w-full"
            />
          </ElFormItem>
          <ElFormItem :label="t('module_perf.presentationScore.col.teamRaw')">
            <ElInputNumber
              v-model="form.team_raw_score"
              :min="0"
              :max="100"
              :step="0.01"
              :precision="2"
              class="w-full"
            />
          </ElFormItem>
          <ElFormItem :label="t('module_perf.presentationScore.col.teamTrimmed')">
            <ElInputNumber
              v-model="form.team_trimmed_score"
              :min="0"
              :max="100"
              :step="0.01"
              :precision="2"
              class="w-full"
            />
          </ElFormItem>
          <ElFormItem :label="t('module_perf.presentationScore.col.aiRaw')">
            <ElInputNumber
              v-model="form.ai_raw_score"
              :min="0"
              :max="100"
              :step="0.01"
              :precision="2"
              class="w-full"
            />
          </ElFormItem>
          <ElFormItem :label="t('module_perf.presentationScore.col.aiTrimmed')">
            <ElInputNumber
              v-model="form.ai_trimmed_score"
              :min="0"
              :max="100"
              :step="0.01"
              :precision="2"
              class="w-full"
            />
          </ElFormItem>
        </div>

        <div class="auto-avg-box">
          <div>
            <div class="auto-avg-title">
              {{ t("module_perf.presentationScore.form.overallTitle") }}
            </div>
            <div class="formula">{{ t("module_perf.presentationScore.detail.formula") }}</div>
          </div>
          <div class="auto-avg-value">{{ formatScore(overallPreview) }}</div>
        </div>

        <ElFormItem :label="t('module_perf.presentationScore.col.remark')" class="mt-3">
          <ElInput
            v-model="form.remark"
            type="textarea"
            :rows="2"
            :placeholder="t('module_perf.presentationScore.form.remarkPlaceholder')"
          />
        </ElFormItem>
      </ElForm>
      <template #footer>
        <ElButton @click="formVisible = false">{{ t("common.cancel") }}</ElButton>
        <ElButton type="primary" :loading="saving" @click="handleSave">
          {{ t("module_perf.presentationScore.save") }}
        </ElButton>
      </template>
    </FaDialog>

    <FaDialog
      v-model="importVisible"
      :title="t('module_perf.presentationScore.import')"
      width="560px"
      @close="importVisible = false"
    >
      <div class="flex flex-col gap-3">
        <ElAlert
          type="info"
          :closable="false"
          show-icon
          :title="t('module_perf.presentationScore.importHint')"
        />
        <div class="flex justify-end">
          <ElButton link type="primary" :icon="Download" @click="handleDownloadTemplate">
            {{ t("module_perf.presentationScore.downloadTemplate") }}
          </ElButton>
        </div>
        <ElUpload
          drag
          :auto-upload="false"
          :limit="1"
          accept=".xlsx,.csv"
          :on-change="handleImportFile"
          :on-remove="() => (importFile = null)"
        >
          <ElIcon class="el-icon--upload"><UploadFilled /></ElIcon>
          <div class="el-upload__text">{{ t("module_perf.presentationScore.importDrop") }}</div>
        </ElUpload>
        <div v-if="importResult" class="text-sm">
          {{
            t("module_perf.presentationScore.importResult", {
              created: importResult.created,
              updated: importResult.updated,
              skipped: importResult.skipped.length,
            })
          }}
        </div>
      </div>
      <template #footer>
        <ElButton @click="importVisible = false">{{ t("common.cancel") }}</ElButton>
        <ElButton type="primary" :loading="importing" :disabled="!importFile" @click="handleImport">
          {{ t("module_perf.presentationScore.importConfirm") }}
        </ElButton>
      </template>
    </FaDialog>

    <FaDialog
      v-model="detailVisible"
      :title="t('module_perf.presentationScore.detailTitle')"
      width="620px"
      @close="detailVisible = false"
    >
      <div v-if="detailItem" class="flex flex-col gap-3">
        <ElDescriptions :column="2" border size="small">
          <ElDescriptionsItem :label="t('module_perf.presentationScore.col.presenter')">{{
            detailItem.presenter_name || "—"
          }}</ElDescriptionsItem>
          <ElDescriptionsItem :label="t('module_perf.presentationScore.col.dept')">{{
            detailItem.dept_name || "—"
          }}</ElDescriptionsItem>
          <ElDescriptionsItem :label="t('module_perf.presentationScore.col.org')">{{
            detailItem.contract_org_name || "—"
          }}</ElDescriptionsItem>
          <ElDescriptionsItem :label="t('module_perf.presentationScore.col.overall')">
            <b>{{ formatScore(detailItem.overall_avg_score) }}</b>
          </ElDescriptionsItem>
        </ElDescriptions>
        <ElTable :data="detailRows(detailItem)" size="small" border>
          <ElTableColumn
            prop="dimension"
            :label="t('module_perf.presentationScore.detail.dimension')"
            min-width="140"
          />
          <ElTableColumn
            prop="raw"
            :label="t('module_perf.presentationScore.detail.raw')"
            width="100"
            align="right"
          />
          <ElTableColumn
            prop="trimmed"
            :label="t('module_perf.presentationScore.detail.trimmed')"
            width="110"
            align="right"
          />
        </ElTable>
        <div class="text-xs text-(--el-text-color-secondary)">
          {{ t("module_perf.presentationScore.detail.formula") }}
        </div>
        <ElDescriptions :column="1" border size="small">
          <ElDescriptionsItem :label="t('module_perf.presentationScore.col.remark')">{{
            detailItem.remark || "—"
          }}</ElDescriptionsItem>
          <ElDescriptionsItem :label="t('module_perf.presentationScore.detail.sync')">
            {{
              detailItem.status === "recorded"
                ? t("module_perf.presentationScore.detail.synced")
                : t("module_perf.presentationScore.detail.pending")
            }}
          </ElDescriptionsItem>
        </ElDescriptions>
      </div>
    </FaDialog>
  </div>
</template>

<script setup lang="ts">
import "../review-layout.scss";
import FaCard from "@/components/cards/fa-card/index.vue";
import FaStatsCard from "@/components/cards/fa-stats-card/index.vue";

defineOptions({
  name: "ModulePerfPresentationScore",
  inheritAttrs: false,
});

import { Download, Plus, Upload, UploadFilled } from "@element-plus/icons-vue";
import type { UploadFile } from "element-plus";
import { ElMessage } from "element-plus";
import download from "@/utils/download";
import * as XLSX from "xlsx";
import { useUserStore } from "@stores";
import PerfReviewAPI, {
  type PerfPresentationImportResult,
  type PerfPresentationScoreItem,
  type PerfPresentationScorePayload,
  type PerfPresentationStats,
} from "@/api/module_perf/review";
import FaDialog from "@/components/modal/fa-dialog/index.vue";
import { orgTypeLabel } from "../org-type";
import { useReviewOptions } from "../useReviewOptions";

const { t } = useI18n();
const userStore = useUserStore();

const isAdmin = computed(() => Boolean(userStore.basicInfo.admin_privilege));
const {
  periods,
  depts,
  loading: optionsLoading,
  loadOptions,
  defaultPeriodCode,
  periodLabel,
} = useReviewOptions();
const periodCode = ref("");
const orgType = ref("");
const deptId = ref<number>();
const keyword = ref("");
const initialized = ref(false);
const list = ref<PerfPresentationScoreItem[]>([]);
const stats = ref<PerfPresentationStats>({
  total_orgs: 0,
  recorded: 0,
  average_score: 0,
  missing: 0,
});
const loading = ref(false);
const error = ref(false);
const exporting = ref(false);
const saving = ref(false);
const importing = ref(false);
const formVisible = ref(false);
const detailVisible = ref(false);
const importVisible = ref(false);
const detailItem = ref<PerfPresentationScoreItem>();
const importFile = ref<File | null>(null);
const importResult = ref<PerfPresentationImportResult>();

const form = reactive<{
  id?: number;
  dept_id?: number;
  presenter_name: string;
  goal_raw_score?: number;
  team_raw_score?: number;
  ai_raw_score?: number;
  goal_trimmed_score?: number;
  team_trimmed_score?: number;
  ai_trimmed_score?: number;
  remark: string;
}>({
  presenter_name: "",
  remark: "",
});

const orgTypes = computed(() =>
  [...new Set(depts.value.map((dept) => dept.dept_type).filter(Boolean))].map((value) => ({
    value,
    label: orgTypeLabel(value),
  }))
);
const recordRate = computed(() =>
  stats.value.total_orgs > 0
    ? ((stats.value.recorded / stats.value.total_orgs) * 100).toFixed(1)
    : "0.0"
);
const formTitle = computed(() =>
  form.id
    ? t("module_perf.presentationScore.editTitle")
    : t("module_perf.presentationScore.createTitle")
);
const selectedDept = computed(() => depts.value.find((dept) => dept.id === form.dept_id));
const selectedDeptName = computed(() => selectedDept.value?.name ?? "—");
const selectedOrgType = computed(() => selectedDept.value?.dept_type ?? "—");
const overallPreview = computed(() => {
  const total =
    Number(form.goal_trimmed_score ?? 0) +
    Number(form.team_trimmed_score ?? 0) +
    Number(form.ai_trimmed_score ?? 0);
  return total / 3;
});
const statCards = computed(() => [
  {
    key: "total",
    title: t("module_perf.presentationScore.statTotal"),
    value: stats.value.total_orgs,
    description: t("module_perf.presentationScore.statTotalHint"),
    color: "",
  },
  {
    key: "recorded",
    title: t("module_perf.presentationScore.statRecorded"),
    value: stats.value.recorded,
    description: t("module_perf.presentationScore.statRecordedRate", { rate: recordRate.value }),
    color: "var(--review-green)",
  },
  {
    key: "average",
    title: t("module_perf.presentationScore.statAverage"),
    value: formatScore(stats.value.average_score),
    description: t("module_perf.presentationScore.statAverageHint"),
    color: "var(--review-blue)",
  },
  {
    key: "missing",
    title: t("module_perf.presentationScore.statMissing"),
    value: stats.value.missing,
    description:
      stats.value.missing > 0
        ? t("module_perf.presentationScore.statMissingPending")
        : t("module_perf.presentationScore.statMissingDone"),
    color: stats.value.missing > 0 ? "var(--review-amber)" : "var(--review-green)",
  },
]);

function formatScore(value?: number | string | null) {
  const num = Number(value ?? 0);
  return Number.isFinite(num) ? num.toFixed(2) : "0.00";
}

function scoreCell(row: PerfPresentationScoreItem, key: keyof PerfPresentationScoreItem) {
  if (row.status === "pending") return "—";
  const value = row[key] as number | undefined;
  return value == null ? "—" : formatScore(value);
}

function detailRows(item: PerfPresentationScoreItem) {
  return [
    {
      dimension: t("module_perf.presentationScore.detail.goal"),
      raw: formatScore(item.goal_raw_score),
      trimmed: formatScore(item.goal_trimmed_score),
    },
    {
      dimension: t("module_perf.presentationScore.detail.team"),
      raw: formatScore(item.team_raw_score),
      trimmed: formatScore(item.team_trimmed_score),
    },
    {
      dimension: t("module_perf.presentationScore.detail.ai"),
      raw: formatScore(item.ai_raw_score),
      trimmed: formatScore(item.ai_trimmed_score),
    },
    {
      dimension: t("module_perf.presentationScore.detail.overall"),
      raw: "—",
      trimmed: formatScore(item.overall_avg_score),
    },
  ];
}

function resetForm() {
  Object.assign(form, {
    id: undefined,
    dept_id: undefined,
    presenter_name: "",
    goal_raw_score: undefined,
    team_raw_score: undefined,
    ai_raw_score: undefined,
    goal_trimmed_score: undefined,
    team_trimmed_score: undefined,
    ai_trimmed_score: undefined,
    remark: "",
  });
  importResult.value = undefined;
  importFile.value = null;
}

function openCreate() {
  resetForm();
  formVisible.value = true;
}

function openEdit(row: PerfPresentationScoreItem) {
  resetForm();
  form.id = row.id;
  form.dept_id = row.dept_id;
  form.presenter_name = row.presenter_name ?? "";
  form.goal_raw_score = row.goal_raw_score;
  form.team_raw_score = row.team_raw_score;
  form.ai_raw_score = row.ai_raw_score;
  form.goal_trimmed_score = row.goal_trimmed_score;
  form.team_trimmed_score = row.team_trimmed_score;
  form.ai_trimmed_score = row.ai_trimmed_score;
  form.remark = row.remark ?? "";
  formVisible.value = true;
}

function handleDeptChange(deptId: number) {
  const dept = depts.value.find((item) => item.id === deptId);
  if (dept?.head_name) form.presenter_name = dept.head_name;
}

function openDetail(row: PerfPresentationScoreItem) {
  detailItem.value = row;
  detailVisible.value = true;
}

function handleImportFile(file: UploadFile) {
  importFile.value = file.raw ?? null;
}

function handleDownloadTemplate() {
  const rows = [
    [
      "述职人",
      "部门",
      "签约组织",
      "目标达成分",
      "目标达成分(去极值)",
      "组织与团队建设分",
      "组织与团队建设分(去极值)",
      "AI建设分",
      "AI建设分(去极值)",
      "备注",
    ],
  ];
  const sheet = XLSX.utils.aoa_to_sheet(rows);
  const book = XLSX.utils.book_new();
  XLSX.utils.book_append_sheet(book, sheet, "述职得分");
  XLSX.writeFile(book, "述职得分导入模板.xlsx");
}

async function loadList() {
  if (!periodCode.value) return;
  loading.value = true;
  error.value = false;
  try {
    const res = await PerfReviewAPI.listPresentationScore({
      period_code: periodCode.value,
      dept_id: deptId.value,
      org_type: orgType.value || undefined,
      keyword: keyword.value || undefined,
    });
    list.value = res.data.data ?? [];
  } catch {
    error.value = true;
  } finally {
    loading.value = false;
  }
}

async function loadStats() {
  if (!periodCode.value) return;
  try {
    const res = await PerfReviewAPI.statsPresentationScore({ period_code: periodCode.value });
    stats.value = res.data.data ?? { total_orgs: 0, recorded: 0, average_score: 0, missing: 0 };
  } finally {
    // stats loading shares the table spinner
  }
}

async function loadAll() {
  await Promise.all([loadList(), loadStats()]);
}

async function handleSave() {
  if (saving.value || !form.dept_id) return;
  if (!form.presenter_name.trim()) {
    ElMessage.warning(t("module_perf.presentationScore.presenterRequired"));
    return;
  }
  saving.value = true;
  try {
    const payload: PerfPresentationScorePayload = {
      dept_id: form.dept_id,
      period_code: periodCode.value,
      presenter_name: form.presenter_name,
      goal_raw_score: form.goal_raw_score ?? null,
      team_raw_score: form.team_raw_score ?? null,
      ai_raw_score: form.ai_raw_score ?? null,
      goal_trimmed_score: form.goal_trimmed_score ?? null,
      team_trimmed_score: form.team_trimmed_score ?? null,
      ai_trimmed_score: form.ai_trimmed_score ?? null,
      remark: form.remark,
    };
    await PerfReviewAPI.savePresentationScore(payload);
    ElMessage.success(t("module_perf.presentationScore.saveSuccess"));
    formVisible.value = false;
    await loadAll();
  } finally {
    saving.value = false;
  }
}

async function handleDelete(row: PerfPresentationScoreItem) {
  if (!row.id) return;
  try {
    await confirmAction(
      t("module_perf.presentationScore.deleteConfirm", {
        name: row.presenter_name || row.dept_name,
      })
    );
  } catch {
    return;
  }
  await PerfReviewAPI.deletePresentationScore(row.id);
  ElMessage.success(t("module_perf.presentationScore.deleteSuccess"));
  await loadAll();
}

async function handleImport() {
  if (!importFile.value || importing.value) return;
  importing.value = true;
  try {
    const res = await PerfReviewAPI.importPresentationScore(periodCode.value, importFile.value);
    importResult.value = res.data.data;
    ElMessage.success(t("module_perf.presentationScore.importSuccess"));
    await loadAll();
  } finally {
    importing.value = false;
  }
}

async function handleExport() {
  if (exporting.value) return;
  exporting.value = true;
  try {
    const res = await PerfReviewAPI.exportPresentationScore({
      period_code: periodCode.value,
      dept_id: deptId.value,
      org_type: orgType.value || undefined,
      keyword: keyword.value || undefined,
    });
    const stamp = new Date().toISOString().slice(0, 19).replace(/[-:T]/g, "");
    download.saveAs(new Blob([res.data]), `述职情况汇总_${stamp}.xlsx`);
    ElMessage.success(t("module_perf.presentationScore.exportSuccess"));
  } catch {
    ElMessage.error(t("module_perf.presentationScore.exportFailed"));
  } finally {
    exporting.value = false;
  }
}

onMounted(async () => {
  await loadOptions();
  periodCode.value = defaultPeriodCode();
  await nextTick();
  initialized.value = true;
  await loadAll();
});

const debouncedLoad = useDebounceFn(loadAll, 300);

watch([periodCode, orgType, deptId], () => {
  if (initialized.value) void loadAll();
});

watch(keyword, () => {
  if (initialized.value) void debouncedLoad();
});
</script>

<style scoped>
.page-header {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  align-items: flex-end;
  justify-content: space-between;
}

.page-header h1 {
  display: flex;
  gap: 8px;
  align-items: center;
  margin: 0;
  font-size: 20px;
  font-weight: 600;
}

.page-header p {
  max-width: 1100px;
  margin: 2px 0 0;
  font-size: 13px;
  color: var(--el-text-color-secondary, #909399);
}

.role-pill {
  padding: 2px 8px;
  font-size: 11.5px;
  font-weight: 500;
  border-radius: 999px;
}

.role-pill.admin {
  color: var(--review-blue);
  background: var(--review-blue-bg);
}

.role-pill.readonly {
  color: var(--el-text-color-regular);
  background: var(--review-muted);
}

.header-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.filter-select {
  width: 170px;
}

.period-select {
  width: 210px;
}

.filter-select.wide {
  width: 220px;
}

.filter-search {
  width: 220px;
}

.sync-tip {
  margin-left: auto;
  font-size: 12px;
  color: var(--el-text-color-secondary, #909399);
}

.table-card {
  overflow: hidden;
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
  padding: 10px;
  vertical-align: middle;
  border-bottom: 1px solid var(--el-border-color-lighter);
}

tbody tr:hover td {
  background: var(--review-header);
}

tbody tr.pending-row td {
  background: var(--review-amber-bg);
}

.num {
  text-align: right;
}

.raw {
  color: var(--el-text-color-regular);
}

.trimmed {
  color: var(--review-blue);
}

.avg-col strong {
  font-size: 14px;
  color: var(--review-blue);
}

.org-chip {
  display: inline-block;
  padding: 1px 7px;
  font-size: 12px;
  color: var(--el-text-color-regular);
  white-space: nowrap;
  background: var(--review-muted);
  border-radius: 4px;
}

.remark-col {
  max-width: 240px;
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: 12px;
  color: var(--el-text-color-secondary, #606266);
  white-space: nowrap;
}

.ops-cell {
  white-space: nowrap;
}

.empty-cell {
  padding: 36px 16px;
  color: var(--el-text-color-secondary, #909399);
  text-align: center;
}

.table-footer {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  justify-content: space-between;
  padding: 9px 14px;
  font-size: 12px;
  color: var(--el-text-color-secondary, #909399);
  background: var(--review-header);
  border-top: 1px solid var(--el-border-color, #e4e7ed);
}

.form-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 0 18px;
}

.presentation-form :deep(.el-form-item) {
  margin-bottom: 12px;
}

.presentation-form :deep(.el-input-number) {
  width: 100%;
}

.presentation-form :deep(.el-form-item__label) {
  height: auto;
  margin-bottom: 4px;
  line-height: 1.5;
}

@media (width <= 660px) {
  .form-grid {
    grid-template-columns: minmax(0, 1fr);
  }

  .auto-avg-box {
    flex-wrap: wrap;
  }
}

.auto-avg-box {
  display: flex;
  gap: 12px;
  align-items: center;
  justify-content: space-between;
  padding: 12px 16px;
  margin: 4px 0 14px;
  color: var(--review-blue);
  background: var(--review-blue-bg);
  border: 1px solid color-mix(in srgb, var(--review-blue) 35%, var(--review-surface));
  border-radius: 8px;
}

.auto-avg-title {
  font-weight: 600;
}

.formula {
  margin-top: 2px;
  font-size: 12px;
  color: var(--review-blue);
}

.auto-avg-value {
  font-size: 24px;
  font-weight: 700;
  color: var(--review-blue);
}

.tag {
  display: inline-block;
  padding: 2px 8px;
  font-size: 12px;
  font-weight: 500;
  border-radius: 4px;
}

.tag-wait {
  color: var(--review-amber);
  background: var(--review-amber-bg);
}

@media (width <= 1200px) {
  .sync-tip {
    margin-left: 0;
  }
}
</style>
