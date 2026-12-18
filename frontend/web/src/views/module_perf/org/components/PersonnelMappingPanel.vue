<template>
  <div class="personnel-mapping">
    <FaSearchBar
      :items="[
        { key: 'period', label: t('orgMapping.period') },
        { key: 'keyword', label: t('table.searchBar.keyword') },
      ]"
      :show-search="false"
      :show-reset="false"
      :show-expand="false"
    >
      <template #period>
        <ElSelect v-model="period" filterable :loading="periodLoading" :disabled="busy">
          <ElOption
            v-for="item in periods"
            :key="item.id"
            :label="periodLabel(item)"
            :value="item.id"
          />
        </ElSelect>
      </template>
      <template #keyword>
        <ElInput v-model.trim="keyword" clearable />
      </template>
      <template #actions>
        <ElTag v-if="period" :type="confirmed ? 'success' : 'info'">
          {{
            confirmed
              ? t("module_perf.insightAi.coverage.confirmed")
              : t("module_perf.dept.mappingUnconfirmed")
          }}
        </ElTag>
        <template v-if="tab === 'mapping' && canWrite && period">
          <ElButton type="primary" :disabled="busy" @click="startAdd">{{
            t("orgMapping.add")
          }}</ElButton>
          <ElUpload
            accept=".xlsx"
            :auto-upload="false"
            :show-file-list="false"
            :disabled="busy"
            :on-change="onFile"
          >
            <ElButton :disabled="busy">{{ t("orgMapping.import") }}</ElButton>
          </ElUpload>
          <ElButton v-if="draft" :disabled="busy" @click="discardDraft">{{
            t("orgMapping.discard")
          }}</ElButton>
          <ElButton v-if="draft" type="primary" :disabled="busy" @click="previewDraft">
            {{ t("orgMapping.preview") }}
          </ElButton>
          <ElTag v-if="draft" type="warning">{{ t("orgMapping.draft") }}</ElTag>
        </template>
      </template>
    </FaSearchBar>
    <ElAlert v-if="failed" :title="t('orgMapping.loadFailed')" :closable="false" type="error">
      <ElButton link @click="periods.length ? loadPeriod() : loadPeriods()">{{
        t("orgMapping.retry")
      }}</ElButton>
    </ElAlert>

    <FaCard class="fa-table-card">
      <FaTable
        disable-row-drag
        height="100%"
        v-if="tab === 'mapping'"
        :data="visibleRows"
        :columns="mappingColumns"
        :loading="loading"
        row-key="index"
      >
        <template #edit="{ row }">
          <ElButton
            v-if="canWrite"
            :disabled="busy"
            link
            type="primary"
            @click="startEdit(row.index)"
          >
            {{ t("orgMapping.edit") }}
          </ElButton>
          <ElPopconfirm
            :title="t('orgMapping.removeConfirm', { name: row.department })"
            @confirm="removeRow(row.index)"
          >
            <template #reference
              ><ElButton link type="danger" :disabled="busy">{{
                t("orgMapping.remove")
              }}</ElButton></template
            >
          </ElPopconfirm>
        </template>
      </FaTable>

      <FaTable
        v-else
        disable-row-drag
        height="100%"
        :data="visibleGrants"
        :columns="grantColumns"
        :loading="loading"
      />
    </FaCard>

    <FaDialog
      v-model="editDialog"
      :title="t(adding ? 'orgMapping.add' : 'orgMapping.edit')"
      width="700px"
      :form-mode="adding ? 'create' : 'update'"
      @confirm="saveDraftRow"
      @cancel="editDialog = false"
    >
      <div v-if="editRow" class="mapping-fields">
        <label v-for="key in BASIC_FIELDS" :key="key" class="mapping-filter">
          {{ t(`orgMapping.fields.${key}`) }}
          <ElSelect v-if="key === 'type'" v-model="editRow.type">
            <ElOption
              v-for="option in orgTypeOptions()"
              :key="option.value"
              :value="option.value"
              :label="option.label"
            />
          </ElSelect>
          <ElInput v-else v-model.trim="editRow[key]" clearable />
        </label>
        <template v-for="role in MAPPING_ROLES" :key="role">
          <label class="mapping-filter">
            {{ t(`orgMapping.roles.${role}`) }}
            <ElSelect
              v-model="editUsers[role]"
              filterable
              clearable
              :placeholder="t('orgMapping.selectUser')"
              @change="onPickUser(role, $event)"
            >
              <ElOption
                v-for="user in userOptions"
                :key="user.id"
                :value="user.id"
                :label="userOptionLabel(user)"
              />
            </ElSelect>
          </label>
          <label v-if="role === 'dept_head'" class="mapping-filter">
            {{ t("orgMapping.fields.dept_head_employee_no") }}
            <ElInput :model-value="editRow.dept_head_employee_no" disabled />
          </label>
        </template>
      </div>
    </FaDialog>

    <FaDialog
      v-model="previewDialog"
      :title="t('orgMapping.preview')"
      width="960px"
      :close-on-click-modal="!busy"
      :close-on-press-escape="!busy"
    >
      <div v-if="preview" class="flex flex-col gap-3">
        <ElAlert
          v-if="preview.issues.length"
          :title="t('orgMapping.needsReview', { count: preview.issues.length })"
          :closable="false"
          type="warning"
          show-icon
        />
        <ElAlert
          v-if="!preview.can_confirm"
          :title="t('orgMapping.blocked')"
          :closable="false"
          type="error"
        />
        <FaTable
          v-if="preview.issues.length"
          :data="preview.issues"
          :columns="issueColumns"
          max-height="250"
        />
        <h4>{{ t("orgMapping.added", { count: preview.added.length }) }}</h4>
        <FaTable
          v-if="preview.added.length"
          :data="preview.added"
          :columns="grantColumns"
          max-height="220"
        />
        <h4>{{ t("orgMapping.removed", { count: preview.removed.length }) }}</h4>
        <FaTable
          v-if="preview.removed.length"
          :data="preview.removed"
          :columns="grantColumns"
          max-height="220"
        />
      </div>
      <template #footer>
        <ElButton :disabled="busy" @click="previewDialog = false">{{
          t("orgMapping.back")
        }}</ElButton>
        <ElButton type="primary" :loading="busy" :disabled="!canConfirm" @click="confirmPreview">
          {{ t("orgMapping.confirm") }}
        </ElButton>
      </template>
    </FaDialog>
  </div>
</template>

<script setup lang="ts">
import type { UploadFile } from "element-plus";
import { ElMessage } from "element-plus";
import { computed, onMounted, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import {
  MAPPING_FIELDS,
  MAPPING_ROLES,
  OrgMappingAPI,
  type MappingField,
  type MappingGrant,
  type MappingPeriod,
  type MappingPreview,
  type MappingRole,
  type MappingRow,
  type MappingUserOption,
} from "@/api/module_perf/org_mapping";
import { orgTypeOptions } from "../../review/org-type";
import FaTable from "@/components/tables/fa-table/index.vue";
import FaDialog from "@/components/modal/fa-dialog/index.vue";

const props = defineProps<{ tab: "mapping" | "grants"; writable: boolean }>();
const { t, te } = useI18n();
const ROLE_FIELD: Record<MappingRole, MappingField> = {
  hrbp: "bp",
  dept_head: "dept_head",
  emt: "emt",
  contract_party_a: "contract_party_a",
};
const BASIC_FIELDS = MAPPING_FIELDS.filter(
  (key) => key !== "dept_head_employee_no" && !Object.values(ROLE_FIELD).includes(key)
);
const period = ref<number>();
const periods = ref<MappingPeriod[]>([]);
const rows = ref<MappingRow[]>([]);
const grants = ref<MappingGrant[]>([]);
const confirmed = ref(false);
const draft = ref<MappingRow[]>();
const preview = ref<MappingPreview>();
const previewDialog = ref(false);
const editDialog = ref(false);
const editRow = ref<MappingRow>();
const editUsers = ref<Partial<Record<MappingRole, number>>>({});
const editIdentities = ref<Partial<Record<MappingRole, string>>>({});
const userOptions = ref<MappingUserOption[]>([]);
let userOptionsRequest: Promise<void> | null = null;
const adding = ref(false);
const editIndex = ref(-1);
const keyword = ref("");
const loading = ref(false);
const busy = ref(false);
const periodLoading = ref(false);
const failed = ref(false);
const writeAllowed = ref(false);
let requestVersion = 0;

const canWrite = computed(
  () => props.writable && writeAllowed.value && !failed.value && !loading.value
);
const canConfirm = computed(
  () => canWrite.value && !!preview.value?.preview_token && preview.value.can_confirm
);
const mappingColumns = computed(() => [
  ...MAPPING_FIELDS.map((prop) => ({
    prop,
    label: t(`orgMapping.fields.${prop}`),
    minWidth:
      prop === "type" ? 186 : prop === "dept_head_employee_no" || prop === "emt" ? 150 : 115,
    showOverflowTooltip: true,
  })),
  ...(canWrite.value
    ? [
        {
          prop: "edit",
          label: t("orgMapping.operation"),
          useSlot: true,
          width: 156,
          fixed: "right" as const,
        },
      ]
    : []),
]);
const grantColumns = computed(() => [
  { prop: "department", label: t("orgMapping.fields.department"), minWidth: 140 },
  { prop: "user_name", label: t("orgMapping.person"), minWidth: 120 },
  {
    prop: "role_code",
    label: t("orgMapping.role"),
    minWidth: 140,
    formatter: (row: MappingGrant) => t(`orgMapping.roles.${row.role_code}`),
  },
]);
const issueColumns = computed(() => [
  { prop: "row", label: t("orgMapping.row"), width: 82 },
  {
    prop: "field",
    label: t("orgMapping.field"),
    minWidth: 150,
    formatter: (row: { field: string }) => {
      const key = `orgMapping.fields.${row.field}`;
      return te(key) ? t(key) : row.field;
    },
  },
  { prop: "message", label: t("orgMapping.issue"), minWidth: 300 },
]);
const matches = (values: string[]) =>
  !keyword.value ||
  values.some((value) => value?.toLocaleLowerCase().includes(keyword.value.toLocaleLowerCase()));
const visibleRows = computed(() =>
  (draft.value ?? rows.value)
    .map((row, index) => ({ ...row, index }))
    .filter((row) => matches(MAPPING_FIELDS.map((key) => row[key])))
);
const visibleGrants = computed(() =>
  grants.value.filter((row) =>
    matches([row.department, row.user_name, t(`orgMapping.roles.${row.role_code}`)])
  )
);
const periodLabel = (item: MappingPeriod) => item.name || item.period_code || String(item.id);

const route = useRoute();
function requestedPeriod() {
  return periods.value.find((item) => item.id === Number(route.query.period_id))?.id;
}
watch(
  () => route.fullPath,
  () => {
    if (route.name === "Dept" && route.query.tab === "mapping" && requestedPeriod() && !busy.value)
      period.value = requestedPeriod();
  }
);
async function loadPeriods() {
  periodLoading.value = true;
  failed.value = false;
  try {
    const response = await OrgMappingAPI.periods();
    periods.value = response.data.data ?? [];
    period.value =
      requestedPeriod() ??
      periods.value.find((item) => item.is_current)?.id ??
      periods.value[0]?.id;
  } catch {
    failed.value = true;
  } finally {
    periodLoading.value = false;
  }
}

async function loadPeriod() {
  const id = period.value;
  const version = ++requestVersion;
  rows.value = [];
  grants.value = [];
  confirmed.value = false;
  writeAllowed.value = false;
  failed.value = false;
  if (!id) return;
  loading.value = true;
  try {
    const response = await OrgMappingAPI.list(id);
    if (version !== requestVersion) return;
    rows.value = response.data.data.rows;
    grants.value = response.data.data.grants;
    confirmed.value = Boolean(response.data.data.confirmed);
    writeAllowed.value = response.data.data.can_write !== false;
  } catch {
    if (version === requestVersion) failed.value = true;
  } finally {
    if (version === requestVersion) loading.value = false;
  }
}

function discardDraft() {
  draft.value = undefined;
  preview.value = undefined;
  previewDialog.value = false;
}

watch(period, () => {
  discardDraft();
  editDialog.value = false;
  void loadPeriod();
});
onMounted(loadPeriods);

async function onFile(upload: UploadFile) {
  const file = upload.raw;
  const id = period.value;
  if (!file || !id || !canWrite.value || busy.value) return;
  if (!file.name.toLocaleLowerCase().endsWith(".xlsx")) {
    ElMessage.warning(t("orgMapping.xlsxOnly"));
    return;
  }
  busy.value = true;
  try {
    const result = await OrgMappingAPI.importPreview(id, file);
    draft.value = result.data.data.rows;
    preview.value = result.data.data;
    previewDialog.value = true;
  } catch {
    // The request client has already displayed the error.
  } finally {
    busy.value = false;
  }
}

function mappingFields(row?: MappingRow) {
  return Object.fromEntries(MAPPING_FIELDS.map((key) => [key, row?.[key] ?? ""])) as Record<
    MappingField,
    string
  >;
}

function loadUserOptions() {
  userOptionsRequest ??= OrgMappingAPI.userOptions()
    .then((response) => {
      userOptions.value = response.data.data ?? [];
    })
    .catch(() => {
      userOptionsRequest = null;
    });
  return userOptionsRequest;
}
watch(
  canWrite,
  (writable) => {
    if (writable) void loadUserOptions();
  },
  { immediate: true }
);

const userOptionLabel = (user: MappingUserOption) =>
  user.employee_no ? `${user.name}（${user.employee_no}）` : user.name;

/** 打开编辑时按已有 user_ids、已确认授权、工号或唯一姓名回填责任人下拉 */
function resolveExistingUsers(row: MappingRow) {
  const resolved: Partial<Record<MappingRole, number>> = {};
  const known = (id?: number) =>
    id !== undefined && userOptions.value.some((user) => user.id === id) ? id : undefined;
  for (const role of MAPPING_ROLES) {
    const grant = grants.value.find(
      (item) => item.department === row.department && item.role_code === role
    );
    let userId = known(row.user_ids?.[role]) ?? known(grant?.user_id);
    if (userId === undefined && role === "dept_head" && row.dept_head_employee_no) {
      userId = userOptions.value.find((user) => user.employee_no === row.dept_head_employee_no)?.id;
    }
    if (userId === undefined && row[ROLE_FIELD[role]]) {
      const matches = userOptions.value.filter((user) => user.name === row[ROLE_FIELD[role]]);
      if (matches.length === 1) userId = matches[0]?.id;
    }
    if (userId !== undefined) resolved[role] = userId;
  }
  return resolved;
}

function onPickUser(role: MappingRole, value: unknown) {
  if (!editRow.value) return;
  const userId = typeof value === "number" ? value : undefined;
  const option =
    userId === undefined ? undefined : userOptions.value.find((user) => user.id === userId);
  delete editIdentities.value[role];
  if (!option) {
    delete editUsers.value[role];
    editRow.value[ROLE_FIELD[role]] = "";
    if (role === "dept_head") editRow.value.dept_head_employee_no = "";
    return;
  }
  editUsers.value[role] = option.id;
  editRow.value[ROLE_FIELD[role]] = option.name;
  if (role === "dept_head") editRow.value.dept_head_employee_no = option.employee_no ?? "";
}

async function startAdd() {
  await loadUserOptions();
  adding.value = true;
  editIndex.value = (draft.value ?? rows.value).length;
  editRow.value = mappingFields();
  editUsers.value = {};
  editIdentities.value = {};
  editDialog.value = true;
}

function removeRow(index: number) {
  draft.value = (draft.value ?? rows.value).filter((_, i) => i !== index);
  preview.value = undefined;
}

async function startEdit(index: number) {
  const row = (draft.value ?? rows.value)[index];
  if (!row) return;
  await loadUserOptions();
  adding.value = false;
  editIndex.value = index;
  const draftRow = { ...row };
  editUsers.value = resolveExistingUsers(draftRow);
  editIdentities.value = { ...row.identities };
  for (const role of MAPPING_ROLES) {
    const userId = editUsers.value[role];
    const option =
      userId === undefined ? undefined : userOptions.value.find((user) => user.id === userId);
    if (!option) continue;
    draftRow[ROLE_FIELD[role]] = option.name;
    if (role === "dept_head") draftRow.dept_head_employee_no = option.employee_no ?? "";
  }
  editRow.value = draftRow;
  editDialog.value = true;
}

function saveDraftRow() {
  if (!editRow.value || editIndex.value < 0) return;
  if (!editRow.value.type || !editRow.value.department) {
    ElMessage.warning(t("orgMapping.required"));
    return;
  }
  const user_ids: Partial<Record<MappingRole, number>> = {};
  for (const role of MAPPING_ROLES) {
    const userId = editUsers.value[role];
    if (typeof userId === "number") user_ids[role] = userId;
  }
  const identities: Partial<Record<MappingRole, string>> = {};
  for (const role of MAPPING_ROLES) {
    const identity = editIdentities.value[role];
    if (identity) identities[role] = identity;
  }
  const updated = [...(draft.value ?? rows.value)];
  updated[editIndex.value] = {
    ...mappingFields(editRow.value),
    user_ids,
    identities,
  };
  draft.value = updated;
  preview.value = undefined;
  editDialog.value = false;
}

async function previewDraft() {
  if (!period.value || !draft.value || !canWrite.value || busy.value) return;
  busy.value = true;
  try {
    const result = await OrgMappingAPI.preview(period.value, draft.value);
    draft.value = result.data.data.rows;
    preview.value = result.data.data;
    previewDialog.value = true;
  } catch {
    // The request client has already displayed the error.
  } finally {
    busy.value = false;
  }
}

async function confirmPreview() {
  if (!period.value || !preview.value || !canConfirm.value || busy.value) return;
  busy.value = true;
  try {
    await OrgMappingAPI.confirm(period.value, preview.value);
    discardDraft();
    await loadPeriod();
    ElMessage.success(t("orgMapping.saved"));
  } catch {
    preview.value = undefined;
    previewDialog.value = false;
  } finally {
    busy.value = false;
  }
}
</script>

<style scoped>
.personnel-mapping {
  display: flex;
  flex: 1 0 430px;
  flex-direction: column;
  gap: var(--fa-card-gap);
  min-height: 0;
}

.personnel-mapping > .fa-table-card {
  min-height: var(--fa-list-min-height);
  margin-top: 0;
}

.mapping-filter {
  display: grid;
  gap: 4px;
  min-width: 180px;
  font-size: var(--font-size-body);
  color: var(--el-text-color-regular);
}

.mapping-fields {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(230px, 1fr));
  gap: 16px;
}
</style>
