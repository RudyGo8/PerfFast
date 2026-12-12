<!-- 考核排期：考核周期排期与阶段开关控制台（7 阶段排期、门禁开关、一键发起、催办规则与通知留痕） -->
<template>
  <div class="fa-full-height ops-page">
    <!-- 顶部周期切换与操作 -->
    <FaSearchBar
      v-if="!forbidden"
      :items="[{ key: 'period', label: t('module_perf.period.title') }]"
      :show-search="false"
      :show-reset="false"
      :show-expand="false"
    >
      <template #period>
        <ElSelect v-model="activePeriodId" :loading="periodLoading" @change="loadOverview">
          <ElOption
            v-for="period in periods"
            :key="period.id"
            :label="periodOptionLabel(period)"
            :value="Number(period.id)"
          />
        </ElSelect>
      </template>
      <template #actions>
        <ElButton
          v-if="canEdit && overview && !overview.is_current"
          link
          type="primary"
          @click="handleSetCurrent"
        >
          {{ t("module_perf.stage.setCurrent") }}
        </ElButton>
        <ElButton v-if="canEdit" type="primary" :icon="Plus" @click="handleAddPeriod">
          {{ t("module_perf.stage.newCycle") }}
        </ElButton>
      </template>
    </FaSearchBar>
    <!-- 无权访问 -->
    <ElEmpty v-if="forbidden" :description="t('module_perf.stage.forbiddenDesc')">
      <template #image>
        <FaSvgIcon icon="ri:lock-2-line" class="text-5xl text-(--el-color-danger)" />
      </template>
      <p class="text-base font-semibold text-(--el-color-danger)">
        {{ t("module_perf.stage.forbiddenTitle") }}
      </p>
    </ElEmpty>

    <template v-else-if="overview">
      <!-- 统计卡 -->
      <div class="ops-stats">
        <FaStatsCard
          compact
          tone="primary"
          :title="t('module_perf.stage.statCurrent')"
          :value="overview.period_code"
          :description="
            overview.active_names.length
              ? t('module_perf.stage.statActive', {
                  names: overview.active_names.map(stageNameByCode).join(' / '),
                })
              : t('module_perf.stage.statArchived')
          "
        />
        <FaStatsCard
          compact
          tone="info"
          :title="t('module_perf.stage.statSign')"
          :value="`${overview.signed_count} / ${overview.dept_total}`"
          :description="
            t('module_perf.stage.statSignRate', {
              rate: overview.dept_total
                ? Math.round((overview.signed_count * 100) / overview.dept_total)
                : 0,
            })
          "
        />
        <FaStatsCard
          compact
          tone="success"
          :title="t('module_perf.stage.statEnabled')"
          :value="`${overview.enabled_count} / ${overview.stages.length}`"
          :tip="t('module_perf.stage.statEnabledDesc')"
        />
        <FaStatsCard
          compact
          tone="warning"
          :title="t('module_perf.stage.statRemind')"
          :value="`${overview.remind_count} ${t('module_perf.stage.statRemindUnit')}`"
          :tip="t('module_perf.stage.statRemindDesc')"
        />
      </div>

      <!-- 三大一键发起（仅运营/管理员） -->
      <div v-if="canEdit" class="grid grid-cols-1 gap-(--fa-card-gap) lg:grid-cols-3">
        <FaCard
          v-for="(card, index) in launchCards"
          :key="card.kind"
          class="flex flex-col justify-between"
          :title="index + 1 + '. ' + card.title"
          :tip="card.description"
        >
          <template #actions>
            <ElTag :type="card.launchedAt ? 'success' : 'info'" size="small">{{
              t(card.launchedAt ? "module_perf.stage.launched" : "module_perf.stage.pendingLaunch")
            }}</ElTag>
          </template>
          <div
            class="flex items-center justify-between gap-2 border-t border-dashed border-(--el-border-color-light) pt-2"
          >
            <span class="fa-stat-caption">
              {{
                card.launchedAt
                  ? t("module_perf.stage.lastLaunch", { time: card.launchedAt })
                  : t("module_perf.stage.neverLaunched")
              }}
            </span>
            <ElButton type="primary" @click="openLaunch(card.kind)">{{ card.title }}</ElButton>
          </div>
        </FaCard>
      </div>
      <!-- 7 阶段全景进度 -->
      <div class="grid grid-cols-2 gap-(--fa-card-gap) sm:grid-cols-4 xl:grid-cols-7">
        <FaCard
          compact
          v-for="stage in overview.stages"
          :key="stage.id"
          class="text-xs"
          :class="timelineClass(stage.status)"
        >
          <div class="text-caption font-semibold text-(--el-text-color-secondary)">
            {{ t("module_perf.stage.stageNo", { seq: padSeq(stage.seq) }) }}
          </div>
          <div class="my-0.5 font-semibold">{{ stageName(stage) }}</div>
          <div class="text-caption text-(--el-text-color-secondary)">
            {{ shortDate(stage.start_date) }} ~ {{ shortDate(stage.end_date) }}
          </div>
        </FaCard>
      </div>

      <!-- 7 阶段排期明细 -->
      <FaCard as="section">
        <div class="flex flex-wrap items-center justify-between gap-2">
          <b class="fa-card-title inline-flex items-center gap-1">
            {{ t("module_perf.stage.tableTitle", { name: overview.period_name }) }}
            <FaInfoTip
              :content="
                canEdit ? t('module_perf.stage.hintOps') : t('module_perf.stage.hintReadonly')
              "
            />
          </b>
        </div>
        <FaTable
          disable-row-drag
          height="auto"
          :loading="loading"
          :data="overview.stages"
          :columns="columns"
        />
      </FaCard>
    </template>

    <!-- 新建考核周期 -->
    <FaDialog
      v-model="periodDialog.visible"
      :title="periodDialog.title"
      width="540px"
      dialog-class="crud-embed-dialog"
      modal-class="crud-embed-dialog"
      form-mode="create"
      :confirm-loading="periodSubmitLoading"
      @cancel="periodHandleClose"
      @close="periodHandleClose"
      @confirm="periodHandleSubmit()"
    >
      <ElAlert
        type="info"
        :closable="false"
        class="mb-3"
        :title="t('module_perf.stage.newCycleTip')"
      />
      <FaForm
        :key="periodFormRenderKey"
        ref="periodFormRef"
        v-model="periodFormData"
        :items="periodFormItems"
        :rules="periodRules"
        label-position="top"
        :span="12"
        :gutter="16"
        :show-reset="false"
        :show-submit="false"
        class="crud-dialog-art-form"
      />
    </FaDialog>

    <!-- 维护阶段排期 -->
    <FaDialog
      v-model="stageDialog.visible"
      :title="stageDialog.title"
      width="540px"
      dialog-class="crud-embed-dialog"
      modal-class="crud-embed-dialog"
      form-mode="update"
      :confirm-loading="stageSubmitLoading"
      @cancel="stageHandleClose"
      @close="stageHandleClose"
      @confirm="stageHandleSubmit()"
    >
      <ElAlert type="info" :closable="false" class="mb-3" :title="t('module_perf.stage.editTip')" />
      <FaForm
        :key="stageFormRenderKey"
        ref="stageFormRef"
        v-model="stageFormData"
        :items="stageFormItems"
        :rules="stageRules"
        label-position="top"
        :span="12"
        :gutter="16"
        :show-reset="false"
        :show-submit="false"
        class="crud-dialog-art-form"
      />
    </FaDialog>

    <!-- 飞书通知与超时催办配置 -->
    <FaDialog
      v-model="ruleDialog.visible"
      :title="ruleDialog.title"
      width="540px"
      dialog-class="crud-embed-dialog"
      modal-class="crud-embed-dialog"
      form-mode="update"
      :confirm-loading="ruleSubmitLoading"
      @cancel="ruleHandleClose"
      @close="ruleHandleClose"
      @confirm="ruleHandleSubmit()"
    >
      <FaForm
        :key="ruleFormRenderKey"
        ref="ruleFormRef"
        v-model="ruleFormData"
        :items="ruleFormItems"
        label-position="top"
        :span="12"
        :gutter="16"
        :show-reset="false"
        :show-submit="false"
        class="crud-dialog-art-form"
      />
    </FaDialog>

    <!-- 一键发起确认 -->
    <FaDialog
      v-model="launchDialog.visible"
      :title="launchTitle"
      width="540px"
      form-mode="update"
      :confirm-loading="launchDialog.submitting"
      :confirm-text="t('module_perf.stage.launchConfirm')"
      @cancel="launchDialog.visible = false"
      @close="launchDialog.visible = false"
      @confirm="confirmLaunch"
    >
      <div v-loading="launchDialog.loading" class="min-h-32">
        <template v-if="launchDialog.preview">
          <ElAlert type="info" :closable="false" class="mb-3" :title="launchDialog.preview.check" />
          <p class="mb-3 text-data leading-relaxed text-(--el-text-color-regular)">
            {{ t("module_perf.stage.launchIntro") }}<br />
            1. {{ t("module_perf.stage.launchStep1") }}<br />
            2. {{ t("module_perf.stage.launchStep2", { target: launchDialog.preview.target })
            }}<br />
            3. {{ t("module_perf.stage.launchStep3") }}
          </p>
          <div class="text-data text-(--el-text-color-secondary)">
            {{ t("module_perf.stage.launchNote") }}
          </div>
          <ElInput
            v-model="launchDialog.note"
            type="textarea"
            :rows="2"
            maxlength="500"
            show-word-limit
            class="mt-1"
            :placeholder="t('module_perf.stage.launchNotePlaceholder')"
          />
        </template>
      </div>
    </FaDialog>

    <!-- 通知与催办留痕 -->
    <FaDrawer
      v-model="logsDrawer.visible"
      :title="logsDrawer.title"
      size="520px"
      @close="logsDrawer.visible = false"
    >
      <div v-loading="logsDrawer.loading" class="flex flex-col gap-2">
        <div
          v-for="log in logsDrawer.items"
          :key="log.id"
          class="rounded-lg border border-(--el-border-color-lighter) bg-(--el-fill-color-lighter) p-3 text-xs"
        >
          <div class="mb-1.5 flex items-center justify-between gap-2">
            <b class="text-data">{{ log.title }}</b>
            <span class="text-(--el-text-color-secondary)">{{ log.operated_at }}</span>
          </div>
          <div class="mb-1 text-(--el-text-color-secondary)">
            {{ t("module_perf.stage.logTarget", { target: log.target }) }}
            ｜
            {{ t("module_perf.stage.logOperator", { name: log.operator_name || "—" }) }}
          </div>
          <div>{{ log.summary }}</div>
        </div>
        <ElEmpty
          v-if="!logsDrawer.loading && !logsDrawer.items.length"
          :image-size="60"
          :description="t('module_perf.stage.logsEmpty')"
        />
      </div>
    </FaDrawer>
  </div>
</template>

<script setup lang="ts">
import FaCard from "@/components/cards/fa-card/index.vue";
import "../operations.scss";
defineOptions({
  name: "ModulePerfAssessmentSchedule",
  inheritAttrs: false,
});

import { Plus } from "@element-plus/icons-vue";
import { ElButton, ElSpace, ElMessage, ElProgress, ElSwitch, ElTag } from "element-plus";
import PerfPeriodAPI, { type PerfPeriodForm, type PerfPeriodItem } from "@/api/module_perf/period";
import PerfScheduleAPI, {
  type PerfStageItem,
  type StageLaunchKind,
  type PerfStageLaunchResult,
  type PerfStageNotifyLog,
  type PerfStageOverview,
  type PerfStageRuleForm,
  type PerfStageUpdateForm,
  type StageStatus,
} from "@/api/module_perf/schedule";
import type { ColumnOption } from "@/types/component";
import FaStatsCard from "@/components/cards/fa-stats-card/index.vue";
import FaInfoTip from "@/components/display/fa-info-tip/index.vue";
import type { FormItem } from "@/components/forms/fa-form/index.vue";
import FaForm from "@/components/forms/fa-form/index.vue";
import FaDialog from "@/components/modal/fa-dialog/index.vue";
import FaDrawer from "@/components/modal/fa-drawer/index.vue";
import FaTable from "@/components/tables/fa-table/index.vue";
import { useUserStore } from "@stores";

const { t, te } = useI18n();
const { hasAuth } = useAuth();
const userStore = useUserStore();

/** 阶段名称/模块/通知对象按阶段码走 i18n，后端返回值作兜底 */
const STATUS_META: Record<StageStatus, { type: "primary" | "success" | "info"; labelKey: string }> =
  {
    not_started: { type: "info", labelKey: "module_perf.stage.status.not_started" },
    active: { type: "primary", labelKey: "module_perf.stage.status.active" },
    closed: { type: "success", labelKey: "module_perf.stage.status.closed" },
  };

const LAUNCH_KINDS: StageLaunchKind[] = ["draft", "sign", "eval"];
const LAUNCH_STAGE_CODE: Record<StageLaunchKind, string> = {
  draft: "goal_draft",
  sign: "contract_sign",
  eval: "self_eval",
};

/** 写操作仅限总裁办运营与管理员；只读角色可查看全公司排期 */
const canEdit = computed(() =>
  Boolean(
    hasAuth("module_perf:schedule:edit") &&
    (userStore.info?.admin_privilege ||
      userStore.info?.roles?.some((role) => role.code === "president_office_ops"))
  )
);
/** 没有「查看排期」权限的角色不可见（后端接口同样拦截） */
const forbidden = computed(() => !hasAuth("module_perf:schedule:query"));

const periods = ref<PerfPeriodItem[]>([]);
const periodLoading = ref(false);
const activePeriodId = ref<number>();
const overview = ref<PerfStageOverview>();
const loading = ref(false);
const switchingId = ref<number>();

function stageText(stage: PerfStageItem, field: "name" | "module" | "roles") {
  const key = `module_perf.stage.stage${field[0]!.toUpperCase()}${field.slice(1)}s.${stage.stage_code}`;
  return te(key) ? t(key) : field === "roles" ? stage.notify_roles : stage[field];
}
const stageName = (stage: PerfStageItem) => stageText(stage, "name");
const stageNameByCode = (code: string) => {
  const stage = overview.value?.stages.find((item) => item.stage_code === code);
  return stage ? stageName(stage) : code;
};

function periodTypeLabel(type?: string) {
  if (type === "年度") return t("module_perf.stage.typeYear");
  return t("module_perf.stage.typeHalf");
}
function periodOptionLabel(period: PerfPeriodItem) {
  return `${period.period_code ?? ""} · ${periodTypeLabel(period.period_type)}`;
}
function padSeq(seq: number) {
  return String(seq).padStart(2, "0");
}
function shortDate(value?: string | null) {
  return value ? value.slice(5) : "—";
}
function timelineClass(status: StageStatus) {
  if (status === "active") return "stage-active";
  if (status === "closed") return "stage-closed";
  return "";
}

function replaceStage(updated: PerfStageItem) {
  if (!overview.value) return;
  const index = overview.value.stages.findIndex((item) => item.id === updated.id);
  if (index >= 0) overview.value.stages[index] = updated;
  overview.value.enabled_count = overview.value.stages.filter((item) => item.enabled).length;
  overview.value.remind_count = overview.value.stages.filter((item) => item.auto_remind).length;
  overview.value.active_names = overview.value.stages
    .filter((item) => item.status === "active")
    .map((item) => item.name);
}

async function loadPeriods() {
  periodLoading.value = true;
  try {
    const res = await PerfPeriodAPI.listPeriod({ page_no: 1, page_size: 100 });
    periods.value = res.data.data?.items ?? [];
    if (!activePeriodId.value && periods.value.length) {
      const current = periods.value.find((item) => item.is_current) ?? periods.value[0]!;
      activePeriodId.value = Number(current.id);
    }
  } finally {
    periodLoading.value = false;
  }
}

async function loadOverview() {
  if (!activePeriodId.value || forbidden.value) return;
  loading.value = true;
  try {
    const res = await PerfScheduleAPI.getOverview(activePeriodId.value);
    overview.value = res.data.data;
  } finally {
    loading.value = false;
  }
}

async function handleSetCurrent() {
  const period = periods.value.find((item) => Number(item.id) === activePeriodId.value);
  if (!period?.id) return;
  try {
    await confirmAction(
      t("module_perf.stage.setCurrentConfirm", { name: period.name ?? period.period_code ?? "" })
    );
    await PerfPeriodAPI.setCurrentPeriod(Number(period.id));
    ElMessage.success(t("module_perf.stage.setCurrentSuccess"));
    await loadPeriods();
    await loadOverview();
  } catch {
    // 用户取消
  }
}

// ── 一键发起 ──
const launchDialog = reactive({
  visible: false,
  kind: "draft" as StageLaunchKind,
  loading: false,
  submitting: false,
  note: "",
  preview: undefined as PerfStageLaunchResult | undefined,
});

const launchCards = computed(() =>
  LAUNCH_KINDS.map((kind) => {
    const stage = overview.value?.stages.find(
      (item) => item.stage_code === LAUNCH_STAGE_CODE[kind]
    );
    const title = t(`module_perf.stage.launch${kind[0]!.toUpperCase()}${kind.slice(1)}`);
    return {
      kind,
      title,
      description: t(`module_perf.stage.launch${kind[0]!.toUpperCase()}${kind.slice(1)}Desc`),
      launchedAt: stage?.launched_at ?? null,
      // 编制 / 签约 / 考核分别用科技蓝、青绿、科技紫（与统计卡同一套强调色）
    };
  })
);

const launchTitle = computed(() => {
  const title = t(
    `module_perf.stage.launch${launchDialog.kind[0]!.toUpperCase()}${launchDialog.kind.slice(1)}`
  );
  return t("module_perf.stage.launchTitle", { title, code: overview.value?.period_code ?? "" });
});

async function openLaunch(kind: StageLaunchKind) {
  if (!activePeriodId.value) return;
  launchDialog.kind = kind;
  launchDialog.note = "";
  launchDialog.preview = undefined;
  launchDialog.visible = true;
  launchDialog.loading = true;
  try {
    const res = await PerfScheduleAPI.launch({
      period_id: activePeriodId.value,
      kind,
      dry_run: true,
    });
    launchDialog.preview = res.data.data;
  } finally {
    launchDialog.loading = false;
  }
}

async function confirmLaunch() {
  if (!activePeriodId.value) return;
  launchDialog.submitting = true;
  try {
    const res = await PerfScheduleAPI.launch({
      period_id: activePeriodId.value,
      kind: launchDialog.kind,
      note: launchDialog.note.trim() || undefined,
    });
    const title = t(
      `module_perf.stage.launch${launchDialog.kind[0]!.toUpperCase()}${launchDialog.kind.slice(1)}`
    );
    ElMessage.success(t("module_perf.stage.launchSuccess", { title }));
    launchDialog.visible = false;
    await loadOverview();
    return res;
  } finally {
    launchDialog.submitting = false;
  }
}

// ── 表格列 ──
const columns = computed<ColumnOption<PerfStageItem>[]>(() => [
  {
    prop: "name",
    label: t("module_perf.stage.colStage"),
    minWidth: 146,
    showOverflowTooltip: true,
    formatter: (row) =>
      h("div", [
        h("div", { class: "font-semibold" }, `${padSeq(row.seq)}. ${stageName(row)}`),
        h(
          "div",
          { class: "text-xs text-(--el-text-color-secondary)" },
          t("module_perf.stage.notifyRoles", { roles: stageText(row, "roles") })
        ),
      ]),
  },
  {
    prop: "module",
    label: t("module_perf.stage.colModule"),
    minWidth: 121,
    showOverflowTooltip: true,
    formatter: (row) =>
      h(ElTag, { size: "small", type: "info", effect: "plain" }, () => stageText(row, "module")),
  },
  {
    prop: "start_date",
    label: t("module_perf.stage.colRange"),
    width: 160,
    showOverflowTooltip: true,
    formatter: (row) =>
      `${row.start_date ?? "—"} ${t("module_perf.stage.to")} ${row.end_date ?? "—"}`,
  },
  {
    prop: "status",
    label: t("module_perf.stage.colStatus"),
    width: 84,
    showOverflowTooltip: true,
    formatter: (row) =>
      h(ElTag, { size: "small", type: STATUS_META[row.status].type }, () =>
        t(STATUS_META[row.status].labelKey)
      ),
  },
  {
    prop: "done",
    label: t("module_perf.stage.colProgress"),
    width: 121,
    showOverflowTooltip: true,
    formatter: (row) =>
      h("div", { class: "w-24" }, [
        h("div", { class: "text-xs" }, [
          h("b", row.done),
          t("module_perf.stage.deptProgress", { total: row.total, rate: Math.round(row.rate) }),
        ]),
        h(ElProgress, { percentage: Math.min(row.rate, 100), showText: false, strokeWidth: 6 }),
      ]),
  },
  {
    prop: "enabled",
    label: t("module_perf.stage.colSwitch"),
    width: 84,
    showOverflowTooltip: true,
    align: "center",
    formatter: (row) =>
      h(ElSwitch, {
        modelValue: row.enabled,
        disabled: !canEdit.value,
        loading: switchingId.value === row.id,
        "onUpdate:modelValue": (value: string | number | boolean) =>
          void handleSwitch(row, Boolean(value)),
      }),
  },
  {
    prop: "auto_remind",
    label: t("module_perf.stage.colRule"),
    minWidth: 148,
    showOverflowTooltip: true,
    formatter: (row) =>
      row.auto_remind
        ? h("div", [
            h(ElTag, { size: "small", type: "warning" }, () =>
              t("module_perf.stage.ruleAuto", { days: row.overdue_days })
            ),
            h(
              "div",
              { class: "mt-0.5 text-xs text-(--el-text-color-secondary)" },
              t("module_perf.stage.ruleDaily", { time: row.remind_time })
            ),
          ])
        : h(ElTag, { size: "small", type: "info" }, () => t("module_perf.stage.ruleOff")),
  },
  {
    prop: "operation",
    label: t("module_perf.stage.colAction"),
    width: canEdit.value ? 204 : 100,
    fixed: "right",
    formatter: (row) =>
      h(ElSpace, { wrap: true, size: 4 }, () => [
        ...(canEdit.value
          ? [
              h(
                ElButton,
                {
                  link: true,
                  type: "primary",
                  size: "small",
                  onClick: () => void handleEditStage(row),
                },
                () => t("module_perf.stage.actionDate")
              ),
              h(
                ElButton,
                {
                  link: true,
                  type: "primary",
                  size: "small",
                  onClick: () => void handleEditRule(row),
                },
                () => t("module_perf.stage.actionRule")
              ),
              h(
                ElButton,
                {
                  link: true,
                  type: "warning",
                  size: "small",
                  onClick: () => void handleRemind(row),
                },
                () => t("module_perf.stage.actionRemind")
              ),
            ]
          : []),
        h(
          ElButton,
          { link: true, type: "primary", size: "small", onClick: () => void openLogs(row) },
          () => t("module_perf.stage.actionLogs")
        ),
      ]),
  },
]);

async function handleSwitch(row: PerfStageItem, enabled: boolean) {
  if (row.id == null) return;
  switchingId.value = row.id;
  try {
    const res = await PerfScheduleAPI.switchStage(row.id, enabled);
    replaceStage(res.data.data);
    ElMessage.success(
      t("module_perf.stage.switchSuccess", {
        action: t(enabled ? "module_perf.stage.switchOn" : "module_perf.stage.switchOff"),
        name: stageName(row),
      })
    );
  } finally {
    switchingId.value = undefined;
  }
}

async function handleRemind(row: PerfStageItem) {
  if (row.id == null) return;
  await PerfScheduleAPI.remindStage(row.id);
  ElMessage.success(t("module_perf.stage.remindSuccess", { name: stageName(row) }));
}

// ── 通知留痕 ──
const logsDrawer = reactive({
  visible: false,
  loading: false,
  title: "",
  items: [] as PerfStageNotifyLog[],
});

async function openLogs(row: PerfStageItem) {
  if (!activePeriodId.value) return;
  logsDrawer.visible = true;
  logsDrawer.loading = true;
  logsDrawer.items = [];
  logsDrawer.title = t("module_perf.stage.logsTitle", {
    code: overview.value?.period_code ?? "",
    name: stageName(row),
  });
  try {
    const res = await PerfScheduleAPI.getLogs(activePeriodId.value, row.stage_code);
    logsDrawer.items = res.data.data ?? [];
  } finally {
    logsDrawer.loading = false;
  }
}

// ── 维护阶段排期 ──
const editingStageId = ref<number>();
const stageFormData = ref<PerfStageUpdateForm>({
  start_date: null,
  end_date: null,
  status: "not_started",
});
const stageFormRef = ref<InstanceType<typeof FaForm> | null>(null);
const stageFormRenderKey = ref(0);
const { dialogVisible: stageDialog } = useCrudDialog();
const stageRules = reactive({
  status: [{ required: true, message: t("module_perf.stage.statusLabel"), trigger: "change" }],
});

const {
  submitLoading: stageSubmitLoading,
  handleCloseDialog: stageHandleClose,
  handleOpenDialog: stageHandleOpen,
  handleSubmit: stageHandleSubmit,
} = useCrudForm<PerfStageUpdateForm>({
  formData: stageFormData,
  initialFormData: { start_date: null, end_date: null, status: "not_started" },
  dialogVisible: stageDialog,
  dataFormRef: stageFormRef,
  formRenderKey: stageFormRenderKey,
  detailApi: async (id) => ({
    data: { data: overview.value?.stages.find((item) => item.id === id) },
  }),
  updateApi: (id, form) => PerfScheduleAPI.updateStage(id, form),
  titles: { update: t("module_perf.stage.editTitle") },
  onUpdateSuccess: async () => {
    await loadOverview();
    const edited = overview.value?.stages.find((item) => item.id === editingStageId.value);
    ElMessage.success(
      t("module_perf.stage.dateSuccess", { name: edited ? stageName(edited) : "" })
    );
  },
});

const stageFormItems = computed<FormItem[]>(() => [
  {
    key: "start_date",
    label: t("module_perf.stage.startDate"),
    type: "date",
    span: 12,
    props: { placeholder: t("module_perf.stage.startDatePlaceholder"), valueFormat: "YYYY-MM-DD" },
  },
  {
    key: "end_date",
    label: t("module_perf.stage.endDate"),
    type: "date",
    span: 12,
    props: { placeholder: t("module_perf.stage.endDatePlaceholder"), valueFormat: "YYYY-MM-DD" },
  },
  {
    key: "status",
    label: t("module_perf.stage.statusLabel"),
    type: "select",
    span: 24,
    props: {
      options: (Object.keys(STATUS_META) as StageStatus[]).map((value) => ({
        label: t(STATUS_META[value].labelKey),
        value,
      })),
    },
  },
]);

async function handleEditStage(row: PerfStageItem) {
  if (row.id == null) return;
  editingStageId.value = row.id;
  await stageHandleOpen("update", row.id, {
    start_date: row.start_date ?? null,
    end_date: row.end_date ?? null,
    status: row.status,
  });
  stageDialog.title = t("module_perf.stage.editTitle", { name: stageName(row) });
}

// ── 催办规则 ──
const ruleFormData = ref<PerfStageRuleForm>({
  auto_remind: true,
  overdue_days: 1,
  remind_time: "09:30",
  message_template: null,
});
const ruleFormRef = ref<InstanceType<typeof FaForm> | null>(null);
const ruleFormRenderKey = ref(0);
const { dialogVisible: ruleDialog } = useCrudDialog();

const {
  submitLoading: ruleSubmitLoading,
  handleCloseDialog: ruleHandleClose,
  handleOpenDialog: ruleHandleOpen,
  handleSubmit: ruleHandleSubmit,
} = useCrudForm<PerfStageRuleForm>({
  formData: ruleFormData,
  initialFormData: {
    auto_remind: true,
    overdue_days: 1,
    remind_time: "09:30",
    message_template: null,
  },
  dialogVisible: ruleDialog,
  dataFormRef: ruleFormRef,
  formRenderKey: ruleFormRenderKey,
  detailApi: async (id) => {
    const stage = overview.value?.stages.find((item) => item.id === id);
    return {
      data: {
        data: {
          auto_remind: stage?.auto_remind ?? true,
          overdue_days: stage?.overdue_days ?? 1,
          remind_time: stage?.remind_time ?? "09:30",
          message_template: stage?.message_template ?? null,
        },
      },
    };
  },
  updateApi: (id, form) => PerfScheduleAPI.updateRule(id, form),
  titles: { update: t("module_perf.stage.ruleTitle") },
  onUpdateSuccess: async () => {
    await loadOverview();
    const edited = overview.value?.stages.find((item) => item.id === editingStageId.value);
    ElMessage.success(
      t("module_perf.stage.ruleSuccess", { name: edited ? stageName(edited) : "" })
    );
  },
});

const ruleFormItems = computed<FormItem[]>(() => [
  {
    key: "auto_remind",
    label: t("module_perf.stage.ruleAutoLabel"),
    type: "switch",
    span: 24,
  },
  {
    key: "overdue_days",
    label: t("module_perf.stage.ruleDays"),
    type: "select",
    span: 24,
    props: {
      options: [1, 2, 3].map((days) => ({
        label: t(`module_perf.stage.ruleDays${days}`),
        value: days,
      })),
    },
  },
  {
    key: "remind_time",
    label: t("module_perf.stage.ruleTime"),
    type: "timepicker",
    span: 24,
    props: { format: "HH:mm", valueFormat: "HH:mm", placeholder: t("module_perf.stage.ruleTime") },
  },
  {
    key: "message_template",
    label: t("module_perf.stage.ruleTemplate"),
    type: "input",
    span: 24,
    props: { type: "textarea", rows: 3, maxlength: 2000, showWordLimit: true },
  },
]);

async function handleEditRule(row: PerfStageItem) {
  if (row.id == null) return;
  editingStageId.value = row.id;
  await ruleHandleOpen("update", row.id);
  ruleDialog.title = t("module_perf.stage.ruleTitle", { name: stageName(row) });
}

// ── 新建考核周期 ──
const periodFormData = ref<PerfPeriodForm>({
  period_code: undefined,
  name: undefined,
  period_type: "半年度",
  start_date: undefined,
  end_date: undefined,
});
const periodFormRef = ref<InstanceType<typeof FaForm> | null>(null);
const periodFormRenderKey = ref(0);
const { dialogVisible: periodDialog } = useCrudDialog();
const periodRules = reactive({
  period_code: [
    { required: true, message: t("module_perf.stage.periodCodePlaceholder"), trigger: "blur" },
  ],
  name: [
    { required: true, message: t("module_perf.stage.periodNamePlaceholder"), trigger: "blur" },
  ],
});

const {
  submitLoading: periodSubmitLoading,
  handleCloseDialog: periodHandleClose,
  handleOpenDialog: periodHandleOpen,
  handleSubmit: periodHandleSubmit,
} = useCrudForm<PerfPeriodForm>({
  formData: periodFormData,
  initialFormData: {
    period_code: undefined,
    name: undefined,
    period_type: "半年度",
    start_date: undefined,
    end_date: undefined,
  },
  dialogVisible: periodDialog,
  dataFormRef: periodFormRef,
  formRenderKey: periodFormRenderKey,
  createApi: (form) => PerfPeriodAPI.createPeriod(form),
  titles: { create: t("module_perf.stage.newCycleTitle") },
  onCreateSuccess: async () => {
    const code = periodFormData.value.period_code;
    await loadPeriods();
    const created = periods.value.find((item) => item.period_code === code);
    if (created) activePeriodId.value = Number(created.id);
    await loadOverview();
    ElMessage.success(t("module_perf.stage.createSuccess", { code: code ?? "" }));
  },
});

const periodFormItems = computed<FormItem[]>(() => [
  {
    key: "period_code",
    label: t("module_perf.stage.periodCode"),
    type: "input",
    span: 12,
    props: { placeholder: t("module_perf.stage.periodCodePlaceholder"), maxlength: 20 },
  },
  {
    key: "period_type",
    label: t("module_perf.stage.periodType"),
    type: "select",
    span: 12,
    props: {
      options: [
        { label: t("module_perf.stage.typeHalf"), value: "半年度" },
        { label: t("module_perf.stage.typeYear"), value: "年度" },
      ],
    },
  },
  {
    key: "name",
    label: t("module_perf.stage.periodName"),
    type: "input",
    span: 24,
    props: { placeholder: t("module_perf.stage.periodNamePlaceholder"), maxlength: 100 },
  },
  {
    key: "start_date",
    label: t("module_perf.stage.periodStart"),
    type: "date",
    span: 12,
    props: { placeholder: t("module_perf.stage.startDatePlaceholder"), valueFormat: "YYYY-MM-DD" },
  },
  {
    key: "end_date",
    label: t("module_perf.stage.periodEnd"),
    type: "date",
    span: 12,
    props: { placeholder: t("module_perf.stage.endDatePlaceholder"), valueFormat: "YYYY-MM-DD" },
  },
]);

async function handleAddPeriod() {
  await periodHandleOpen("create");
}

onMounted(async () => {
  await loadPeriods();
  await loadOverview();
});
</script>

<style lang="scss" scoped>
.stage-active {
  --fa-card-surface-border: var(--el-color-primary);
}

.stage-closed {
  --fa-card-surface-border: var(--el-color-success-light-5);
}
</style>
