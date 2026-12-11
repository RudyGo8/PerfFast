<!--
  组织绩效汇总（P7.5，1210 评审口径）：
  - COO / CEO 并行签批进度条 + 4 张统计卡 + 25 列分组宽表；
  - ③④ 与 PBC 拟定由 COO/管理员行内编辑，⑤ 与 PBC 最终结果由 CEO/管理员行内编辑；
  - 双方签批后自动归档，归档后全表只读。
-->
<template>
  <div class="summary-page">
    <div class="page-header">
      <div>
        <h1>
          {{ t("module_perf.perfSummary.title") }}
          <span class="role-pill" :class="rolePillClass">{{ rolePillText }}</span>
        </h1>
        <p>{{ t("module_perf.perfSummary.pageDesc") }}</p>
      </div>
      <ElButton :icon="Download" :loading="exporting" @click="handleExport">
        {{ t("module_perf.perfSummary.export") }}
      </ElButton>
    </div>

    <div class="signoff-bar">
      <div class="signoff-flow">
        <div class="sign-node" :class="{ done: cooSigned }">
          <div class="sign-dot">{{ cooSigned ? "✓" : "1" }}</div>
          <div class="sign-meta">
            <div class="name">{{ cooNodeText }}</div>
            <div class="status">
              {{
                cooSigned
                  ? t("module_perf.perfSummary.signedAt", { time: formatSignTime(cooTime) })
                  : t("module_perf.perfSummary.cooSignHint")
              }}
            </div>
          </div>
        </div>
        <span class="sign-sep">∥</span>
        <div class="sign-node" :class="{ done: ceoSigned }">
          <div class="sign-dot">{{ ceoSigned ? "✓" : "2" }}</div>
          <div class="sign-meta">
            <div class="name">{{ ceoNodeText }}</div>
            <div class="status">
              {{
                ceoSigned
                  ? t("module_perf.perfSummary.signedAt", { time: formatSignTime(ceoTime) })
                  : t("module_perf.perfSummary.ceoSignHint")
              }}
            </div>
          </div>
        </div>
        <span class="sign-sep">→</span>
        <div class="sign-node" :class="{ archived: archived }">
          <div class="sign-dot">{{ archived ? "★" : "3" }}</div>
          <div class="sign-meta">
            <div class="name">{{ t("module_perf.perfSummary.archiveNode") }}</div>
            <div class="status">
              {{
                archived
                  ? t("module_perf.perfSummary.archiveDone")
                  : t("module_perf.perfSummary.archiveHint")
              }}
            </div>
          </div>
        </div>
      </div>
      <div class="signoff-actions">
        <ElButton
          v-if="showCooSign"
          type="primary"
          :loading="signing === 'coo'"
          @click="openSign('coo')"
        >
          {{ t("module_perf.perfSummary.cooSign") }}
        </ElButton>
        <ElButton
          v-if="showCeoSign"
          type="primary"
          :loading="signing === 'ceo'"
          @click="openSign('ceo')"
        >
          {{ t("module_perf.perfSummary.ceoSign") }}
        </ElButton>
      </div>
    </div>

    <div class="stats-grid">
      <div class="stat-card">
        <div class="label">{{ t("module_perf.perfSummary.cardTotal") }}</div>
        <div class="value">{{ list.length }}</div>
        <div class="sub">{{ totalHint }}</div>
      </div>
      <div class="stat-card">
        <div class="label">{{ t("module_perf.perfSummary.cardAverage") }}</div>
        <div class="value purple">{{ averageFinal }}</div>
        <div class="sub">{{ t("module_perf.perfSummary.cardAverageHintShort") }}</div>
      </div>
      <div class="stat-card">
        <div class="label">{{ t("module_perf.perfSummary.cardPbc") }}</div>
        <div class="pbc-dist">
          <span
            v-for="item in pbcCounts"
            :key="item.grade"
            class="pbc-chip"
            :class="`pbc-${pbcClass(item.grade)}`"
          >
            {{ item.grade }}: {{ item.count }}
          </span>
        </div>
        <div class="sub">{{ t("module_perf.perfSummary.cardPbcHintShort") }}</div>
      </div>
      <div class="stat-card">
        <div class="label">{{ t("module_perf.perfSummary.cardSignFull") }}</div>
        <div class="value" :class="{ green: archived }">
          {{ (cooSigned ? 1 : 0) + (ceoSigned ? 1 : 0) }} / 2
        </div>
        <div class="sub">
          {{
            archived
              ? t("module_perf.perfSummary.archiveDoneShort")
              : t("module_perf.perfSummary.cardSignHintShort")
          }}
        </div>
      </div>
    </div>

    <div class="filter-card">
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
          :placeholder="t('module_perf.perfSummary.filterDeptType')"
        >
          <ElOption
            v-for="item in ORG_TYPE_OPTIONS"
            :key="item.value"
            :label="item.label"
            :value="item.value"
          />
        </ElSelect>
        <ElSelect
          v-model="emtName"
          class="filter-select"
          clearable
          :placeholder="t('module_perf.perfSummary.filterEmt')"
        >
          <ElOption v-for="name in emtOptions" :key="name" :label="name" :value="name" />
        </ElSelect>
        <ElSelect
          v-model="pbcFilter"
          class="filter-select"
          :placeholder="t('module_perf.perfSummary.filterPbc')"
        >
          <ElOption
            v-for="item in pbcFilterOptions"
            :key="item.value"
            :label="item.label"
            :value="item.value"
          />
        </ElSelect>
        <ElInput
          v-model="keyword"
          clearable
          class="filter-search"
          :placeholder="t('module_perf.perfSummary.searchPlaceholder')"
          @keyup.enter="loadAll"
          @clear="loadAll"
        />
        <div class="legend-bar">
          <span><i class="legend-dot base" />{{ t("module_perf.perfSummary.legendBase") }}</span>
          <span><i class="legend-dot coo" />{{ t("module_perf.perfSummary.legendCoo") }}</span>
          <span><i class="legend-dot ceo" />{{ t("module_perf.perfSummary.legendCeo") }}</span>
          <span><i class="legend-dot pbc" />{{ t("module_perf.perfSummary.legendPbc") }}</span>
        </div>
      </div>
    </div>

    <div class="wide-table-card">
      <div v-loading="loading" class="wide-table-wrap">
        <ElAlert v-if="error" type="error" :closable="false" show-icon class="m-3">
          <template #title>{{ t("module_perf.pageState.errorTitle") }}</template>
          <ElButton size="small" type="primary" plain class="mt-2" @click="loadAll">
            {{ t("module_perf.pageState.retry") }}
          </ElButton>
        </ElAlert>
        <div v-else-if="!loading && list.length === 0" class="empty-cell">
          {{ t("module_perf.perfSummary.empty") }}
        </div>
        <table v-else class="summary-table">
          <thead>
            <tr class="group-row">
              <th class="grp-base sticky-1" colspan="2">
                {{ t("module_perf.perfSummary.fixedGroup") }}
              </th>
              <th class="grp-base" colspan="13">{{ t("module_perf.perfSummary.groupBase") }}</th>
              <th class="grp-coo" colspan="6">{{ t("module_perf.perfSummary.groupCoo") }}</th>
              <th class="grp-ceo" colspan="2">{{ t("module_perf.perfSummary.groupCeo") }}</th>
              <th class="grp-pbc" colspan="2">{{ t("module_perf.perfSummary.groupPbc") }}</th>
            </tr>
            <tr class="col-row">
              <th class="grp-base sticky-1">{{ t("module_perf.perfSummary.col.dept") }}</th>
              <th class="grp-base sticky-2">{{ t("module_perf.perfSummary.col.assessee") }}</th>
              <th class="grp-base">{{ t("module_perf.perfSummary.col.deptType") }}</th>
              <th class="grp-base">{{ t("module_perf.perfSummary.col.range") }}</th>
              <th class="grp-base">{{ t("module_perf.perfSummary.col.emt") }}</th>
              <th class="grp-base num">{{ t("module_perf.perfSummary.col.overallAvg") }}</th>
              <th class="grp-base">{{ t("module_perf.perfSummary.col.contractScore") }}</th>
              <th class="grp-base num">{{ t("module_perf.perfSummary.col.contractFinal") }}</th>
              <th class="grp-base num">{{ t("module_perf.perfSummary.col.initialRank") }}</th>
              <th class="grp-base num">{{ t("module_perf.perfSummary.col.noTeamScore") }}</th>
              <th class="grp-base num">{{ t("module_perf.perfSummary.col.noTeamRank") }}</th>
              <th class="grp-base">{{ t("module_perf.perfSummary.col.note") }}</th>
              <th class="grp-base num">{{ t("module_perf.perfSummary.col.leveling") }}</th>
              <th class="grp-base num">{{ t("module_perf.perfSummary.col.accelerated") }}</th>
              <th class="grp-base num">{{ t("module_perf.perfSummary.col.emtCalibrated") }}</th>

              <th class="grp-coo num">{{ t("module_perf.perfSummary.col.teamAdjust") }}</th>
              <th class="grp-coo num">{{ t("module_perf.perfSummary.col.aiAdjust") }}</th>
              <th class="grp-coo num">{{ t("module_perf.perfSummary.col.cooTotal") }}</th>
              <th class="grp-coo num">{{ t("module_perf.perfSummary.col.cooFinal") }}</th>
              <th class="grp-coo num">{{ t("module_perf.perfSummary.col.orgCalibrated") }}</th>
              <th class="grp-coo num">{{ t("module_perf.perfSummary.col.orgDirect") }}</th>

              <th class="grp-ceo num">{{ t("module_perf.perfSummary.col.ceoAdjust") }}</th>
              <th class="grp-ceo num">{{ t("module_perf.perfSummary.col.final") }}</th>

              <th class="grp-pbc">{{ t("module_perf.perfSummary.col.pbcProposed") }}</th>
              <th class="grp-pbc">{{ t("module_perf.perfSummary.col.pbcFinal") }}</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in list" :key="row.id">
              <td class="sticky-1">
                <strong>{{ row.dept_name }}</strong>
              </td>
              <td class="sticky-2">{{ row.head_name || "—" }}</td>
              <td>
                <span class="type-badge" :class="{ bu: row.org_type === '经营体' }">{{
                  orgTypeLabel(row.org_type) || "—"
                }}</span>
              </td>
              <td>{{ row.org_score_range || "—" }}</td>
              <td>{{ row.emt_name || "—" }}</td>
              <td class="num overall-avg">{{ formatScore(row.overall_avg_score) }}</td>
              <td>
                <div class="note-cell" :title="row.contract_score_note || ''">
                  {{ formatScore(row.contract_final_score) }}
                  <div v-if="row.contract_score_note" class="cell-note">
                    {{ row.contract_score_note }}
                  </div>
                </div>
              </td>
              <td class="num">{{ formatScore(row.contract_final_score) }}</td>
              <td class="num">{{ row.initial_rank ?? "—" }}</td>
              <td class="num">{{ formatScore(row.no_team_score) }}</td>
              <td class="num">{{ row.no_team_rank ?? "—" }}</td>
              <td>
                <div class="note-cell" :title="row.special_note || ''">
                  {{ row.special_note || "—" }}
                </div>
              </td>
              <td class="num">{{ coef(row.performance_leveling) }}</td>
              <td class="num strong">{{ coef(row.accelerated_score) }}</td>
              <td class="num">{{ coef(row.emt_calibrated_score) }}</td>

              <td class="num col-coo">
                <ElInputNumber
                  v-if="canEditCoo && !row.archived"
                  v-model="row.team_adjust"
                  :step="0.01"
                  :precision="2"
                  :controls="false"
                  size="small"
                  class="cell-input"
                  @change="saveRow(row)"
                />
                <span v-else>{{ formatScore(row.team_adjust) }}</span>
              </td>
              <td class="num col-coo">
                <ElInputNumber
                  v-if="canEditCoo && !row.archived"
                  v-model="row.ai_adjust"
                  :step="0.01"
                  :precision="2"
                  :controls="false"
                  size="small"
                  class="cell-input"
                  @change="saveRow(row)"
                />
                <span v-else>{{ formatScore(row.ai_adjust) }}</span>
              </td>
              <td class="num col-coo calc-strong calc-coo">
                {{ coef(row.coo_total_score) }}
                <span v-if="row.coo_capped" class="cap-tag">{{
                  t("module_perf.perfSummary.capped")
                }}</span>
              </td>
              <td class="num col-coo">{{ formatScore(row.coo_final_score) }}</td>
              <td class="num col-coo">
                <ElInputNumber
                  v-if="isAdmin && !row.archived"
                  v-model="row.org_calibrated_score"
                  :step="0.01"
                  :precision="4"
                  :min="0"
                  :max="3"
                  :controls="false"
                  size="small"
                  class="cell-input"
                  @change="saveRow(row)"
                />
                <span v-else>{{ coef(row.org_calibrated_score) }}</span>
              </td>
              <td class="num col-coo">{{ coef(row.org_direct_score) }}</td>

              <td class="num col-ceo">
                <ElInputNumber
                  v-if="canEditCeo && !row.archived"
                  v-model="row.ceo_adjust"
                  :step="0.01"
                  :precision="2"
                  :controls="false"
                  size="small"
                  class="cell-input ceo-input"
                  @change="saveRow(row)"
                />
                <span v-else>{{ formatScore(row.ceo_adjust) }}</span>
              </td>
              <td class="num col-ceo calc-strong calc-ceo">{{ coef(row.final_score) }}</td>

              <td class="col-pbc">
                <ElSelect
                  v-if="canEditCoo && !row.archived"
                  v-model="row.pbc_proposed"
                  size="small"
                  class="cell-select"
                  @change="saveRow(row)"
                >
                  <ElOption
                    v-for="grade in PBC_GRADES"
                    :key="grade"
                    :label="grade"
                    :value="grade"
                  />
                </ElSelect>
                <span v-else class="pbc-chip" :class="`pbc-${pbcClass(row.pbc_proposed || '-')}`">
                  {{ row.pbc_proposed || "-" }}
                </span>
              </td>
              <td class="col-pbc">
                <ElSelect
                  v-if="canEditCeo && !row.archived"
                  v-model="row.pbc_adjust"
                  size="small"
                  class="cell-select"
                  @change="saveRow(row)"
                >
                  <ElOption
                    v-for="grade in PBC_GRADES"
                    :key="grade"
                    :label="grade"
                    :value="grade"
                  />
                </ElSelect>
                <span v-else class="pbc-chip" :class="`pbc-${pbcClass(row.pbc_adjust || '-')}`">
                  {{ row.pbc_adjust || "-" }}
                </span>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <div class="table-footer">
        <span>{{ t("module_perf.perfSummary.tableFooter", { count: list.length }) }}</span>
        <span>{{ t("module_perf.perfSummary.tableFooterHint") }}</span>
      </div>
    </div>

    <ElDialog v-model="signVisible" :title="signTitle" width="480px">
      <p class="sign-desc">{{ signDesc }}</p>
      <ElInput
        v-model="signRemark"
        type="textarea"
        :rows="3"
        :placeholder="t('module_perf.perfSummary.signPlaceholder')"
      />
      <template #footer>
        <ElButton @click="signVisible = false">{{ t("common.cancel") }}</ElButton>
        <ElButton type="primary" :loading="!!signing" @click="handleSign">
          {{ t("module_perf.perfSummary.confirmSign") }}
        </ElButton>
      </template>
    </ElDialog>
  </div>
</template>

<script setup lang="ts">
defineOptions({
  name: "ModulePerfPerfSummary",
  inheritAttrs: false,
});

import { Download } from "@element-plus/icons-vue";
import { ElMessage } from "element-plus";
import download from "@/utils/download";
import { useUserStore } from "@stores";
import PerfReviewAPI, {
  type PerfSummaryItem,
  type PerfSummaryQuery,
} from "@/api/module_perf/review";
import { ORG_TYPE_OPTIONS, orgTypeLabel } from "../org-type";
import { useReviewOptions } from "../useReviewOptions";

const { t } = useI18n();
const userStore = useUserStore();

const PBC_GRADES = ["S", "A", "B+", "B", "C", "-"];

const isAdmin = computed(() => Boolean(userStore.basicInfo.admin_privilege));
const roleCodes = computed(() =>
  (userStore.basicInfo.roles ?? []).map((role) => String(role.code ?? ""))
);
const isCoo = computed(() => roleCodes.value.includes("coo"));
const isCeo = computed(() => roleCodes.value.includes("ceo"));
const canEditCoo = computed(() => isAdmin.value || isCoo.value);
const canEditCeo = computed(() => isAdmin.value || isCeo.value);

const pbcFilterOptions = computed(() => [
  { value: "", label: t("module_perf.perfSummary.filterPbc") },
  ...PBC_GRADES.map((grade) => ({ value: grade, label: grade })),
]);

const {
  periods,
  loading: optionsLoading,
  loadOptions,
  defaultPeriodCode,
  periodLabel,
} = useReviewOptions();
const periodCode = ref("");
const orgType = ref("");
const emtName = ref("");
const pbcFilter = ref("");
const keyword = ref("");
const initialized = ref(false);
const list = ref<PerfSummaryItem[]>([]);
const loading = ref(false);
const error = ref(false);
const exporting = ref(false);
const signing = ref<"coo" | "ceo" | "">("");
const signVisible = ref(false);
const signRemark = ref("");
const savingIds = ref(new Set<number>());

const archived = computed(() => list.value.length > 0 && list.value.every((row) => row.archived));
const cooSigned = computed(
  () => list.value.length > 0 && list.value.every((row) => row.coo_confirmed)
);
const ceoSigned = computed(
  () => list.value.length > 0 && list.value.every((row) => row.ceo_confirmed)
);
const cooTime = computed(() => list.value.find((row) => row.coo_reviewed_at)?.coo_reviewed_at);
const ceoTime = computed(() => list.value.find((row) => row.ceo_reviewed_at)?.ceo_reviewed_at);
const showCooSign = computed(
  () => !archived.value && !cooSigned.value && (isCoo.value || isAdmin.value)
);
const showCeoSign = computed(
  () => !archived.value && !ceoSigned.value && (isCeo.value || isAdmin.value)
);
const emtOptions = computed(
  () => [...new Set(list.value.map((row) => row.emt_name).filter(Boolean))] as string[]
);
const totalHint = computed(() => {
  const bu = list.value.filter((row) => row.org_type === "经营体").length;
  return t("module_perf.perfSummary.cardTotalBreakdown", { bu, non: list.value.length - bu });
});
const cooNodeText = computed(() => {
  const reviewer = list.value.find((row) => row.coo_reviewer_name)?.coo_reviewer_name;
  const name = reviewer || (isCoo.value ? userStore.basicInfo.name : "");
  return name
    ? `${t("module_perf.perfSummary.cooSignNode")} · ${name}`
    : t("module_perf.perfSummary.cooSignNode");
});
const ceoNodeText = computed(() => {
  const reviewer = list.value.find((row) => row.ceo_reviewer_name)?.ceo_reviewer_name;
  const name = reviewer || (isCeo.value ? userStore.basicInfo.name : "");
  return name
    ? `${t("module_perf.perfSummary.ceoSignNode")} · ${name}`
    : t("module_perf.perfSummary.ceoSignNode");
});
const averageFinal = computed(() => {
  const values = list.value
    .map((row) => Number(row.final_score ?? 0))
    .filter((value) => Number.isFinite(value));
  return values.length ? (values.reduce((a, b) => a + b, 0) / values.length).toFixed(3) : "--";
});
const pbcCounts = computed(() =>
  PBC_GRADES.map((grade) => ({
    grade,
    count: list.value.filter(
      (row) => (row.pbc_adjust || row.pbc_proposed || row.pbc_grade || "-") === grade
    ).length,
  })).filter((item) => item.grade !== "-" && (item.grade !== "S" || item.count > 0))
);
const rolePillText = computed(() => {
  const currentName = userStore.basicInfo.name || "";
  if (isCoo.value) return t("module_perf.perfSummary.rolePillCoo", { name: currentName });
  if (isCeo.value) return t("module_perf.perfSummary.rolePillCeo", { name: currentName });
  return t("module_perf.perfSummary.rolePillAdmin");
});
const rolePillClass = computed(() => (isCoo.value ? "coo" : isCeo.value ? "ceo" : "admin"));
const signTitle = computed(() =>
  signing.value === "coo"
    ? t("module_perf.perfSummary.cooSignTitle")
    : t("module_perf.perfSummary.ceoSignTitle")
);
const signDesc = computed(() =>
  signing.value === "coo"
    ? t("module_perf.perfSummary.cooSignDesc")
    : t("module_perf.perfSummary.ceoSignDesc")
);

function formatScore(value?: number | string | null) {
  const num = Number(value ?? 0);
  return Number.isFinite(num) ? num.toFixed(2) : "0.00";
}

function coef(value?: number | string | null) {
  if (value == null) return "—";
  const num = Number(value);
  return Number.isFinite(num) ? num.toFixed(3) : "—";
}

function pbcClass(grade: string) {
  return grade === "B+" ? "bp" : grade.toLowerCase();
}

function formatSignTime(value?: string | null) {
  if (!value) return "—";
  return new Date(value).toLocaleString("zh-CN", { hour12: false });
}

function buildSearch(): PerfSummaryQuery {
  return {
    period_code: periodCode.value,
    dept_type: orgType.value || undefined,
    emt_name: emtName.value || undefined,
    pbc_grade: pbcFilter.value || undefined,
    keyword: keyword.value || undefined,
    page_no: 1,
    page_size: 100,
  };
}

async function loadList() {
  if (!periodCode.value) return;
  loading.value = true;
  error.value = false;
  try {
    const res = await PerfReviewAPI.listSummary(buildSearch());
    list.value = res.data.data?.items ?? [];
  } catch {
    error.value = true;
  } finally {
    loading.value = false;
  }
}

async function loadAll() {
  await loadList();
}

async function saveRow(row: PerfSummaryItem) {
  if (!row.id || savingIds.value.has(row.id) || row.archived) return;
  savingIds.value.add(row.id);
  try {
    await PerfReviewAPI.calibrateSummary(row.id, {
      emt_adjust: Number(row.emt_adjust ?? 0),
      emt_adjust_reason: row.adjustment_records?.emtAdjust?.reason ?? "",
      team_adjust: Number(row.team_adjust ?? 0),
      team_adjust_reason: row.adjustment_records?.teamAdjust?.reason ?? "",
      ai_adjust: Number(row.ai_adjust ?? 0),
      ai_adjust_reason: row.adjustment_records?.aiAdjust?.reason ?? "",
      ceo_adjust: Number(row.ceo_adjust ?? 0),
      ceo_adjust_reason: row.adjustment_records?.ceoAdjust?.reason ?? "",
      coo_final_adjusted: row.coo_final_adjusted ?? null,
      coo_final_adjust_reason: row.adjustment_records?.cooFinalAdjust?.reason ?? "",
      org_calibrated_score: row.org_calibrated_score ?? null,
      org_calibrated_reason: row.adjustment_records?.orgCalibrated?.reason ?? "",
      special_note: row.special_note ?? "",
      pbc_proposed: row.pbc_proposed ?? null,
      pbc_adjust: row.pbc_adjust ?? null,
    });
    ElMessage.success(t("module_perf.perfSummary.saveSuccess"));
  } finally {
    savingIds.value.delete(row.id);
  }
}

function openSign(type: "coo" | "ceo") {
  signing.value = type;
  signRemark.value = "";
  signVisible.value = true;
}

async function handleSign() {
  if (!signing.value) return;
  const type = signing.value;
  try {
    if (type === "coo") await PerfReviewAPI.cooReviewSummary(periodCode.value, signRemark.value);
    else await PerfReviewAPI.ceoReviewSummary(periodCode.value, [], signRemark.value);
    ElMessage.success(t("module_perf.perfSummary.signSuccess"));
    signVisible.value = false;
    await loadList();
    if (list.value.length && list.value.every((row) => row.coo_confirmed && row.ceo_confirmed)) {
      ElMessage.success(t("module_perf.perfSummary.autoArchiveSuccess"));
    }
  } finally {
    signing.value = "";
  }
}

async function handleExport() {
  if (exporting.value) return;
  exporting.value = true;
  try {
    const res = await PerfReviewAPI.exportSummary(buildSearch());
    const stamp = new Date().toISOString().slice(0, 19).replace(/[-:T]/g, "");
    download.saveAs(new Blob([res.data]), `组织绩效汇总_${stamp}.xlsx`);
    ElMessage.success(t("module_perf.perfSummary.exportSuccess"));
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

watch([periodCode, orgType, pbcFilter, emtName], () => {
  if (initialized.value) void loadList();
});

watch(keyword, () => {
  if (initialized.value) void debouncedLoad();
});
</script>

<style scoped>
.summary-page {
  display: flex;
  flex-direction: column;
  gap: 14px;
  min-height: 100%;
  padding-bottom: 24px;
  font-size: 13.5px;
  color: var(--el-text-color-primary, #303133);
}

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
  max-width: 1150px;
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

.role-pill.coo {
  color: #2563eb;
  background: #eff6ff;
}

.role-pill.ceo {
  color: #7c3aed;
  background: #f3e8ff;
}

.role-pill.admin {
  color: #475569;
  background: #f1f5f9;
}

.signoff-bar {
  display: flex;
  flex-wrap: nowrap;
  gap: 12px;
  align-items: center;
  justify-content: space-between;
  padding: 14px 18px;
  background: #fff;
  border: 1px solid var(--el-border-color, #e4e7ed);
  border-radius: 8px;
}

.signoff-flow {
  display: flex;
  flex: 1;
  flex-wrap: nowrap;
  gap: 10px;
  align-items: center;
  min-width: 0;
}

.sign-node {
  display: flex;
  flex: 1 1 0;
  gap: 7px;
  align-items: center;
  min-width: 0;
  opacity: 0.72;
}

.sign-meta {
  min-width: 0;
  overflow: hidden;
}

.sign-meta .status {
  font-size: 10.5px;
  line-height: 1.35;
  white-space: normal;
}

.sign-node.done,
.sign-node.archived {
  opacity: 1;
}

.sign-dot {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 30px;
  height: 30px;
  font-weight: 700;
  color: #64748b;
  background: #f1f5f9;
  border-radius: 50%;
}

.sign-node.done .sign-dot {
  color: #16a34a;
  background: #dcfce7;
}

.sign-node.archived .sign-dot {
  color: #d97706;
  background: #fef3c7;
}

.sign-meta .name {
  font-size: 13px;
  font-weight: 600;
}

.sign-meta .status {
  font-size: 11.5px;
  color: var(--el-text-color-secondary, #909399);
}

.sign-sep {
  font-weight: 700;
  color: #94a3b8;
}

.signoff-actions {
  display: flex;
  flex-shrink: 0;
  gap: 8px;
}

.stats-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
}

.stat-card {
  padding: 12px 14px;
  background: #fff;
  border: 1px solid var(--el-border-color, #e4e7ed);
  border-radius: 8px;
}

.stat-card .label {
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: 12px;
  color: var(--el-text-color-secondary, #606266);
  white-space: nowrap;
}

.stat-card .value {
  margin-top: 2px;
  font-size: 24px;
  font-weight: 700;
}

.stat-card .value.purple {
  color: #7c3aed;
}

.stat-card .value.green {
  color: #16a34a;
}

.stat-card .sub {
  margin-top: 2px;
  font-size: 11.5px;
  color: var(--el-text-color-secondary, #909399);
}

.pbc-dist {
  display: flex;
  flex-wrap: wrap;
  gap: 5px;
  margin-top: 6px;
}

.pbc-chip {
  display: inline-block;
  padding: 1px 7px;
  font-size: 11.5px;
  font-weight: 600;
  border-radius: 4px;
}

.pbc-s {
  color: #7c3aed;
  background: #f3e8ff;
}

.pbc-a {
  color: #16a34a;
  background: #dcfce7;
}

.pbc-bp {
  color: #2563eb;
  background: #dbeafe;
}

.pbc-b {
  color: #475569;
  background: #f1f5f9;
}

.pbc-c {
  color: #dc2626;
  background: #fee2e2;
}

.filter-card {
  padding: 10px 14px;
  background: #fff;
  border: 1px solid var(--el-border-color, #e4e7ed);
  border-radius: 8px;
}

.filter-bar {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
}

.filter-select {
  width: 170px;
}

.period-select {
  width: 210px;
}

.filter-search {
  width: 220px;
}

.legend-bar {
  display: flex;
  gap: 12px;
  align-items: center;
  margin-left: auto;
  font-size: 11.5px;
  color: var(--el-text-color-secondary, #909399);
}

.legend-dot {
  display: inline-block;
  width: 8px;
  height: 8px;
  margin-right: 4px;
  border-radius: 50%;
}

.legend-dot.base {
  background: #cbd5e1;
}

.legend-dot.coo {
  background: #93c5fd;
}

.legend-dot.ceo {
  background: #c4b5fd;
}

.legend-dot.pbc {
  background: #fdba74;
}

.wide-table-card {
  overflow: hidden;
  background: #fff;
  border: 1px solid var(--el-border-color, #e4e7ed);
  border-radius: 8px;
}

.wide-table-wrap {
  overflow-x: auto;
}

.summary-table {
  width: 100%;
  min-width: 2800px;
  font-size: 12.5px;
  border-spacing: 0;
  border-collapse: separate;
}

.summary-table th,
.summary-table td {
  padding: 8px 9px;
  vertical-align: middle;
  white-space: nowrap;
  border-right: 1px solid #f8fafc;
  border-bottom: 1px solid #f1f5f9;
}

.summary-table thead th {
  font-weight: 600;
  color: var(--el-text-color-secondary, #606266);
  text-align: left;
  background: #f8fafc;
}

.summary-table th.num,
.summary-table td.num {
  text-align: right;
}

.group-row th {
  font-size: 12px;
  text-align: center;
}

.grp-base {
  background: #f8fafc;
}

.grp-coo {
  color: #1d4ed8;
  background: #eff6ff;
}

.grp-ceo {
  color: #6d28d9;
  background: #f5f3ff;
}

.grp-pbc {
  color: #c2410c;
  background: #fff7ed;
}

.sticky-1 {
  position: sticky;
  left: 0;
  z-index: 3;
  background: #fff;
}

.sticky-2 {
  position: sticky;
  left: 132px;
  z-index: 3;
  background: #fff;
}

thead .sticky-1,
thead .sticky-2 {
  z-index: 5;
}

tbody tr:hover td {
  background: #f8fafc;
}

tbody tr:hover .sticky-1,
tbody tr:hover .sticky-2 {
  background: #f8fafc;
}

.overall-avg {
  font-weight: 600;
  color: #0369a1;
}

.cell-note {
  max-width: 160px;
  margin-top: 2px;
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: 10.5px;
  color: var(--el-text-color-secondary, #909399);
}

.note-cell {
  max-width: 160px;
  overflow: hidden;
  text-overflow: ellipsis;
}

.type-badge {
  display: inline-block;
  padding: 1px 6px;
  font-size: 11.5px;
  color: #475569;
  background: #f1f5f9;
  border-radius: 4px;
}

.type-badge.bu {
  color: #2563eb;
  background: #eff6ff;
}

.col-coo {
  background: #f8fbff;
}

.col-ceo {
  background: #fcfbff;
}

.col-pbc {
  background: #fffcf8;
}

.calc-strong {
  font-weight: 700;
}

.calc-coo {
  color: #1d4ed8;
}

.calc-ceo {
  color: #6d28d9;
}

.cap-tag {
  display: inline-block;
  padding: 0 4px;
  margin-left: 3px;
  font-size: 10px;
  color: #dc2626;
  background: #fee2e2;
  border-radius: 3px;
}

.cell-input {
  width: 76px;
}

.cell-input :deep(.el-input__wrapper) {
  padding: 0 5px;
}

.ceo-input :deep(.el-input__inner) {
  font-weight: 600;
  color: #6d28d9;
}

.cell-select {
  width: 72px;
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
  background: #f8fafc;
  border-top: 1px solid var(--el-border-color, #e4e7ed);
}

.sign-desc {
  margin: 0 0 10px;
  font-size: 12.5px;
  color: var(--el-text-color-secondary, #606266);
}

@media (width <= 900px) {
  .signoff-bar {
    flex-wrap: wrap;
  }

  .signoff-flow {
    flex-wrap: wrap;
  }

  .stats-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .legend-bar {
    margin-left: 0;
  }
}
</style>
