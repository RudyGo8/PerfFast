<!-- 字段权限：对象 × 字段 × 角色 矩阵，按对象全量保存 -->
<template>
  <div class="fa-full-height">
    <ElCard class="fa-card-xs mt-0 shrink-0" shadow="hover">
      <div class="flex flex-wrap items-center justify-between gap-2">
        <div class="flex flex-wrap items-center gap-2">
          <span class="text-sm">{{ t("module_perf.fieldPerm.object") }}</span>
          <ElSelect
            v-model="objectCode"
            class="w-56"
            placeholder="请选择业务对象"
            @change="loadConfig"
          >
            <ElOption
              v-for="item in objectOptions"
              :key="item.value"
              :label="item.label"
              :value="item.value"
            />
          </ElSelect>
          <ElButton :icon="Refresh" :loading="loading" @click="loadConfig">
            {{ t("module_perf.fieldPerm.refresh") }}
          </ElButton>
        </div>
        <div class="flex items-center gap-2">
          <ElButton
            v-hasPerm="'module_perf:field_perm:edit'"
            :disabled="!canEdit || !objectCode"
            :loading="initLoading"
            @click="handleInit"
          >
            {{ t("module_perf.fieldPerm.init") }}
          </ElButton>
          <ElButton
            v-hasPerm="'module_perf:field_perm:edit'"
            type="primary"
            :disabled="!canEdit || !objectCode"
            :loading="saving"
            @click="handleSave"
          >
            {{ t("module_perf.fieldPerm.save") }}
          </ElButton>
        </div>
      </div>
    </ElCard>

    <ElCard class="fa-table-card">
      <FaTable :loading="loading" :data="rows" :columns="matrixColumns" :empty-text="emptyText">
        <template #role-cell="{ row, prop }">
          <ElSelect v-model="row.values[prop]" size="small" :disabled="!canEdit">
            <ElOption
              v-for="level in levelOptions"
              :key="level.value"
              :label="level.label"
              :value="level.value"
            />
          </ElSelect>
        </template>
      </FaTable>
    </ElCard>
  </div>
</template>

<script setup lang="ts">
defineOptions({
  name: "ModulePerfFieldPerm",
  inheritAttrs: false,
});

import { Refresh } from "@element-plus/icons-vue";
import PerfFieldPermAPI, {
  type FieldPermItem,
  type FieldPermObject,
} from "@/api/module_perf/field_perm";
import PerfRoleAPI, { type PerfRoleItem } from "@/api/module_perf/role";
import type { FieldPermissionLevel, FieldPermissionObjectCode } from "@/api/module_perf/types";
import FaTable from "@/components/tables/fa-table/index.vue";
import type { ColumnOption } from "@/types/component";
import { ElMessage } from "element-plus";

const { t } = useI18n();
const { hasAuth } = useAuth();

interface MatrixRow {
  field_code: string;
  field_name: string;
  values: Record<string, FieldPermissionLevel>;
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

const canEdit = computed(() => hasAuth("module_perf:field_perm:edit"));

const objectOptions = computed(() =>
  objects.value
    .filter((item) => item.object_code)
    .map((item) => ({
      label: item.object_name ?? String(item.object_code),
      value: item.object_code as FieldPermissionObjectCode,
    }))
);

const levelOptions = computed(() => [
  { label: t("module_perf.fieldLevel.hidden"), value: "hidden" as FieldPermissionLevel },
  { label: t("module_perf.fieldLevel.read"), value: "read" as FieldPermissionLevel },
  { label: t("module_perf.fieldLevel.edit"), value: "edit" as FieldPermissionLevel },
]);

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
  ...roles.value
    .filter((role) => role.code)
    .map((role) => ({
      prop: role.code as string,
      label: role.name ?? role.code ?? "",
      width: 150,
      align: "center" as const,
      useSlot: true,
      slotName: "role-cell",
    })),
]);

const emptyText = computed(() =>
  objectCode.value ? t("module_perf.fieldPerm.emptyField") : t("module_perf.fieldPerm.emptyObject")
);

async function loadConfig() {
  if (!objectCode.value) {
    rows.value = [];
    preservedItems.value = [];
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
          field_name: field.field_name ?? fieldCode,
          values: Object.fromEntries(
            roles.value
              .filter((role) => role.code)
              .map((role) => [
                String(role.code),
                levelMap.get(`${fieldCode}:${role.code}`) ?? "edit",
              ])
          ) as Record<string, FieldPermissionLevel>,
        };
      });
  } finally {
    loading.value = false;
  }
}

async function handleSave() {
  const code = objectCode.value;
  if (!code) return;
  const items: FieldPermItem[] = rows.value.flatMap((row) =>
    roles.value
      .filter((role) => role.code)
      .map((role) => ({
        object_code: code,
        field_code: row.field_code,
        target_type: "role" as const,
        target_value: String(role.code),
        permission_level: row.values[String(role.code)] ?? "edit",
      }))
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
