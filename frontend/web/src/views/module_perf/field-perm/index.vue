<!--
  字段权限：对象 × 字段 × 角色矩阵。
  - 单元格按「可编辑 / 只读 / 隐藏」展示，点击才出现下拉，不再整表常驻下拉框；
    没有落库配置的格子显示「未配置」，保存时不回传，仍由服务端基线规则生效；
  - 逐格与载入基线比对，底栏显示修改数量，保存前二次确认差异，可整表放弃修改；
  - 保存仍按对象全量覆盖，人员级配置（target_type 非 role）原样回传，默认权限规则不变。
-->
<template>
  <div class="fa-full-height">
    <FaCard class="mt-0 shrink-0">
      <FaSearchBar bare :items="searchItems" :show-search="false" :show-reset="false">
        <template #object>
          <ElSelect
            v-model="objectCode"
            :placeholder="t('module_perf.fieldPerm.emptyObject')"
            @change="loadConfig"
          >
            <ElOption
              v-for="item in objectOptions"
              :key="item.value"
              :label="item.label"
              :value="item.value"
            />
          </ElSelect>
        </template>
        <template #role_filter>
          <ElSelect
            v-model="roleFilter"
            multiple
            collapse-tags
            clearable
            :max-collapse-tags="2"
            :placeholder="t('module_perf.fieldPerm.allRoles')"
          >
            <ElOption
              v-for="item in roleOptions"
              :key="item.value"
              :label="item.label"
              :value="item.value"
            />
          </ElSelect>
        </template>
        <template #actions>
          <ElButton :icon="Refresh" :loading="loading" @click="loadConfig">
            {{ t("module_perf.fieldPerm.refresh") }}
          </ElButton>
          <ElButton
            v-hasPerm="'module_perf:field_perm:edit'"
            :disabled="!canEdit || !objectCode"
            :loading="initLoading"
            @click="handleInit"
          >
            {{ t("module_perf.fieldPerm.init") }}
          </ElButton>
        </template>
      </FaSearchBar>
      <!-- 状态图例：与单元格渲染共用 LEVEL_META -->
      <div class="mt-2 flex flex-wrap items-center gap-4 text-xs">
        <span
          v-for="level in LEVEL_META"
          :key="level.value"
          class="inline-flex items-center gap-1"
          :class="level.class"
        >
          <ElIcon :size="12"><component :is="level.icon" /></ElIcon>
          {{ t(level.labelKey) }}
        </span>
        <span class="text-(--el-text-color-secondary)">
          {{ t("module_perf.fieldPerm.cellHint") }}
        </span>
      </div>
    </FaCard>

    <FaCard class="fa-table-card">
      <div class="flex shrink-0 items-center justify-between gap-2 px-4 pt-3 pb-2">
        <div class="flex min-w-0 items-center gap-2">
          <b class="text-sm">{{ t("module_perf.fieldPerm.matrixTitle") }}</b>
          <span class="text-xs text-(--el-text-color-secondary)">
            {{
              t("module_perf.fieldPerm.matrixSize", {
                fields: rows.length,
                roles: visibleRoles.length,
              })
            }}
          </span>
        </div>
      </div>

      <FaTable :loading="loading" :data="rows" :columns="matrixColumns" :empty-text="emptyText">
        <template #role-cell="{ row, prop }">
          <PerfEditableCell
            v-model="row.values[prop]"
            type="select"
            :options="levelOptions"
            :editable="canEdit"
            :dirty="isDirty(row, prop)"
          >
            <template #display="{ value }">
              <span class="inline-flex items-center gap-1" :class="levelMeta(value).class">
                <ElIcon :size="12"><component :is="levelMeta(value).icon" /></ElIcon>
                {{ t(levelMeta(value).labelKey) }}
              </span>
            </template>
          </PerfEditableCell>
        </template>
      </FaTable>

      <div
        class="flex shrink-0 flex-wrap items-center justify-between gap-2 border-t border-(--el-border-color-lighter) px-4 py-2"
      >
        <span
          class="text-xs"
          :class="
            changedCells.length ? 'text-(--el-color-warning)' : 'text-(--el-text-color-secondary)'
          "
        >
          {{ t("module_perf.fieldPerm.changed", { count: changedCells.length }) }}
        </span>
        <div class="flex items-center gap-2">
          <ElButton :disabled="!changedCells.length" @click="handleDiscard">
            {{ t("module_perf.fieldPerm.discard") }}
          </ElButton>
          <ElButton
            v-hasPerm="'module_perf:field_perm:edit'"
            type="primary"
            :disabled="!canEdit || !changedCells.length"
            :loading="saving"
            @click="handleSave"
          >
            {{ t("module_perf.fieldPerm.save") }}
          </ElButton>
        </div>
      </div>
    </FaCard>
  </div>
</template>

<script setup lang="ts">
defineOptions({
  name: "ModulePerfFieldPerm",
  inheritAttrs: false,
});

import { EditPen, Hide, Minus, Refresh, View } from "@element-plus/icons-vue";
import type { Component } from "vue";
import PerfFieldPermAPI, {
  type FieldPermItem,
  type FieldPermObject,
} from "@/api/module_perf/field_perm";
import PerfRoleAPI, { type PerfRoleItem } from "@/api/module_perf/role";
import type { FieldPermissionLevel, FieldPermissionObjectCode } from "@/api/module_perf/types";
import FaTable from "@/components/tables/fa-table/index.vue";
import PerfEditableCell from "@/views/module_perf/components/editable-cell.vue";
import type { ColumnOption } from "@/types/component";
import type { SearchFormItem } from "@/components/forms/fa-search-bar/index.vue";
import { ElMessage } from "element-plus";

const { t, te } = useI18n();
const { hasAuth } = useAuth();

/** 空串表示该「字段×角色」没有落库配置，服务端按基线规则生效，页面不臆造等级 */
type CellLevel = FieldPermissionLevel | "";

interface MatrixRow {
  field_code: string;
  field_name: string;
  values: Record<string, CellLevel>;
}

interface ChangedCell {
  fieldName: string;
  roleName: string;
  from: CellLevel;
  to: CellLevel;
}

const objects = ref<FieldPermObject[]>([]);
const roles = ref<PerfRoleItem[]>([]);
const objectCode = ref<FieldPermissionObjectCode>();
const rows = ref<MatrixRow[]>([]);
/** 人员级配置不在矩阵中编辑，但保存为全量覆盖，必须原样回传避免被清除 */
const preservedItems = ref<FieldPermItem[]>([]);
const loading = ref(false);
const saving = ref(false);
const initLoading = ref(false);
/** 角色筛选：空表示展示全部角色列 */
const roleFilter = ref<string[]>([]);
const searchItems = computed<SearchFormItem[]>(() => [
  { key: "object", label: t("module_perf.fieldPerm.object") },
  { key: "role_filter", label: t("module_perf.fieldPerm.roleFilter") },
]);
/** 载入时的权限基线，用于「已修改未保存」标记与保存前差异 */
const baseline = ref<Record<string, CellLevel>>({});

const canEdit = computed(() => hasAuth("module_perf:field_perm:edit"));

/** 三态 + 未配置：颜色与图标语义固定，单元格、图例共用 */
const LEVEL_META: Array<{
  value: CellLevel;
  labelKey: string;
  icon: Component;
  class: string;
}> = [
  {
    value: "edit",
    labelKey: "module_perf.fieldLevel.edit",
    icon: EditPen,
    class: "text-(--el-color-success)",
  },
  {
    value: "read",
    labelKey: "module_perf.fieldLevel.read",
    icon: View,
    class: "text-(--el-text-color-secondary)",
  },
  {
    value: "hidden",
    labelKey: "module_perf.fieldLevel.hidden",
    icon: Hide,
    class: "text-(--el-color-warning)",
  },
  {
    value: "",
    labelKey: "module_perf.fieldPerm.unconfigured",
    icon: Minus,
    class: "text-(--el-text-color-placeholder)",
  },
];

function levelMeta(value?: string): (typeof LEVEL_META)[number] {
  return LEVEL_META.find((item) => item.value === (value ?? "")) ?? LEVEL_META[3]!;
}

/** 下拉只提供三种真实等级；未配置格子被选中后即落库 */
const levelOptions = computed(() =>
  LEVEL_META.filter((item) => item.value !== "").map((item) => ({
    label: t(item.labelKey),
    value: item.value,
  }))
);

function objectLabel(item: { object_code?: string; object_name?: string }) {
  const key = `module_perf.fieldPerm.objects.${item.object_code ?? ""}`;
  return te(key) ? t(key) : (item.object_name ?? String(item.object_code ?? ""));
}
function roleLabel(role: { code?: string; name?: string }) {
  const key = `module_perf.fieldPerm.roles.${role.code ?? ""}`;
  return te(key) ? t(key) : (role.name ?? String(role.code ?? ""));
}
function fieldLabel(field: { field_code?: string; field_name?: string }) {
  const key = `module_perf.fieldPerm.fields.${field.field_code ?? ""}`;
  return te(key) ? t(key) : (field.field_name ?? String(field.field_code ?? ""));
}

const objectOptions = computed(() =>
  objects.value
    .filter((item) => item.object_code)
    .map((item) => ({
      label: objectLabel(item),
      value: item.object_code as FieldPermissionObjectCode,
    }))
);

const roleOptions = computed(() =>
  roles.value
    .filter((role) => role.code)
    .map((role) => ({ label: roleLabel(role), value: String(role.code) }))
);

const visibleRoles = computed(() => {
  const all = roles.value.filter((role) => role.code);
  if (!roleFilter.value.length) return all;
  return all.filter((role) => roleFilter.value.includes(String(role.code)));
});

const matrixColumns = computed<ColumnOption[]>(() => [
  {
    prop: "field_name",
    label: t("module_perf.fieldPerm.field"),
    minWidth: 220,
    fixed: "left",
    formatter: (row: MatrixRow) =>
      h("div", { class: "leading-5" }, [
        h("div", row.field_name),
        h("div", { class: "text-xs text-(--el-text-color-secondary)" }, row.field_code),
      ]),
  },
  ...visibleRoles.value.map((role) => ({
    prop: role.code as string,
    label: roleLabel(role),
    width: 150,
    align: "center" as const,
    useSlot: true,
    slotName: "role-cell",
  })),
]);

const emptyText = computed(() =>
  objectCode.value ? t("module_perf.fieldPerm.emptyField") : t("module_perf.fieldPerm.emptyObject")
);

function baselineKey(fieldCode: string, roleCode: string) {
  return `${fieldCode}:${roleCode}`;
}

function isDirty(
  row: { field_code?: string; values: Record<string, FieldPermissionLevel> },
  role: string
) {
  if (!row.field_code) return false;
  const before = baseline.value[baselineKey(row.field_code, role)] ?? "";
  return (row.values[role] ?? "") !== before;
}

/** 全部未保存的逐格改动，用于底栏计数与保存前差异 */
const changedCells = computed<ChangedCell[]>(() => {
  const result: ChangedCell[] = [];
  for (const row of rows.value) {
    for (const role of roles.value) {
      if (!role.code) continue;
      const code = String(role.code);
      const before = baseline.value[baselineKey(row.field_code, code)] ?? "";
      const after = row.values[code] ?? "";
      if (before === after) continue;
      result.push({
        fieldName: row.field_name,
        roleName: role.name ?? code,
        from: before,
        to: after,
      });
    }
  }
  return result;
});

function escapeHtml(text: string) {
  return text.replace(
    /[&<>"']/g,
    (char) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[char] as string
  );
}

async function loadConfig() {
  if (!objectCode.value) {
    rows.value = [];
    preservedItems.value = [];
    baseline.value = {};
    return;
  }
  loading.value = true;
  try {
    const res = await PerfFieldPermAPI.listFieldPerm(objectCode.value);
    const items = res.data.data ?? [];
    preservedItems.value = items.filter((item) => item.target_type !== "role");
    const levelMap = new Map<string, FieldPermissionLevel>();
    items
      .filter((item) => item.target_type === "role" && item.field_code)
      .forEach((item) =>
        levelMap.set(`${item.field_code}:${item.target_value}`, item.permission_level ?? "edit")
      );
    const object = objects.value.find((item) => item.object_code === objectCode.value);
    rows.value = (object?.fields ?? [])
      .filter((field) => field.field_code)
      .map((field) => {
        const fieldCode = String(field.field_code);
        return {
          field_code: fieldCode,
          field_name: fieldLabel(field),
          values: Object.fromEntries(
            roles.value
              .filter((role) => role.code)
              .map((role) => [String(role.code), levelMap.get(`${fieldCode}:${role.code}`) ?? ""])
          ) as Record<string, CellLevel>,
        };
      });
    baseline.value = Object.fromEntries(
      rows.value.flatMap((row) =>
        Object.entries(row.values).map(([roleCode, level]) => [
          baselineKey(row.field_code, roleCode),
          level,
        ])
      )
    );
  } finally {
    loading.value = false;
  }
}

async function handleSave() {
  const code = objectCode.value;
  if (!code || !changedCells.value.length) return;
  const changes = changedCells.value;
  const preview = changes
    .slice(0, 12)
    .map(
      (item) =>
        `<li style="margin-bottom:2px">${escapeHtml(item.fieldName)} · ${escapeHtml(item.roleName)}：${t(levelMeta(item.from).labelKey)} → ${t(levelMeta(item.to).labelKey)}</li>`
    )
    .join("");
  const more =
    changes.length > 12
      ? `<li>${escapeHtml(t("module_perf.fieldPerm.saveConfirmMore", { count: changes.length - 12 }))}</li>`
      : "";
  try {
    await ElMessageBox.confirm(
      `<div>${escapeHtml(t("module_perf.fieldPerm.saveConfirmIntro", { count: changes.length }))}</div>` +
        `<ul style="max-height:220px;overflow:auto;padding-left:18px;margin:6px 0 0;list-style:disc">${preview}${more}</ul>`,
      t("module_perf.fieldPerm.saveConfirmTitle"),
      {
        dangerouslyUseHTMLString: true,
        type: "warning",
        confirmButtonText: t("module_perf.fieldPerm.save"),
        cancelButtonText: t("common.cancel"),
      }
    );
  } catch {
    return;
  }
  // 未配置的格子不回传：整表按对象覆盖后，缺行仍由服务端基线规则生效
  const items: FieldPermItem[] = rows.value.flatMap((row) =>
    roles.value
      .filter((role) => role.code)
      .flatMap((role) => {
        const level = row.values[String(role.code)] ?? "";
        if (!level) return [];
        return [
          {
            object_code: code,
            field_code: row.field_code,
            target_type: "role" as const,
            target_value: String(role.code),
            permission_level: level,
          },
        ];
      })
  );
  saving.value = true;
  try {
    await PerfFieldPermAPI.saveFieldPerm({
      object_code: code,
      items: [...items, ...preservedItems.value],
    });
    ElMessage.success(t("module_perf.fieldPerm.saveSuccess"));
    await loadConfig();
  } finally {
    saving.value = false;
  }
}

/** 放弃修改：只回滚到本次载入的基线，不请求后端 */
async function handleDiscard() {
  if (!changedCells.value.length) return;
  try {
    await confirmAction(t("module_perf.fieldPerm.discardConfirm"));
  } catch {
    return;
  }
  rows.value.forEach((row) => {
    for (const role of roles.value) {
      if (!role.code) continue;
      const code = String(role.code);
      row.values[code] = baseline.value[baselineKey(row.field_code, code)] ?? "";
    }
  });
}

async function handleInit() {
  const code = objectCode.value;
  if (!code) return;
  try {
    await confirmAction(t("module_perf.fieldPerm.initConfirm"));
  } catch {
    return;
  }
  initLoading.value = true;
  try {
    await PerfFieldPermAPI.initFieldPerm(code);
    ElMessage.success(t("module_perf.fieldPerm.initSuccess"));
    await loadConfig();
  } finally {
    initLoading.value = false;
  }
}

onMounted(async () => {
  const [objectRes, roleRes] = await Promise.all([
    PerfFieldPermAPI.listFieldPermObjects(),
    PerfRoleAPI.listRole(),
  ]);
  objects.value = objectRes.data.data ?? [];
  roles.value = roleRes.data.data ?? [];
  objectCode.value = objects.value.find((item) => item.object_code)?.object_code;
  await loadConfig();
});
</script>
