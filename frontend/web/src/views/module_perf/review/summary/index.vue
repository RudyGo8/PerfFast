<!--
  组织绩效汇总（P7.5，1210 评审口径）：
  - COO / CEO 并行签批进度条 + 4 张统计卡 + 25 列分组宽表；
  - ③④ 与 PBC 拟定由 COO/管理员行内编辑，⑤ 与 PBC 最终结果由 CEO/管理员行内编辑；
  - 双方签批后自动归档，归档后全表只读。
-->
<template>
  <div class="review-page summary-page">
    <div class="page-header">
      <div>
        <h1>
          {{ t("module_perf.perfSummary.title") }}
          <span class="role-pill" :class="rolePillClass">{{ rolePillText }}</span>
        </h1>
        <p>{{ t("module_perf.perfSummary.pageDesc") }}</p>
      </div>
      <ElButton
        :icon="Download"
        :loading="exporting"
        :disabled="loading || !list.length"
        @click="handleExport"
      >
        {{ t("module_perf.perfSummary.export") }}
      </ElButton>
    </div>

    <FaCard class="signoff-bar">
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
          :loading="submitting && signing === 'coo'"
          @click="openSign('coo')"
        >
          {{ t("module_perf.perfSummary.cooSign") }}
        </ElButton>
        <ElButton
          v-if="showCeoSign"
          type="primary"
          :loading="submitting && signing === 'ceo'"
          @click="openSign('ceo')"
        >
          {{ t("module_perf.perfSummary.ceoSign") }}
        </ElButton>
      </div>
    </FaCard>

    <div class="stats-grid">
      <FaCard class="stat-card">
        <div class="fa-stat-label">{{ t("module_perf.perfSummary.cardTotal") }}</div>
        <div class="fa-stat-value">{{ list.length }}</div>
        <div class="fa-stat-caption">{{ totalHint }}</div>
      </FaCard>
      <FaCard class="stat-card">
        <div class="fa-stat-label">{{ t("module_perf.perfSummary.cardAverage") }}</div>
        <div class="fa-stat-value purple">{{ averageFinal }}</div>
        <div class="fa-stat-caption">{{ t("module_perf.perfSummary.cardAverageHintShort") }}</div>
      </FaCard>
      <FaCard class="stat-card">
        <div class="fa-stat-label">{{ t("module_perf.perfSummary.cardPbc") }}</div>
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
        <div class="fa-stat-caption">{{ t("module_perf.perfSummary.cardPbcHintShort") }}</div>
      </FaCard>
      <FaCard class="stat-card">
        <div class="fa-stat-label">{{ t("module_perf.perfSummary.cardSignFull") }}</div>
        <div class="fa-stat-value" :class="{ green: archived }">
          {{ (cooSigned ? 1 : 0) + (ceoSigned ? 1 : 0) }} / 2
        </div>
        <div class="fa-stat-caption">
          {{
            archived
              ? t("module_perf.perfSummary.archiveDoneShort")
              : t("module_perf.perfSummary.cardSignHintShort")
          }}
        </div>
      </FaCard>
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
    </FaCard>

    <FaCard class="wide-table-card">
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
              <td class="num overall-avg">
                {{ row.evaluated ? formatScore(row.overall_avg_score) : "—" }}
              </td>
              <td>
                <div class="note-cell" :title="row.contract_score_note || ''">
                  {{ row.evaluated ? formatScore(row.contract_final_score) : "—" }}
                  <div v-if="row.contract_score_note" class="cell-note">
                    {{ row.contract_score_note }}
                  </div>
                </div>
              </td>
              <td class="num">{{ row.evaluated ? formatScore(row.contract_final_score) : "—" }}</td>
              <td class="num">{{ row.initial_rank ?? "—" }}</td>
              <td class="num">{{ row.evaluated ? formatScore(row.no_team_score) : "—" }}</td>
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
                  v-if="canEditCoo && row.evaluated && !row.archived"
                  v-model="row.team_adjust"
                  :step="0.01"
                  :precision="2"
                  :controls="false"
                  size="small"
                  class="cell-input"
                  @change="saveRow(row)"
                />
                <span v-else>{{ row.evaluated ? formatScore(row.team_adjust) : "—" }}</span>
              </td>
              <td class="num col-coo">
                <ElInputNumber
                  v-if="canEditCoo && row.evaluated && !row.archived"
                  v-model="row.ai_adjust"
                  :step="0.01"
                  :precision="2"
                  :controls="false"
                  size="small"
                  class="cell-input"
                  @change="saveRow(row)"
                />
                <span v-else>{{ row.evaluated ? formatScore(row.ai_adjust) : "—" }}</span>
              </td>
              <td class="num col-coo calc-strong calc-coo">
                {{ coef(row.coo_total_score) }}
                <span v-if="row.coo_capped" class="cap-tag">{{
                  t("module_perf.perfSummary.capped")
                }}</span>
              </td>
              <td class="num col-coo">
                {{ row.evaluated ? formatScore(row.coo_final_score) : "—" }}
              </td>
              <td class="num col-coo">
                <ElInputNumber
                  v-if="isAdmin && row.evaluated && !row.archived"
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
                  v-if="canEditCeo && row.evaluated && !row.archived"
                  v-model="row.ceo_adjust"
                  :step="0.01"
                  :precision="2"
                  :controls="false"
                  size="small"
                  class="cell-input ceo-input"
                  @change="saveRow(row)"
                />
                <span v-else>{{ row.evaluated ? formatScore(row.ceo_adjust) : "—" }}</span>
              </td>
              <td class="num col-ceo calc-strong calc-ceo">{{ coef(row.final_score) }}</td>

              <td class="col-pbc">
                <ElSelect
                  v-if="canEditCoo && row.evaluated && !row.archived"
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
                  v-if="canEditCeo && row.evaluated && !row.archived"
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
    </FaCard>

    <FaDialog v-model="signVisible" :title="signTitle" width="480px">
      <p class="sign-desc">{{ signDesc }}</p>
      <ElInput
        v-model="signRemark"
        type="textarea"
        :rows="3"
        :placeholder="t('module_perf.perfSummary.signPlaceholder')"
      />
      <template #footer>
        <ElButton @click="signVisible = false">{{ t("common.cancel") }}</ElButton>
        <ElButton type="primary" :loading="submitting" @click="handleSign">
          {{ t("module_perf.perfSummary.confirmSign") }}
        </ElButton>
      </template>
    </FaDialog>
  </div>
</template>

<script setup lang="ts">
import "../review-layout.scss";
import FaCard from "@/components/cards/fa-card/index.vue";

defineOptions({
  name: "ModulePerfPerfSummary",
  inheritAttrs: false,
});

import { Download } from "@element-plus/icons-vue";
import { ElMessage } from "element-plus";
import FaDialog from "@/components/modal/fa-dialog/index.vue";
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
const submitting = ref(false);
const signing = ref<"coo" | "ceo" | "">("");
const signVisible = ref(false);
const signRemark = ref("");
const savingIds = ref(new Set<number>());

const signRows = ref<PerfSummaryItem[]>([]);
const archived = computed(
  () => signRows.value.length > 0 && signRows.value.every((row) => row.archived)
);
const cooSigned = computed(
  () => signRows.value.length > 0 && signRows.value.every((row) => row.coo_confirmed)
);
const ceoSigned = computed(
  () => signRows.value.length > 0 && signRows.value.every((row) => row.ceo_confirmed)
);
const cooTime = computed(() => signRows.value.find((row) => row.coo_reviewed_at)?.coo_reviewed_at);
const ceoTime = computed(() => signRows.value.find((row) => row.ceo_reviewed_at)?.ceo_reviewed_at);
const canSign = computed(
  () =>
    signRows.value.length > 0 &&
    !archived.value &&
    !loading.value &&
    !error.value &&
    !savingIds.value.size
);
const showCooSign = computed(() => canSign.value && !cooSigned.value && isCoo.value);
const showCeoSign = computed(() => canSign.value && !ceoSigned.value && isCeo.value);
const emtOptions = computed(
  () => [...new Set(list.value.map((row) => row.emt_name).filter(Boolean))] as string[]
);
const totalHint = computed(() => {
  const bu = list.value.filter((row) => row.org_type === "经营体").length;
  return t("module_perf.perfSummary.cardTotalBreakdown", { bu, non: list.value.length - bu });
});
const cooNodeText = computed(() => {
  const reviewer = signRows.value.find((row) => row.coo_reviewer_name)?.coo_reviewer_name;
  const name = reviewer || (isCoo.value ? userStore.basicInfo.name : "");
  return name
    ? `${t("module_perf.perfSummary.cooSignNode")} · ${name}`
    : t("module_perf.perfSummary.cooSignNode");
});
const ceoNodeText = computed(() => {
  const reviewer = signRows.value.find((row) => row.ceo_reviewer_name)?.ceo_reviewer_name;
  const name = reviewer || (isCeo.value ? userStore.basicInfo.name : "");
  return name
    ? `${t("module_perf.perfSummary.ceoSignNode")} · ${name}`
    : t("module_perf.perfSummary.ceoSignNode");
});
const averageFinal = computed(() => {
  const values = list.value
    .filter((row) => row.evaluated && row.final_score != null)
    .map((row) => Number(row.final_score))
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
  if (value == null) return "—";
  const num = Number(value);
  return Number.isFinite(num) ? num.toFixed(2) : "—";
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
    const query = buildSearch();
    const res = await PerfReviewAPI.listSummary(query);
    const items = res.data.data?.items ?? [];
    // 签批针对整周期，筛选表格不能改变签批状态。
    const filtered = query.dept_type || query.emt_name || query.pbc_grade || query.keyword;
    let rows = items;
    if (filtered || res.data.data?.has_next) {
      rows = [];
      let page = 1;
      while (true) {
        const batch = await PerfReviewAPI.listSummary({
          period_code: query.period_code,
          page_no: page++,
          page_size: 100,
          only_evaluated: true,
        });
        rows.push(...(batch.data.data?.items ?? []));
        if (!batch.data.data?.has_next || !batch.data.data.items.length) break;
      }
    }
    if (query.period_code !== periodCode.value) return;
    list.value = items;
    signRows.value = rows.filter((row) => row.evaluated);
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
    await loadList();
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
  if (!signing.value || submitting.value || !canSign.value) return;
  submitting.value = true;
  const type = signing.value;
  try {
    if (type === "coo") await PerfReviewAPI.cooReviewSummary(periodCode.value, signRemark.value);
    else await PerfReviewAPI.ceoReviewSummary(periodCode.value, [], signRemark.value);
    signVisible.value = false;
    await loadList();
    ElMessage.success(
      !error.value && archived.value
        ? t("module_perf.perfSummary.autoArchiveSuccess")
        : t("module_perf.perfSummary.signSuccess")
    );
  } finally {
    submitting.value = false;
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
  } catch {
    // 下载失败由 HTTP 拦截器显示具体错误，避免再次触发 Vue 全局异常。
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
  color: var(--review-blue);
  background: var(--review-blue-bg);
}

.role-pill.ceo {
  color: var(--review-purple);
  background: var(--review-purple-bg);
}

.role-pill.admin {
  color: var(--el-text-color-regular);
  background: var(--review-muted);
}

.signoff-bar {
  display: flex;
  flex-wrap: nowrap;
  gap: 12px;
  align-items: center;
  justify-content: space-between;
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
  color: var(--el-text-color-regular);
  background: var(--review-muted);
  border-radius: 50%;
}

.sign-node.done .sign-dot {
  color: var(--review-green);
  background: var(--review-green-bg);
}

.sign-node.archived .sign-dot {
  color: var(--review-amber);
  background: var(--review-amber-bg);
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
  color: var(--el-text-color-regular);
}

.signoff-actions {
  display: flex;
  flex-shrink: 0;
  gap: 8px;
}

.stat-card .fa-stat-value.purple {
  color: var(--review-purple);
}

.stat-card .fa-stat-value.green {
  color: var(--review-green);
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
  color: var(--review-purple);
  background: var(--review-purple-bg);
}

.pbc-a {
  color: var(--review-green);
  background: var(--review-green-bg);
}

.pbc-bp {
  color: var(--review-blue);
  background: var(--review-blue-bg);
}

.pbc-b {
  color: var(--el-text-color-regular);
  background: var(--review-muted);
}

.pbc-c {
  color: var(--review-red);
  background: var(--review-red-bg);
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
  border-right: 1px solid var(--el-border-color-lighter);
  border-bottom: 1px solid var(--el-border-color-lighter);
}

.summary-table thead th {
  font-weight: 600;
  color: var(--el-text-color-secondary, #606266);
  text-align: left;
  background: var(--review-header);
}

.summary-table th.num,
.summary-table td.num {
  text-align: right;
}

.group-row th {
  font-size: 12px;
  text-align: center;
}

.summary-table .group-row .grp-base {
  background: var(--review-header);
}

.summary-table .group-row .grp-coo {
  color: var(--review-blue);
  background: var(--review-blue-bg);
}

.summary-table .group-row .grp-ceo {
  color: var(--review-purple);
  background: var(--review-purple-bg);
}

.summary-table .group-row .grp-pbc {
  color: var(--review-orange);
  background: var(--review-orange-bg);
}

.sticky-1 {
  position: sticky;
  left: 0;
  z-index: 3;
  background: var(--review-surface);
}

.sticky-2 {
  position: sticky;
  left: 132px;
  z-index: 3;
  background: var(--review-surface);
}

thead .sticky-1,
thead .sticky-2 {
  z-index: 5;
}

tbody tr:hover td {
  background: var(--review-header);
}

tbody tr:hover .sticky-1,
tbody tr:hover .sticky-2 {
  background: var(--review-header);
}

.overall-avg {
  font-weight: 600;
  color: var(--review-blue);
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
  color: var(--el-text-color-regular);
  background: var(--review-muted);
  border-radius: 4px;
}

.type-badge.bu {
  color: var(--review-blue);
  background: var(--review-blue-bg);
}

.col-coo {
  background: color-mix(in srgb, var(--review-blue) 5%, var(--review-surface));
}

.col-ceo {
  background: color-mix(in srgb, var(--review-purple) 5%, var(--review-surface));
}

.col-pbc {
  background: color-mix(in srgb, var(--review-orange) 5%, var(--review-surface));
}

.calc-strong {
  font-weight: 700;
}

.calc-coo {
  color: var(--review-blue);
}

.calc-ceo {
  color: var(--review-purple);
}

.cap-tag {
  display: inline-block;
  padding: 0 4px;
  margin-left: 3px;
  font-size: 10px;
  color: var(--review-red);
  background: var(--review-red-bg);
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
  color: var(--review-purple);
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
  background: var(--review-header);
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

  .legend-bar {
    margin-left: 0;
  }
}
</style>
