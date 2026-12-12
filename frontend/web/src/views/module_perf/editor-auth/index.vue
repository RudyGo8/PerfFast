<!-- 编辑者授权：动态授权管理（授权台账、统计、筛选、新增/编辑、停用/启用/调岗失效与留痕） -->
<template>
  <div class="fa-full-height ops-page">
    <!-- 筛选与操作 -->
    <FaSearchBar class="shrink-0" :items="searchItems" :show-search="false" :show-reset="false">
      <template #module>
        <ElSelect
          v-model="filters.module"
          clearable
          :placeholder="t('module_perf.editorAuth.filterModule')"
          @change="handleSearch"
        >
          <ElOption
            v-for="item in moduleOptions"
            :key="item.value"
            :label="item.label"
            :value="item.value"
          />
        </ElSelect>
      </template>
      <template #mode>
        <ElSelect
          v-model="filters.mode"
          clearable
          :placeholder="t('module_perf.editorAuth.filterMode')"
          @change="handleSearch"
        >
          <ElOption :label="t('module_perf.editorAuth.modeCustom')" value="custom" />
          <ElOption :label="t('module_perf.editorAuth.modeInherit')" value="inherit" />
        </ElSelect>
      </template>
      <template #status>
        <ElSelect
          v-model="filters.status"
          clearable
          :placeholder="t('module_perf.editorAuth.filterStatus')"
          @change="handleSearch"
        >
          <ElOption
            v-for="item in statusOptions"
            :key="item.value"
            :label="item.label"
            :value="item.value"
          />
        </ElSelect>
      </template>
      <template #keyword>
        <ElInput
          v-model="filters.keyword"
          clearable
          :placeholder="t('module_perf.editorAuth.keywordPlaceholder')"
          @clear="handleSearch"
          @keyup.enter="handleSearch"
        />
      </template>
      <template #actions>
        <ElButton v-if="canEdit" :loading="checking" @click="handleCheckInvalid">
          {{ t("module_perf.editorAuth.checkInvalid") }}
        </ElButton>
        <FaExcelExport
          v-if="isAdmin"
          :data="exportRows"
          :headers="exportHeaders"
          :filename="t('module_perf.editorAuth.exportFile')"
          :button-text="t('module_perf.editorAuth.export')"
          type="default"
        />
        <ElButton v-if="canCreate" type="primary" :icon="Plus" @click="openGrantDialog()">
          {{ t("module_perf.editorAuth.addGrant") }}
        </ElButton>
      </template>
    </FaSearchBar>

    <!-- 统计卡 -->
    <div class="ops-stats">
      <FaStatsCard
        compact
        tone="success"
        :title="t('module_perf.editorAuth.statActive')"
        :value="stats.active"
        :description="
          isAdmin ? t('module_perf.editorAuth.scopeAll') : t('module_perf.editorAuth.scopeOwn')
        "
      />
      <FaStatsCard
        compact
        tone="primary"
        :title="t('module_perf.editorAuth.statAssistants')"
        :value="stats.assistants"
        :unit="t('module_perf.editorAuth.personUnit')"
        :tip="t('module_perf.editorAuth.statAssistantsDesc')"
      />
      <FaStatsCard
        compact
        tone="info"
        :title="t('module_perf.editorAuth.statDisabled')"
        :value="stats.disabled"
        :tip="t('module_perf.editorAuth.statDisabledDesc')"
      />
      <FaStatsCard
        compact
        tone="danger"
        :title="t('module_perf.editorAuth.statRevoked')"
        :value="stats.revoked"
        :tip="t('module_perf.editorAuth.statRevokedDesc')"
      />
    </div>

    <!-- 授权台账 -->
    <FaCard class="fa-table-card">
      <FaTable
        :loading="loading"
        row-key="user_id"
        :data="data"
        :columns="columns"
        :pagination="pagination"
        :row-class-name="rowClassName"
        @pagination:size-change="handleSizeChange"
        @pagination:current-change="handleCurrentChange"
      />
    </FaCard>

    <!-- 新增 / 编辑授权 -->
    <FaDialog
      v-model="grantDialog.visible"
      :title="
        grantDialog.editing
          ? t('module_perf.editorAuth.editTitle', { name: grantDialog.editing.dept_name })
          : t('module_perf.editorAuth.addGrant')
      "
      width="620px"
      form-mode="update"
      :confirm-text="t('module_perf.editorAuth.saveAndApply')"
      :confirm-loading="grantDialog.submitting"
      @cancel="grantDialog.visible = false"
      @close="grantDialog.visible = false"
      @confirm="submitGrant"
    >
      <div class="flex flex-col gap-4">
        <div>
          <div class="mb-1.5 text-data font-semibold">
            1. {{ t("module_perf.editorAuth.grantDept") }} *
          </div>
          <ElTreeSelect
            v-model="grantForm.dept_id"
            class="w-full"
            :data="deptTreeOptions"
            check-strictly
            filterable
            :disabled="Boolean(grantDialog.editing)"
            :placeholder="t('module_perf.editorAuth.deptPlaceholder')"
            :props="{ children: 'children', label: 'label' }"
            :render-after-expand="false"
          />
        </div>

        <div>
          <div class="mb-1.5 text-data font-semibold">
            2. {{ t("module_perf.editorAuth.grantee") }} *
          </div>
          <ElSelect
            v-model="grantForm.user_ids"
            class="w-full"
            multiple
            filterable
            collapse-tags
            collapse-tags-tooltip
            :disabled="Boolean(grantDialog.editing)"
            :placeholder="t('module_perf.editorAuth.userPlaceholder')"
          >
            <ElOption
              v-for="user in userOptions"
              :key="user.value"
              :label="user.label"
              :value="user.value"
            />
          </ElSelect>
        </div>

        <div>
          <div class="mb-1.5 text-data font-semibold">
            3. {{ t("module_perf.editorAuth.editableModules") }} *
          </div>
          <ElCheckboxGroup v-model="grantForm.modules">
            <ElCheckbox v-for="item in moduleOptions" :key="item.value" :value="item.value">
              {{ item.label }}
            </ElCheckbox>
          </ElCheckboxGroup>
        </div>

        <div>
          <div class="mb-1.5 text-data font-semibold">
            4. {{ t("module_perf.editorAuth.period") }}
          </div>
          <ElSelect
            v-model="grantForm.period_id"
            class="w-full"
            filterable
            :disabled="Boolean(grantDialog.editing)"
          >
            <ElOption
              v-for="item in periodOptions"
              :key="item.value"
              :label="item.label"
              :value="item.value"
            />
          </ElSelect>
        </div>

        <div>
          <div class="mb-1.5 text-data font-semibold">
            5. {{ t("module_perf.editorAuth.modeLabel") }} *
          </div>
          <ElRadioGroup v-model="grantForm.mode" class="grid w-full grid-cols-2 gap-2">
            <ElRadio
              v-for="item in modeOptions"
              :key="item.value"
              :value="item.value"
              class="is-card"
              :class="{ 'is-selected': grantForm.mode === item.value }"
            >
              <div class="text-data font-semibold">{{ item.title }}</div>
              <div class="mt-0.5 text-xs font-normal text-(--el-text-color-secondary)">
                {{ item.desc }}
              </div>
            </ElRadio>
          </ElRadioGroup>
        </div>

        <div v-if="grantForm.mode === 'custom'">
          <div class="mb-1.5 text-data font-semibold">
            {{ t("module_perf.editorAuth.customPerms") }}
          </div>
          <ElCheckboxGroup v-model="grantForm.custom_perms">
            <ElCheckbox
              v-for="perm in permOptions"
              :key="perm"
              :value="perm"
              :disabled="!ownPerms.includes(perm)"
            >
              {{ perm }}{{ ownPerms.includes(perm) ? "" : t("module_perf.editorAuth.noRight") }}
            </ElCheckbox>
          </ElCheckboxGroup>
        </div>

        <div>
          <div class="mb-1.5 text-data font-semibold">
            6. {{ t("module_perf.editorAuth.statusLabel") }} *
          </div>
          <ElSelect v-model="grantForm.status" class="w-full">
            <ElOption :label="t('module_perf.editorAuth.status.active')" :value="0" />
            <ElOption :label="t('module_perf.editorAuth.status.disabled')" :value="1" />
          </ElSelect>
        </div>

        <div
          class="rounded-md border border-(--el-color-danger-light-5) bg-(--el-color-danger-light-9) p-3 text-xs leading-relaxed text-(--el-color-danger-dark-2)"
        >
          <b>{{ t("module_perf.editorAuth.baselineTitle") }}</b>
          {{ t("module_perf.editorAuth.baselineBody") }}
        </div>
      </div>
    </FaDialog>

    <!-- 授权变更与实时失效留痕 -->
    <FaDrawer
      v-model="historyDrawer.visible"
      :title="historyDrawer.title"
      size="500px"
      @close="historyDrawer.visible = false"
    >
      <div v-loading="historyDrawer.loading" class="flex flex-col gap-2">
        <div
          v-for="entry in historyDrawer.items"
          :key="entry.id"
          class="rounded-lg border border-(--el-border-color-lighter) bg-(--el-fill-color-lighter) p-3 text-xs"
        >
          <div class="mb-1 flex items-center justify-between gap-2">
            <b class="text-data">{{ entry.summary || entry.operation_type }}</b>
            <span class="shrink-0 text-(--el-text-color-secondary)">{{ entry.operated_at }}</span>
          </div>
          <div class="text-(--el-text-color-secondary)">
            {{ t("module_perf.editorAuth.logOperator", { name: entry.operator_name || "—" }) }}
          </div>
        </div>
        <ElEmpty
          v-if="!historyDrawer.loading && !historyDrawer.items.length"
          :image-size="60"
          :description="t('module_perf.editorAuth.logsEmpty')"
        />
      </div>
    </FaDrawer>
  </div>
</template>

<script setup lang="ts">
import FaCard from "@/components/cards/fa-card/index.vue";
import "../operations.scss";
defineOptions({
  name: "ModulePerfEditorAuth",
  inheritAttrs: false,
});

import { Plus } from "@element-plus/icons-vue";
import { ElButton, ElSpace, ElMessage, ElMessageBox, ElTag } from "element-plus";
import PerfEditorAuthAPI, {
  type EditorAuthGrant,
  type EditorAuthHistory,
  type EditorAuthMode,
  type EditorAuthPeriodOption,
  type EditorAuthQuery,
  type EditorAuthStats,
  type EditorAuthStatus,
} from "@/api/module_perf/editor_auth";
import PerfDeptAPI from "@/api/module_perf/dept";
import PerfUserAPI from "@/api/module_perf/user";
import type { EditorAuthModule } from "@/api/module_perf/types";
import FaStatsCard from "@/components/cards/fa-stats-card/index.vue";
import type { SearchFormItem } from "@/components/forms/fa-search-bar/index.vue";
import FaExcelExport from "@/components/forms/fa-excel-export/index.vue";
import FaDialog from "@/components/modal/fa-dialog/index.vue";
import FaDrawer from "@/components/modal/fa-drawer/index.vue";
import FaTable from "@/components/tables/fa-table/index.vue";
import { formatTree, type CascaderNode } from "@utils";
import { useUserStore } from "@stores";

const { t } = useI18n();
const { hasAuth } = useAuth();
const userStore = useUserStore();

const canCreate = computed(() => hasAuth("module_perf:editor_auth:add"));
const canEdit = computed(() => hasAuth("module_perf:editor_auth:edit"));
/** 导出台账仅管理员/总裁办运营可见 */
const isAdmin = computed(() =>
  Boolean(
    userStore.info?.admin_privilege ||
    userStore.info?.roles?.some((role) => role.code === "president_office_ops")
  )
);

const moduleOptions = computed(() => [
  { label: t("module_perf.modules.contract"), value: "contract" as EditorAuthModule },
  { label: t("module_perf.modules.self_evaluation"), value: "self_evaluation" as EditorAuthModule },
  { label: t("module_perf.modules.data_collection"), value: "data_collection" as EditorAuthModule },
  {
    label: t("module_perf.modules.quarterly_tracking"),
    value: "quarterly_tracking" as EditorAuthModule,
  },
]);
const moduleLabelMap = computed(
  () => new Map(moduleOptions.value.map((item) => [item.value, item.label]))
);
const moduleLabel = (module: EditorAuthModule) => moduleLabelMap.value.get(module) ?? module;

const STATUS_META: Record<
  EditorAuthStatus,
  { type: "success" | "info" | "danger"; labelKey: string }
> = {
  0: { type: "success", labelKey: "module_perf.editorAuth.status.active" },
  1: { type: "info", labelKey: "module_perf.editorAuth.status.disabled" },
  2: { type: "danger", labelKey: "module_perf.editorAuth.status.revoked" },
};
const statusOptions = computed(() =>
  ([0, 1, 2] as EditorAuthStatus[]).map((value) => ({
    value,
    label: t(STATUS_META[value].labelKey),
  }))
);
const modeOptions = computed(() => [
  {
    value: "custom" as EditorAuthMode,
    title: t("module_perf.editorAuth.modeCustom"),
    desc: t("module_perf.editorAuth.modeCustomDesc"),
  },
  {
    value: "inherit" as EditorAuthMode,
    title: t("module_perf.editorAuth.modeInherit"),
    desc: t("module_perf.editorAuth.modeInheritDesc"),
  },
]);

// ── 列表与统计 ──
const filters = reactive<{
  module?: EditorAuthModule;
  mode?: EditorAuthMode;
  status?: EditorAuthStatus;
  keyword: string;
}>({ keyword: "" });
const searchItems = computed<SearchFormItem[]>(() => [
  { key: "module", label: t("module_perf.editorAuth.colModules") },
  { key: "mode", label: t("module_perf.editorAuth.modeLabel") },
  { key: "status", label: t("module_perf.editorAuth.statusLabel") },
  { key: "keyword", label: t("module_perf.editorAuth.keywordLabel") },
]);
const stats = ref<EditorAuthStats>({ active: 0, assistants: 0, disabled: 0, revoked: 0 });
const checking = ref(false);

function rowClassName({ row }: { row: Record<string, any> }) {
  return row.status === 0 ? "" : "is-inactive";
}

function rowActions(row: EditorAuthGrant) {
  const actions: ReturnType<typeof h>[] = [];
  if (canEdit.value) {
    actions.push(
      h(
        ElButton,
        { link: true, type: "primary", size: "small", onClick: () => openGrantDialog(row) },
        () => t("module_perf.editorAuth.edit")
      )
    );
    if (row.status === 0) {
      actions.push(
        h(
          ElButton,
          {
            link: true,
            type: "danger",
            size: "small",
            onClick: () => void handleSetStatus(row, 1),
          },
          () => t("module_perf.editorAuth.disable")
        ),
        h(
          ElButton,
          { link: true, type: "warning", size: "small", onClick: () => void handleTransfer(row) },
          () => t("module_perf.editorAuth.transfer")
        )
      );
    } else {
      actions.push(
        h(
          ElButton,
          {
            link: true,
            type: "primary",
            size: "small",
            onClick: () => void handleSetStatus(row, 0),
          },
          () => t("module_perf.editorAuth.enable")
        )
      );
    }
  }
  actions.push(
    h(
      ElButton,
      { link: true, type: "primary", size: "small", onClick: () => void openHistory(row) },
      () => t("module_perf.editorAuth.history")
    )
  );
  return h(ElSpace, { wrap: true, size: 4 }, () => actions);
}

const {
  columns,
  data,
  loading,
  pagination,
  getData,
  replaceSearchParams,
  handleSizeChange,
  handleCurrentChange,
} = useTable({
  core: {
    apiFn: (params: EditorAuthQuery) => PerfEditorAuthAPI.listEditorAuth(params),
    apiParams: { page_no: 1, page_size: 10 },
    columnsFactory: () => [
      {
        prop: "dept_name",
        label: t("module_perf.editorAuth.colDept"),
        minWidth: 145,
        showOverflowTooltip: true,
        formatter: (row: EditorAuthGrant) =>
          h("div", [
            h("b", `${row.dept_name} - ${row.assessed_name || "—"}`),
            h(
              "div",
              { class: "text-xs text-(--el-text-color-secondary)" },
              row.period_name || t("module_perf.editorAuth.allPeriods")
            ),
          ]),
      },
      {
        prop: "user_name",
        label: t("module_perf.editorAuth.colAssistant"),
        minWidth: 141,
        showOverflowTooltip: true,
        formatter: (row: EditorAuthGrant) =>
          h(ElTag, { size: "small", type: "info" }, () => `${row.user_name} (${row.username})`),
      },
      {
        prop: "modules",
        label: t("module_perf.editorAuth.colModules"),
        minWidth: 141,
        formatter: (row: EditorAuthGrant) =>
          h(
            "div",
            { class: "flex flex-wrap gap-1" },
            row.modules.map((module) =>
              h(ElTag, { key: module, size: "small", type: "primary", effect: "plain" }, () =>
                moduleLabel(module)
              )
            )
          ),
      },
      {
        prop: "mode",
        label: t("module_perf.editorAuth.colMode"),
        minWidth: 212,
        showOverflowTooltip: true,
        formatter: (row: EditorAuthGrant) =>
          h("div", [
            h(ElTag, { size: "small", type: "primary" }, () =>
              t(
                row.mode === "inherit"
                  ? "module_perf.editorAuth.modeInherit"
                  : "module_perf.editorAuth.modeCustom"
              )
            ),
            h(
              "div",
              { class: "mt-1 text-xs text-(--el-text-color-secondary)" },
              row.mode === "inherit"
                ? t("module_perf.editorAuth.modeInheritScope")
                : t("module_perf.editorAuth.modeCustomScope", {
                    perms: row.custom_perms.join("、"),
                  })
            ),
            h(
              "div",
              { class: "mt-0.5 text-caption text-(--el-color-danger)" },
              t("module_perf.editorAuth.baselineShort")
            ),
          ]),
      },
      {
        prop: "status",
        label: t("module_perf.editorAuth.statusLabel"),
        width: 90,
        showOverflowTooltip: true,
        formatter: (row: EditorAuthGrant) =>
          h(ElTag, { size: "small", type: STATUS_META[row.status].type }, () =>
            t(STATUS_META[row.status].labelKey)
          ),
      },
      {
        prop: "granted_by_name",
        label: t("module_perf.editorAuth.colGrantor"),
        minWidth: 120,
        showOverflowTooltip: true,
        formatter: (row: EditorAuthGrant) =>
          h("div", [
            h("div", row.granted_by_name || "—"),
            h(
              "div",
              { class: "text-caption text-(--el-text-color-secondary)" },
              row.updated_time || "—"
            ),
          ]),
      },
      {
        prop: "operation",
        label: t("module_perf.index.common.operation"),
        width: 194,
        fixed: "right",
        formatter: rowActions,
      },
    ],
  },
});

async function loadStats() {
  const res = await PerfEditorAuthAPI.getStats();
  stats.value = res.data.data;
}

async function refreshAll() {
  await Promise.all([getData(), loadStats()]);
}

async function handleSearch() {
  const cleaned = Object.fromEntries(
    Object.entries(filters).filter(([, value]) => value !== "" && value != null)
  );
  replaceSearchParams(cleaned);
  await getData();
}

async function handleSetStatus(row: EditorAuthGrant, status: EditorAuthStatus, reason?: string) {
  try {
    if (status === 1) {
      await confirmAction(
        t("module_perf.editorAuth.disableConfirm", { name: `${row.dept_name} - ${row.user_name}` })
      );
    }
    await PerfEditorAuthAPI.setStatus(row.ids, status, reason);
    ElMessage.success(
      t("module_perf.editorAuth.statusSuccess", { status: t(STATUS_META[status].labelKey) })
    );
    await refreshAll();
  } catch {
    // 用户取消
  }
}

async function handleTransfer(row: EditorAuthGrant) {
  try {
    const result = await ElMessageBox.prompt(
      t("module_perf.editorAuth.transferPrompt"),
      t("module_perf.editorAuth.transfer"),
      {
        inputType: "textarea",
        inputPlaceholder: t("module_perf.editorAuth.transferPlaceholder"),
        inputValidator: (value) =>
          value?.trim() ? true : t("module_perf.editorAuth.transferRequired"),
      }
    );
    await PerfEditorAuthAPI.setStatus(row.ids, 2, result.value.trim());
    ElMessage.success(
      t("module_perf.editorAuth.statusSuccess", { status: t(STATUS_META[2].labelKey) })
    );
    await refreshAll();
  } catch {
    // 用户取消
  }
}

async function handleCheckInvalid() {
  checking.value = true;
  try {
    const res = await PerfEditorAuthAPI.checkInvalid();
    ElMessage.success(
      t("module_perf.editorAuth.checkDone", { count: res.data.data?.revoked ?? 0 })
    );
    await refreshAll();
  } finally {
    checking.value = false;
  }
}

// ── 留痕 ──
const historyDrawer = reactive({
  visible: false,
  loading: false,
  title: "",
  items: [] as EditorAuthHistory[],
});

async function openHistory(row: EditorAuthGrant) {
  historyDrawer.visible = true;
  historyDrawer.loading = true;
  historyDrawer.items = [];
  historyDrawer.title = t("module_perf.editorAuth.historyTitle", {
    name: `${row.dept_name} - ${row.user_name}`,
  });
  try {
    const res = await PerfEditorAuthAPI.getHistory(row.dept_id, row.user_id, row.period_id);
    historyDrawer.items = res.data.data ?? [];
  } finally {
    historyDrawer.loading = false;
  }
}

// ── 新增 / 编辑 ──
const deptTreeOptions = ref<CascaderNode[]>([]);
const userOptions = ref<Array<{ value: number; label: string }>>([]);
const periods = ref<EditorAuthPeriodOption[]>([]);
const permOptions = ref<string[]>([]);
const ownPerms = ref<string[]>([]);

const periodOptions = computed(() => [
  { label: t("module_perf.editorAuth.allPeriods"), value: 0 },
  ...periods.value.map((period) => ({ label: period.name, value: period.id })),
]);

const grantDialog = reactive({
  visible: false,
  submitting: false,
  editing: undefined as EditorAuthGrant | undefined,
});
const grantForm = reactive({
  dept_id: undefined as number | undefined,
  user_ids: [] as number[],
  modules: [] as EditorAuthModule[],
  period_id: 0,
  mode: "inherit" as EditorAuthMode,
  custom_perms: [] as string[],
  status: 0 as 0 | 1,
});

async function openGrantDialog(row?: EditorAuthGrant) {
  grantDialog.editing = row;
  grantForm.dept_id = row?.dept_id;
  grantForm.user_ids = row ? [row.user_id] : [];
  grantForm.modules = row ? [...row.modules] : ["contract" as EditorAuthModule];
  grantForm.period_id = row?.period_id ?? 0;
  grantForm.mode = row?.mode ?? "inherit";
  grantForm.custom_perms = row ? [...row.custom_perms] : [...ownPerms.value];
  grantForm.status = row?.status === 1 ? 1 : 0;
  grantDialog.visible = true;
  void loadUserOptions();
  if (!periods.value.length || !permOptions.value.length) {
    const [periodRes, optionRes] = await Promise.all([
      PerfEditorAuthAPI.listPeriods(),
      PerfEditorAuthAPI.getOptions(),
    ]);
    periods.value = periodRes.data.data ?? [];
    permOptions.value = optionRes.data.data?.perm_options ?? [];
    ownPerms.value = optionRes.data.data?.own_perms ?? [];
    if (!row) grantForm.custom_perms = [...ownPerms.value];
  }
}

async function submitGrant() {
  if (!grantForm.dept_id) return ElMessage.warning(t("module_perf.editorAuth.deptPlaceholder"));
  if (!grantForm.user_ids.length)
    return ElMessage.warning(t("module_perf.editorAuth.userRequired"));
  if (!grantForm.modules.length)
    return ElMessage.warning(t("module_perf.editorAuth.moduleRequired"));
  if (grantForm.mode === "custom" && !grantForm.custom_perms.length) {
    return ElMessage.warning(t("module_perf.editorAuth.permRequired"));
  }
  grantDialog.submitting = true;
  try {
    const customPerms = grantForm.mode === "custom" ? grantForm.custom_perms : [];
    if (grantDialog.editing) {
      await PerfEditorAuthAPI.updateEditorAuth({
        dept_id: grantForm.dept_id,
        user_id: grantDialog.editing.user_id,
        period_id: grantForm.period_id || null,
        modules: grantForm.modules,
        mode: grantForm.mode,
        custom_perms: customPerms,
        status: grantForm.status,
      });
    } else {
      await PerfEditorAuthAPI.createEditorAuth({
        dept_id: grantForm.dept_id,
        user_ids: grantForm.user_ids,
        modules: grantForm.modules,
        period_id: grantForm.period_id || undefined,
        mode: grantForm.mode,
        custom_perms: customPerms,
      });
    }
    ElMessage.success(t("module_perf.editorAuth.saveSuccess"));
    grantDialog.visible = false;
    await refreshAll();
  } finally {
    grantDialog.submitting = false;
  }
}

// ── 导出台账 ──
const exportRows = computed(() =>
  (data.value ?? []).map((row: EditorAuthGrant) => ({
    dept: `${row.dept_name} - ${row.assessed_name || "—"}`,
    assistant: `${row.user_name} (${row.username})`,
    modules: row.modules.map(moduleLabel).join("、"),
    mode:
      t(
        row.mode === "inherit"
          ? "module_perf.editorAuth.modeInherit"
          : "module_perf.editorAuth.modeCustom"
      ) + (row.mode === "custom" ? `：${row.custom_perms.join("、")}` : ""),
    status: t(STATUS_META[row.status].labelKey),
    grantor: row.granted_by_name || "—",
    updated: row.updated_time || "—",
  }))
);
const exportHeaders = computed(() => ({
  dept: t("module_perf.editorAuth.colDept"),
  assistant: t("module_perf.editorAuth.colAssistant"),
  modules: t("module_perf.editorAuth.colModules"),
  mode: t("module_perf.editorAuth.colMode"),
  status: t("module_perf.editorAuth.statusLabel"),
  grantor: t("module_perf.editorAuth.colGrantor"),
  updated: t("module_perf.editorAuth.grantedAt"),
}));

/** 部门树：只读角色可能没有部门查询权限，缺失时降级为空树而不是整页报错 */
async function loadOptions() {
  if (!hasAuth("module_perf:dept:query")) return;
  const res = await PerfDeptAPI.treeDept().catch(() => undefined);
  deptTreeOptions.value = formatTree(res?.data.data ?? []);
}

/** 辅助编辑者下拉：弹窗打开时才取；没有用户查询权限的账号降级为空列表而不是整页报错 */
async function loadUserOptions() {
  if (userOptions.value.length) return;
  try {
    const res = await PerfUserAPI.listUser({ page_no: 1, page_size: 100, status: 0 });
    userOptions.value = (res.data.data?.items ?? [])
      .filter((user) => user.id != null)
      .map((user) => ({
        value: Number(user.id),
        label: `${user.name ?? ""}（${user.username ?? ""}）${user.dept_name ? ` · ${user.dept_name}` : ""}`,
      }));
  } catch {
    userOptions.value = [];
  }
}

onMounted(async () => {
  await Promise.all([loadOptions(), loadStats()]);
});
</script>

<style lang="scss" scoped>
/* 授权方式：单选卡片 */
:deep(.el-radio.is-card) {
  align-items: flex-start;
  height: auto;
  padding: 10px 12px;
  margin-right: 0;
  border: 1px solid var(--el-border-color);
  border-radius: 8px;
}

:deep(.el-radio.is-card.is-selected) {
  background-color: var(--el-color-primary-light-9);
  border-color: var(--el-color-primary);
}

/* 非生效授权整行淡化 */
:deep(.el-table__row.is-inactive > td.el-table__cell) {
  opacity: 0.65;
}
</style>
