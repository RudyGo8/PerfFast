<!-- 用户管理：搜索（角色/所属部门/责任部门分开筛选）+ 占满宽度的表格 -->
<template>
  <div class="fa-full-height">
    <FaSearchBar
      v-show="showSearchBar"
      ref="searchBarRef"
      v-model="searchForm"
      :items="userSearchItems"
      :rules="searchBarRules"
      :span="4"
      :is-expand="true"
      :show-expand="false"
      :show-reset="true"
      :show-search="true"
      :disabled-search="false"
      @search="handleSearchBarSearch"
      @reset="onResetSearch"
    />

    <FaCard class="fa-table-card" :style="{ 'margin-top': showSearchBar ? '12px' : '0' }">
      <FaTableHeader
        v-model:columns="columnChecks"
        v-model:showSearchBar="showSearchBar"
        :loading="loading"
        @refresh="refreshData"
      >
        <template #left>
          <div class="inline-flex flex-wrap items-center gap-3">
            <FaTableHeaderLeft
              :remove-ids="selectedIds"
              :perm-create="['module_system:user:create']"
              :perm-import="['module_system:user:import']"
              :perm-export="['module_system:user:export']"
              :perm-delete="['module_system:user:delete']"
              :perm-patch="['module_system:user:patch']"
              :import-loading="uploadLoading"
              :delete-loading="batchDeleting"
              :create-loading="createLoading"
              :more-loading="moreLoading"
              @add="handleAdd"
              @import="openImport"
              @export="openExport"
              @delete="handleBatchDelete"
              @more="handleMoreClick"
            />
            <div class="inline-flex items-center gap-2">
              <ElSwitch
                v-model="rosterScope"
                active-value="current"
                inactive-value="all"
                @change="handleRosterScopeChange"
              />
              <span class="text-sm text-(--el-text-color-secondary)">
                {{
                  rosterScope === "current"
                    ? t("module_system.user.scopeCurrent")
                    : t("module_system.user.scopeAll")
                }}
              </span>
            </div>
          </div>
        </template>
      </FaTableHeader>

      <FaTable
        ref="faTableRef"
        row-key="id"
        :loading="loading"
        :data="data"
        :columns="columns"
        :pagination="pagination"
        @selection-change="onTableSelectionChange"
        @pagination:size-change="handleSizeChange"
        @pagination:current-change="handleCurrentChange"
      />
    </FaCard>

    <FaDrawer
      v-model="dialogVisible.visible"
      :title="dialogVisible.title"
      append-to-body
      :size="drawerSize"
      :form-mode="dialogVisible.type"
      :confirm-loading="submitLoading"
      @cancel="handleCloseDialog"
      @close="handleCloseDialog"
      @confirm="handleSubmit()"
    >
      <template v-if="dialogVisible.type === 'detail'">
        <FaDescriptions
          :column="4"
          :data="detailFormData"
          :items="userDetailItems"
          :scrollbar="false"
        >
          <!-- 头像 → 自定义渲染 -->
          <template #avatar="{ row }">
            <ElAvatar v-if="row?.avatar" :src="row?.avatar as string" :size="40" />
            <ElAvatar v-else icon="UserFilled" size="small" />
          </template>
          <!-- 性别 → 三种状态 Tag -->
          <template #gender="{ row }">
            <FaStatusTag
              v-if="row?.gender === '0'"
              type="success"
              :label="t('module_system.user.genderMale')"
            />
            <FaStatusTag
              v-else-if="row?.gender === '1'"
              type="warning"
              :label="t('module_system.user.genderFemale')"
            />
            <FaStatusTag v-else type="info" :label="t('module_system.user.genderUnknown')" />
          </template>
          <!-- 角色 → 系统角色（后端回传名称，管理员显示「管理员」）；业务角色单独展示 -->
          <template #roles="{ row }">
            {{
              (row as UserInfo).system_roles
                ?.map((role) => role.name)
                .join(t("module_system.user.sep")) || "—"
            }}
          </template>
          <!-- 业务角色 → 有效角色（含周期责任角色） -->
          <template #business="{ row }">
            <template v-if="(row as UserInfo).business_roles?.length">
              <ElTag
                v-for="role in (row as UserInfo).business_roles"
                :key="role.code"
                type="warning"
                size="small"
                class="mr-1"
              >
                {{ role.name }}
              </ElTag>
            </template>
            <span v-else>—</span>
          </template>
          <!-- 责任部门 → 当前周期映射授权，只读 -->
          <template #responsible="{ row }">
            <div v-if="(row as UserInfo).responsible_depts?.length" class="flex flex-col gap-1">
              <span v-for="dept in (row as UserInfo).responsible_depts" :key="dept.id">
                {{
                  t("module_system.user.responsibleDeptItem", {
                    dept: dept.name,
                    roles: dept.roles.join(t("module_system.user.sep")),
                  })
                }}
              </span>
            </div>
            <span v-else>—</span>
          </template>
          <!-- 岗位 → 根据 IDs 从选项解析名称 -->
          <template #positions="{ row }">
            {{ resolveLabels((row as UserInfo).position_ids, positionOptions) }}
          </template>
        </FaDescriptions>
      </template>
      <template v-else>
        <ElTabs v-model="formTab" class="user-grant-tabs">
          <ElAlert
            v-if="formTab === 'basic' && (deptLoadFailed || positionsLoadFailed)"
            :title="t('module_system.user.msgBasicOptionsLoadFailed')"
            type="warning"
            :closable="false"
          >
            <ElButton link type="primary" @click="loadBasicOptions">{{
              t("common.retry")
            }}</ElButton>
          </ElAlert>
          <ElTabPane :label="t('module_system.user.tabBasic')" name="basic">
            <p v-if="dialogVisible.type === 'create'" class="user-grant-hint">
              {{ t("module_system.user.hintCreateThenGrant") }}
            </p>
            <FaForm
              :key="userFormRenderKey"
              ref="dataFormRef"
              v-model="formData"
              :items="userBasicFormItems"
              :rules="rules"
              label-suffix=":"
              :label-width="100"
              label-position="right"
              :span="24"
              :gutter="16"
              :show-reset="false"
              :show-submit="false"
              class="crud-dialog-art-form"
            >
              <template #dept_id>
                <ElTreeSelect
                  v-model="formData.dept_id"
                  :placeholder="t('module_system.user.parentDeptPlaceholder')"
                  :data="deptOptions"
                  :disabled="!deptOptions"
                  :props="{ children: 'children', label: 'label', disabled: 'disabled' }"
                  filterable
                  check-strictly
                  :render-after-expand="false"
                />
              </template>
              <template #position_ids>
                <ElSelect
                  v-model="formData.position_ids"
                  multiple
                  :placeholder="t('module_system.user.positionPlaceholder')"
                  :disabled="!positionOptions"
                  filterable
                >
                  <ElOption
                    v-for="item in positionOptions"
                    :key="item.value"
                    :label="item.label"
                    :value="item.value"
                  />
                </ElSelect>
              </template>
            </FaForm>
          </ElTabPane>

          <ElTabPane
            v-if="canViewSystemRoles"
            :label="$t('roleManagement.roleAssignments')"
            name="roles"
            :disabled="!formData.id"
          >
            <ElAlert
              v-if="roleLoadFailed"
              :title="t('module_system.user.msgRoleLoadFailed')"
              type="error"
              :closable="false"
            >
              <ElButton link type="primary" @click="loadSystemRoles">{{
                t("common.retry")
              }}</ElButton>
            </ElAlert>
            <div v-else class="user-grant-panel">
              <ElSelect
                v-model="formData.role_ids"
                class="w-full"
                multiple
                :placeholder="t('module_system.user.rolePlaceholder')"
                filterable
                :loading="rolesLoading"
                :disabled="!canUpdateUser || !systemRolesReady"
              >
                <ElOption
                  v-for="item in systemRoleOptions"
                  :key="item.value"
                  :label="item.label"
                  :value="item.value"
                />
              </ElSelect>
            </div>
          </ElTabPane>

          <ElTabPane
            v-if="canViewBusinessIdentity"
            :label="$t('roleManagement.scopedRoleAssignments')"
            name="business"
            :disabled="!formData.id"
          >
            <ElSkeleton v-if="businessLoading" :rows="4" animated />
            <ElAlert
              v-else-if="businessLoadFailed"
              :title="t('module_system.user.msgBusinessLoadFailed')"
              type="error"
              :closable="false"
            >
              <ElButton link type="primary" @click="loadBusinessContext(formData.id)">{{
                t("common.retry")
              }}</ElButton>
            </ElAlert>
            <div v-else class="user-grant-panel">
              <ElAlert
                v-if="periodResponsibilities.length"
                :title="t('module_system.user.msgPeriodReadonly')"
                type="info"
                :closable="false"
              />
              <div
                v-for="item in periodResponsibilities"
                :key="`${item.role_code}-${item.dept_id}`"
                class="user-grant-row"
              >
                <ElTag type="warning" size="small">{{ item.role_name }}</ElTag>
                <span class="text-sm text-(--el-text-color-regular)">{{ item.dept_name }}</span>
              </div>
              <ElAlert
                v-if="businessDeptLoadFailed"
                :title="t('module_system.user.msgBusinessDeptLoadFailed')"
                type="warning"
                :closable="false"
              >
                <ElButton link type="primary" @click="loadBusinessDepartments">{{
                  t("common.retry")
                }}</ElButton>
              </ElAlert>
              <div v-for="role in businessRoleRows" :key="role.code" class="user-grant-row">
                <ElCheckbox
                  v-model="role.checked"
                  :disabled="!canEditBusinessGrants || (!role.active && !role.checked)"
                >
                  {{ role.name }}{{ role.active ? "" : t("module_system.user.disabledSuffix") }}
                </ElCheckbox>
                <ElTreeSelect
                  v-model="role.dept_ids"
                  class="flex-1 min-w-0"
                  multiple
                  collapse-tags
                  collapse-tags-tooltip
                  clearable
                  filterable
                  :data="businessDeptOptions"
                  :props="{ children: 'children', label: 'label' }"
                  :render-after-expand="false"
                  :disabled="!canEditBusinessGrants || !role.checked || !role.active"
                  :placeholder="t('module_system.user.deptScopePlaceholder')"
                />
              </div>
            </div>
          </ElTabPane>
        </ElTabs>
      </template>
      <template #footer>
        <ElButton @click="handleCloseDialog">{{
          dialogVisible.type === "detail" ? t("common.close") : t("common.cancel")
        }}</ElButton>
        <ElButton
          v-if="dialogVisible.type !== 'detail'"
          type="primary"
          :loading="submitLoading"
          :disabled="!canSaveTab"
          @click="handleSubmit"
        >
          {{ saveTabLabel }}
        </ElButton>
      </template>
    </FaDrawer>

    <FaDialog
      v-model="responsibilityDialogVisible"
      :title="
        t('module_system.user.responsibleDeptTitle', {
          name: responsibilityUser.name ?? responsibilityUser.username ?? '',
        })
      "
      width="620px"
      form-mode="detail"
      @close="responsibilityDialogVisible = false"
    >
      <FaTable
        :data="responsibilityUser.responsible_depts ?? []"
        :columns="responsibilityColumns"
        row-key="id"
      />
    </FaDialog>

    <FaImportDialog
      v-model="importVisible"
      :content-config="userImportContentConfig"
      default-template-file-name="user_import_template.xlsx"
      :loading="uploadLoading"
      @upload="handleImportUpload"
    />

    <FaExportDialog
      v-model="exportVisible"
      :content-config="userExportContentConfig"
      :query-params="exportQueryParams"
      :page-data="data"
      :selection-data="selectedRows"
    />
  </div>
</template>

<script setup lang="ts">
defineOptions({
  name: "User",
  inheritAttrs: false,
});

import { UserFilled } from "@element-plus/icons-vue";

import { useAppStore } from "@stores";
import { DeviceEnum } from "@/enums/settings/device.enum";
import { confirmToggleStatus } from "@/hooks/core/useConfirm";

import UserAPI, {
  type UserForm,
  type UserInfo,
  type UserPageQuery,
} from "@/api/module_system/user";
import {
  formatTree,
  renderTableOperationCell,
  resolveStatusColumns,
  stripPaginationParams,
  cleanEmptyArrayParams,
  toCrudCols,
  type TableOperationAction,
} from "@utils";
import PositionAPI from "@/api/module_system/position";
import DeptAPI from "@/api/module_system/dept";
import RoleAPI, { type RoleOption } from "@/api/module_system/role";
import PerfDeptAPI from "@/api/module_perf/dept";
import PerfRoleAPI, { type PerfRoleItem } from "@/api/module_perf/role";
import PerfUserAPI, { type PerfUserPeriodResponsibility } from "@/api/module_perf/user";
import { useAuth } from "@/hooks/core/useAuth";
import { useUserStore } from "@stores";
import type { DescriptionsItem } from "@/components/display/fa-descriptions/index.vue";
import type { SearchFormItem } from "@/components/forms/fa-search-bar/index.vue";
import FaSearchBar from "@/components/forms/fa-search-bar/index.vue";
import type { FormItem } from "@/components/forms/fa-form/index.vue";
import FaForm from "@/components/forms/fa-form/index.vue";
import FaTableHeader from "@/components/tables/fa-table-header/index.vue";
import FaTable from "@/components/tables/fa-table/index.vue";
import FaDrawer from "@/components/modal/fa-drawer/index.vue";
import FaDescriptions from "@/components/display/fa-descriptions/index.vue";
import type { IContentConfig, IObject } from "@/components/modal/types";
import { ElButton, ElMessage, ElMessageBox, ElTag } from "element-plus";

const { t } = useI18n();
const userStore = useUserStore();

type UserSearchForm = {
  /** 关键词：姓名 / 账号 / 工号 */
  keyword?: string;
  role_id?: number;
  /** 当前周期责任部门（周期映射授权） */
  responsible_dept_id?: number;
  status?: number;
};

function buildUserReplaceParams(u: UserSearchForm): Record<string, unknown> {
  return {
    keyword: u.keyword,
    role_id: u.role_id,
    responsible_dept_id: u.responsible_dept_id,
    status: u.status,
  };
}

/** 名册范围由后端读取当前考核周期，页面不再写死周期编码 */
const rosterScope = ref<"current" | "all">("current");

function fetchUserTableList(params: Record<string, unknown>) {
  return UserAPI.listUser({
    page_no: 1,
    page_size: 10,
    ...params,
    roster_scope: rosterScope.value,
  });
}

async function handleRosterScopeChange() {
  await getData();
}

function buildUserRowActions(
  row: UserInfo,
  ctx: {
    onResetPwd: (row: UserInfo) => void;
    onDetail: (id: number) => void;
    onEdit: (id: number) => void;
    onDelete: (id: number, name: string) => void;
  }
): TableOperationAction[] {
  const sys = row.is_superuser === true;
  const all: TableOperationAction[] = [
    {
      key: "resetPwd",
      label: t("module_system.user.actionResetPwd"),
      artType: "edit",
      icon: "ri:refresh-line",
      perm: "module_system:user:update",
      disabled: sys,
      run: () => {
        if (sys) return;
        ctx.onResetPwd(row);
      },
    },
    {
      key: "detail",
      label: t("module_system.user.actionDetail"),
      artType: "view",
      perm: "module_system:user:detail",
      run: () => ctx.onDetail(row.id!),
    },
    {
      key: "edit",
      label: t("common.edit"),
      artType: "edit",
      perm: "module_system:user:update",
      disabled: sys,
      run: () => {
        if (sys) return;
        ctx.onEdit(row.id!);
      },
    },
    {
      key: "delete",
      label: t("common.delete"),
      artType: "delete",
      perm: "module_system:user:delete",
      disabled: sys,
      run: () => {
        if (sys) return;
        ctx.onDelete(row.id!, row.name ?? row.username ?? "");
      },
    },
  ];
  return all;
}

function formatUserOperationCell(row: UserInfo, ctx: Parameters<typeof buildUserRowActions>[1]) {
  const actions = buildUserRowActions(row, ctx);
  return renderTableOperationCell(actions, {
    wrapperClass: "inline-flex flex-wrap items-center justify-end gap-1 user-table-actions",
  });
}

/** 角色列 = 系统角色（含管理员）+ 有效业务角色，管理员账号不再显示为空 */
function roleTags(row: UserInfo) {
  const names = [row.system_roles ?? [], row.business_roles ?? []]
    .flat()
    .map((role) => role.name)
    .filter((name): name is string => Boolean(name));
  const unique = [...new Set(names)];
  if (!unique.length) return "—";
  return h(
    "div",
    { class: "inline-flex flex-wrap justify-center gap-1" },
    unique.map((name) => h(ElTag, { key: name, size: "small", type: "info" }, () => name))
  );
}

const responsibilityDialogVisible = ref(false);
const responsibilityUser = ref<UserInfo>({});

const responsibilityColumns = [
  {
    prop: "name",
    label: t("orgMapping.fields.department"),
    minWidth: 160,
    showOverflowTooltip: true,
  },
  {
    prop: "roles",
    label: t("orgMapping.role"),
    minWidth: 200,
    formatter: (row: NonNullable<UserInfo["responsible_depts"]>[number]) =>
      row.roles.join(t("module_system.user.sep")),
  },
];

function responsibleDeptCell(row: UserInfo) {
  const count = row.responsible_depts?.length ?? 0;
  if (!count) return "—";
  return h(
    ElButton,
    {
      link: true,
      type: "primary",
      onClick: () => {
        responsibilityUser.value = row;
        responsibilityDialogVisible.value = true;
      },
    },
    () => t("module_system.user.countItems", { count })
  );
}

const dataFormRef = ref<InstanceType<typeof FaForm> | null>(null);
const userFormRenderKey = ref(0);
const submitLoading = ref(false);
const uploadLoading = ref(false);
const createLoading = ref(false);
const moreLoading = ref(false);

const appStore = useAppStore();
const drawerSize = computed(() => (appStore.device === DeviceEnum.DESKTOP ? "580px" : "90%"));
/** 所属部门选项（系统部门树） */
const deptOptions = ref<OptionType[]>();
/** 责任部门选项（考核部门树） */
const businessDeptOptions = ref<OptionType[]>();
const roleOptions = ref<RoleOption[]>([]);
const positionOptions = ref<OptionType[]>();
const { importVisible, exportVisible, openImport, openExport } = useImportExport();
const detailFormData = ref<UserInfo>({});

const { hasAuth } = useAuth();
const canUpdateUser = computed(() => hasAuth("module_system:user:update"));
const canViewSystemRoles = computed(() => hasAuth("module_system:role:query"));
const canViewBusinessIdentity = computed(
  () => hasAuth("module_perf:user:query") && hasAuth("module_perf:role:query")
);
const canAssignBusinessIdentity = computed(() => hasAuth("module_perf:user:assign"));

interface OptionItem {
  value: number;
  label: string;
  disabled?: boolean;
}

const originalSystemRoleIds = ref<number[]>();
const rolesLoading = ref(false);
const roleLoadFailed = ref(false);
const systemRolesReady = computed(
  () =>
    canViewSystemRoles.value &&
    originalSystemRoleIds.value !== undefined &&
    !rolesLoading.value &&
    !roleLoadFailed.value
);
const systemRoleOptions = computed(() => {
  const options: OptionItem[] = roleOptions.value.filter((option) => option.category === "system");
  const activeIds = new Set(options.map((option) => option.value));
  for (const id of originalSystemRoleIds.value ?? []) {
    if (!activeIds.has(id))
      options.push({ value: id, label: t("module_system.user.roleUnavailable", { id }) });
  }
  return options;
});

function resolveLabels(
  ids: (number | undefined)[] | undefined,
  options: Pick<OptionType, "value" | "label">[] | undefined
): string {
  if (!ids || !Array.isArray(ids) || !options) return "";
  return ids
    .filter((id): id is number => id !== undefined && id !== null)
    .map((id) => options.find((o) => o.value === id)?.label ?? String(id))
    .join(t("module_system.user.sep"));
}

// 用户详情描述项配置 —— 数据驱动 + 关键字段用具名插槽覆盖
const userDetailItems: DescriptionsItem[] = [
  { label: t("module_system.user.id"), prop: "id" },
  { label: t("module_system.user.avatar"), prop: "avatar", slot: "avatar" }, // 自定义插槽渲染
  { label: t("module_system.user.account"), prop: "username" },
  { label: t("module_system.user.employeeNo"), prop: "employee_no" },
  { label: t("module_system.user.username"), prop: "name" },
  { label: t("module_system.user.gender"), prop: "gender", slot: "gender" }, // 三种状态 Tag
  { label: t("orgMapping.fields.department"), prop: "dept_name" },
  { label: t("module_system.user.systemRole"), prop: "roles", slot: "roles" }, // 数组 join 渲染
  { label: t("workbench.role"), prop: "business", slot: "business" }, // 有效业务角色（含周期责任角色）
  {
    label: t("module_system.user.responsibleDept"),
    prop: "responsible_depts",
    slot: "responsible",
  }, // 当前周期映射授权（只读）
  { label: t("module_system.user.position"), prop: "positions", slot: "positions" }, // 数组 join 渲染
  { label: t("module_system.user.email"), prop: "email" },
  { label: t("module_system.user.mobile"), prop: "mobile" },
  {
    label: t("module_system.user.isSuperuser"),
    prop: "is_superuser",
    tag: {
      map: {
        true: { type: "success", text: t("module_system.user.yes") },
        false: { type: "info", text: t("module_system.user.no") },
      },
    },
  },
  {
    label: t("module_system.user.status"),
    prop: "status",
    tag: {
      map: {
        0: { type: "success", text: t("module_system.user.enabled") },
        1: { type: "danger", text: t("module_system.user.disabled") },
      },
    },
  },
  { label: t("module_system.user.lastLogin"), prop: "last_login" },
  { label: t("module_system.user.createdBy"), prop: "created_by.name" },
  { label: t("module_system.user.updatedBy"), prop: "updated_by.name" },
  { label: t("module_system.user.createdTime"), prop: "created_time" },
  { label: t("module_system.user.updatedTime"), prop: "updated_time" },
  { label: t("module_system.user.description"), prop: "description", span: 4 },
];

// 基本信息页签表单配置 —— 部门树、岗位多选用插槽渲染；系统角色与业务身份各自独立页签
const userBasicFormItems = computed<FormItem[]>(() => [
  {
    key: "username",
    label: t("module_system.user.account"),
    type: "input",
    props: {
      placeholder: t("module_system.user.accountPlaceholder"),
      disabled: !!formData.value.id,
    },
  },
  {
    key: "employee_no",
    label: t("module_system.user.employeeNo"),
    type: "input",
    hidden: !userStore.basicInfo.is_admin && !formData.value.employee_no,
    props: { maxlength: 64, disabled: !userStore.basicInfo.is_admin, clearable: true },
  },
  {
    key: "name",
    label: t("module_system.user.username"),
    type: "input",
    props: { placeholder: t("module_system.user.usernamePlaceholder") },
  },
  {
    key: "gender",
    label: t("module_system.user.gender"),
    type: "select",
    props: {
      placeholder: t("module_system.user.genderPlaceholder"),
      options: [
        { label: t("module_system.user.genderMale"), value: "0" },
        { label: t("module_system.user.genderFemale"), value: "1" },
        { label: t("module_system.user.genderUnknown"), value: "2" },
      ],
    },
  },
  {
    key: "mobile",
    label: t("module_system.user.mobile"),
    type: "input",
    props: { placeholder: t("module_system.user.mobilePlaceholder"), maxlength: 11 },
  },
  {
    key: "email",
    label: t("module_system.user.email"),
    type: "input",
    props: { placeholder: t("module_system.user.emailPlaceholder"), maxlength: 50 },
  },
  {
    key: "dept_id",
    label: t("orgMapping.fields.department"),
    type: "input" /* 实际渲染由 #dept_id 插槽接管 */,
  },
  {
    key: "position_ids",
    label: t("module_system.user.position"),
    type: "input" /* 实际渲染由 #position_ids 插槽接管 */,
  },
  {
    key: "password",
    label: t("module_system.user.password"),
    type: "input",
    hidden: !!formData.value.id,
    props: {
      placeholder: t("module_system.user.passwordPlaceholder"),
      type: "password",
      showPassword: true,
      clearable: true,
    },
  },
  {
    key: "status",
    label: t("module_system.user.status"),
    type: "radiogroup",
    props: {
      options: [
        { label: t("module_system.user.enabled"), value: 0 },
        { label: t("module_system.user.disabled"), value: 1 },
      ],
    },
  },
  {
    key: "description",
    label: t("module_system.user.description"),
    type: "input",
    props: {
      type: "textarea",
      rows: 4,
      maxlength: 100,
      showWordLimit: true,
      placeholder: t("module_system.user.descriptionPlaceholder"),
    },
  },
]);

const searchForm = ref<UserSearchForm>({
  keyword: undefined,
  role_id: undefined,
  responsible_dept_id: undefined,
  status: undefined,
});

const showSearchBar = ref(true);
const searchBarRef = ref<InstanceType<typeof FaSearchBar> | null>(null);
const searchBarRules: Record<string, unknown> = {};

const STATUS_OPTIONS = [
  { label: t("module_system.user.enabled"), value: 0 },
  { label: t("module_system.user.disabled"), value: 1 },
] as const;

/** 用户管理筛选选项（后端统一给出启用范围，页面不做二次过滤） */
const roleFilterOptions = ref<OptionType[]>([]);
const responsibleDeptOptions = ref<OptionType[]>([]);

const userSearchItems = computed<SearchFormItem[]>(() => [
  {
    label: t("module_system.user.keyword"),
    key: "keyword",
    type: "input",
    span: 5,
    props: { placeholder: t("module_system.user.keywordPlaceholder"), clearable: true },
  },
  {
    label: t("module_system.user.role"),
    key: "role_id",
    type: "select",
    span: 5,
    props: {
      placeholder: t("module_system.user.rolePlaceholder"),
      options: roleFilterOptions.value,
      clearable: true,
      filterable: true,
    },
  },
  {
    label: t("module_system.user.responsibleDept"),
    key: "responsible_dept_id",
    type: "select",
    span: 5,
    props: {
      placeholder: t("module_system.user.responsibleDeptPlaceholder"),
      options: responsibleDeptOptions.value,
      clearable: true,
      filterable: true,
    },
  },
  {
    label: t("module_system.user.status"),
    key: "status",
    type: "select",
    span: 5,
    props: {
      placeholder: t("module_system.user.statusPlaceholder"),
      options: STATUS_OPTIONS,
      clearable: true,
    },
  },
]);

const faTableRef = ref<{ elTableRef?: { clearSelection: () => void } } | null>(null);
const { selectedRows, selectedIds, batchDeleting, onTableSelectionChange } =
  useTableSelection<UserInfo>();

async function handleResetPassword(row: UserInfo) {
  try {
    const { value } = await ElMessageBox.prompt(
      t("module_system.user.msgResetPwdPrompt", { username: row.username ?? "" }),
      t("module_system.user.actionResetPwd"),
      {
        confirmButtonText: t("common.confirm"),
        cancelButtonText: t("common.cancel"),
        inputType: "password",
        inputErrorMessage: t("module_system.user.passwordPlaceholder"),
        draggable: true,
      }
    );
    if (!value || value.length < 6) {
      ElMessage.warning(t("module_system.user.msgPasswordTooShort"));
      return;
    }
    await UserAPI.resetUserPassword(row.id!, { password: value });
  } catch {
    // 用户取消
  }
}

async function deleteUserRow(id: number, name: string) {
  try {
    await confirmDelete(t("module_system.user.msgConfirmDelete", { name }));
    await UserAPI.deleteUser([id]);
    const idSet = [id];
    if (userStore.basicInfo.id && idSet.includes(userStore.basicInfo.id)) {
      userStore.clearUserInfo();
    }
    // 成功 / 失败提示由 axios 拦截器统一处理
    faTableRef.value?.elTableRef?.clearSelection();
    await refreshRemove();
  } catch {
    // 用户取消
  }
}

const opCtx = {
  onResetPwd: handleResetPassword,
  onDetail: (id: number) => void handleOpenDialog("detail", id),
  onEdit: (id: number) => void handleOpenDialog("update", id),
  onDelete: deleteUserRow,
};

const {
  columns,
  columnChecks,
  data,
  loading,
  pagination,
  searchParams,
  getData,
  replaceSearchParams,
  resetSearchParams,
  handleSizeChange,
  handleCurrentChange,
  refreshData,
  refreshCreate,
  refreshUpdate,
  refreshRemove,
} = useTable({
  core: {
    apiFn: fetchUserTableList,
    apiParams: {
      page_no: 1,
      page_size: 20,
    },
    columnsFactory: resolveStatusColumns<UserInfo>(() => [
      { type: "selection", width: 48, fixed: "left" },
      { type: "globalIndex", width: 56, label: t("table.column.index"), align: "right" },
      {
        prop: "avatar",
        label: t("module_system.user.avatar"),
        width: 72,
        align: "center",
        formatter: (row: UserInfo) =>
          h(
            ElAvatar,
            {
              size: 40,
              src: row.avatar || undefined,
            },
            () => (!row.avatar ? h(UserFilled) : undefined)
          ),
      },
      {
        prop: "username",
        label: t("module_system.user.account"),
        minWidth: 100,
        showOverflowTooltip: true,
      },
      {
        prop: "name",
        label: t("module_system.user.username"),
        minWidth: 100,
        showOverflowTooltip: true,
      },
      {
        prop: "status",
        label: t("module_system.user.status"),
        width: 88,
        status: {
          0: { type: "success", text: t("module_system.user.enabled") },
          1: { type: "danger", text: t("module_system.user.disabled") },
        },
      },
      {
        prop: "dept_name",
        label: t("module_system.user.owningDept"),
        minWidth: 120,
        showOverflowTooltip: true,
        formatter: (row: UserInfo) => row.dept_name || t("module_system.user.unset"),
      },
      {
        prop: "system_roles",
        label: t("module_system.user.role"),
        minWidth: 180,
        formatter: (row: UserInfo) => roleTags(row),
      },
      {
        prop: "responsible_depts",
        label: t("module_system.user.responsibleDept"),
        minWidth: 110,
        align: "center",
        formatter: (row: UserInfo) => responsibleDeptCell(row),
      },
      {
        prop: "gender",
        label: t("module_system.user.gender"),
        width: 88,
        status: {
          "0": { type: "success", text: t("module_system.user.genderMale") },
          "1": { type: "warning", text: t("module_system.user.genderFemale") },
        },
      },
      {
        prop: "created_time",
        label: t("module_system.user.createdTime"),
        width: 168,
        sortable: true,
        showOverflowTooltip: true,
      },
      {
        prop: "updated_time",
        label: t("module_system.user.updatedTime"),
        width: 168,
        sortable: true,
        showOverflowTooltip: true,
      },
      {
        prop: "operation",
        label: t("orgMapping.operation"),
        width: 280,
        fixed: "right",
        align: "center",
        formatter: (row: UserInfo) => formatUserOperationCell(row, opCtx),
      },
    ]),
  },
});

const userCrudCols = toCrudCols(columns);

const exportQueryParams = computed(() => {
  const sp = stripPaginationParams(searchParams);
  const q = cleanEmptyArrayParams(sp) as Record<string, unknown>;
  if (typeof q.status === "string") {
    const s = q.status;
    if (s === "true" || s === "false") {
      q.status = s === "true";
    }
  }
  return q;
});

const userImportContentConfig = computed<IContentConfig>(() => ({
  permPrefix: "module_system:user",
  cols: userCrudCols.value,
  indexAction: async () => ({}),
  importTemplate: () => UserAPI.downloadTemplateUser(),
}));

const userExportContentConfig = computed(() => ({
  permPrefix: "module_system:user",
  cols: userCrudCols.value,
  exportsBlobAction: async (params: IObject) => {
    const merged = cleanEmptyArrayParams({
      ...(exportQueryParams.value as Record<string, unknown>),
      ...params,
    } as Record<string, unknown>) as Record<string, unknown>;
    if (typeof merged.status === "string") {
      const s = merged.status;
      if (s === "true" || s === "false") {
        merged.status = s === "true";
      }
    }
    const res = await UserAPI.exportUser({
      ...merged,
      roster_scope: rosterScope.value,
    } as UserPageQuery);
    return res.data as Blob;
  },
}));

const formData = ref<UserForm>({
  id: undefined,
  username: undefined,
  employee_no: undefined,
  name: undefined,
  dept_id: undefined,
  dept_name: undefined,
  role_ids: undefined,
  role_names: undefined,
  position_ids: undefined,
  position_names: undefined,
  password: undefined,
  gender: undefined,
  email: undefined,
  mobile: undefined,
  is_superuser: false,
  status: 0,
  description: undefined,
});

const { dialogVisible } = useCrudDialog();

const rules = computed(() => ({
  username: formData.value.id
    ? []
    : [
        { required: true, message: t("module_system.user.accountPlaceholder"), trigger: "blur" },
        {
          pattern: /^(?:[0-9]{1,64}|[A-Za-z][A-Za-z0-9_.-]{2,63})$/,
          message: t("userManagement.accountFormat"),
          trigger: "blur",
        },
      ],
  name: [
    { required: true, message: t("module_system.user.usernamePlaceholder"), trigger: "blur" },
    { max: 32, message: t("module_system.user.ruleUsernameMax"), trigger: "blur" },
  ],
  password: [
    { required: true, message: t("module_system.user.passwordPlaceholder"), trigger: "blur" },
    { min: 6, message: t("module_system.user.rulePasswordMin"), trigger: "blur" },
  ],
  gender: [
    { required: false, message: t("module_system.user.genderPlaceholder"), trigger: "blur" },
  ],
  email: [
    {
      pattern: /\w[-\w.+]*@([A-Za-z0-9][-A-Za-z0-9]+\.)+[A-Za-z]{2,14}/,
      message: t("module_system.user.ruleEmailInvalid"),
      trigger: "blur",
    },
  ],
  mobile: [
    {
      pattern: /^1[3-9]\d{9}$/,
      message: t("module_system.user.ruleMobileInvalid"),
      trigger: "blur",
    },
  ],
  status: [{ required: true, message: t("module_system.user.statusPlaceholder"), trigger: "blur" }],
}));

const initialFormData: UserForm = {
  id: undefined,
  username: undefined,
  employee_no: undefined,
  name: undefined,
  dept_id: undefined,
  dept_name: undefined,
  role_ids: undefined,
  role_names: undefined,
  position_ids: undefined,
  position_names: undefined,
  password: undefined,
  gender: undefined,
  email: undefined,
  mobile: undefined,
  is_superuser: false,
  status: 0,
  description: undefined,
};

// ─── 业务身份（绩效角色 + 部门范围）───
type BusinessRoleRow = {
  code: string;
  name: string;
  checked: boolean;
  active: boolean;
  dept_ids: number[];
};

const formTab = ref<"basic" | "roles" | "business">("basic");
const businessRoleRows = ref<BusinessRoleRow[]>([]);
const periodResponsibilities = ref<PerfUserPeriodResponsibility[]>([]);
const businessGrantsSnapshot = ref("");
const businessLoading = ref(false);
const businessLoadFailed = ref(false);
const businessDeptLoadFailed = ref(false);
const deptLoadFailed = ref(false);
const positionsLoadFailed = ref(false);
const basicAccountSnapshot =
  ref<Pick<UserForm, "dept_id" | "employee_no" | "position_ids" | "status">>();
let drawerRequest = 0;

const canEditBusinessGrants = computed(
  () => canAssignBusinessIdentity.value && businessDeptOptions.value !== undefined
);
const canSaveTab = computed(() => {
  if (formTab.value === "roles") {
    return canUpdateUser.value && systemRolesReady.value;
  }
  if (formTab.value === "business") {
    return (
      canEditBusinessGrants.value &&
      !businessLoading.value &&
      !businessLoadFailed.value &&
      businessGrantsSnapshot.value !== JSON.stringify(buildBusinessGrantsPayload())
    );
  }
  return dialogVisible.type === "create"
    ? hasAuth("module_system:user:create")
    : canUpdateUser.value;
});
const saveTabLabel = computed(() => {
  if (dialogVisible.type === "create") return t("module_system.user.saveCreate");
  if (formTab.value === "roles") return t("module_system.user.saveRoles");
  if (formTab.value === "business") return t("module_system.user.saveBusiness");
  return t("module_system.user.saveBasic");
});

/** 业务身份接口只提交人工选择的业务角色与部门。 */
function buildBusinessGrantsPayload() {
  return businessRoleRows.value
    .filter((row) => row.checked)
    .map((row) => ({ role_code: row.code, dept_ids: row.dept_ids }));
}

async function loadBusinessContext(userId?: number) {
  if (!canViewBusinessIdentity.value || !userId) return;
  const request = drawerRequest;
  businessLoading.value = true;
  businessLoadFailed.value = false;
  try {
    const [rolesResponse, grantsResponse, detailResponse] = await Promise.all([
      PerfRoleAPI.listRole(),
      PerfUserAPI.getUserRoles(userId),
      PerfUserAPI.detailUser(userId),
    ]);
    if (request !== drawerRequest) return;
    const roles = rolesResponse.data.data ?? [];
    const grants = grantsResponse.data.data ?? [];
    periodResponsibilities.value = detailResponse.data.data?.period_responsibilities ?? [];
    const roleByCode = new Map(roles.map((role) => [role.code, role]));
    if (grants.some((grant) => !roleByCode.has(grant.role_code))) {
      businessLoadFailed.value = true;
      return;
    }
    businessRoleRows.value = roles
      .filter((role): role is PerfRoleItem & { code: string } => Boolean(role.code))
      .filter((role) => !role.period_managed)
      .map((role) => {
        const grant = grants.find((item) => item.role_code === role.code);
        return {
          code: role.code,
          name: role.name ?? role.code,
          checked: Boolean(grant),
          active: role.status !== 1,
          dept_ids: grant?.dept_ids ?? [],
        };
      });
    businessGrantsSnapshot.value = JSON.stringify(buildBusinessGrantsPayload());
  } catch {
    if (request === drawerRequest) businessLoadFailed.value = true;
  } finally {
    if (request === drawerRequest) businessLoading.value = false;
  }
}

async function loadBusinessDepartments() {
  if (!canAssignBusinessIdentity.value || !hasAuth("module_perf:dept:query")) return;
  const request = drawerRequest;
  businessDeptLoadFailed.value = false;
  try {
    const response = await PerfDeptAPI.treeDept();
    if (request === drawerRequest) businessDeptOptions.value = formatTree(response.data.data ?? []);
  } catch {
    if (request === drawerRequest) businessDeptLoadFailed.value = true;
  }
}

async function loadSystemRoles() {
  if (!canViewSystemRoles.value) return;
  const request = drawerRequest;
  rolesLoading.value = true;
  roleLoadFailed.value = false;
  try {
    const response = await RoleAPI.getRoleOptions();
    if (request === drawerRequest) roleOptions.value = response.data.data ?? [];
  } catch {
    if (request === drawerRequest) roleLoadFailed.value = true;
  } finally {
    if (request === drawerRequest) rolesLoading.value = false;
  }
}

/** 筛选选项：角色取启用的标准角色，责任部门取当前周期映射中的实际考核部门 */
async function loadSearchOptions() {
  const [roles, responsibleDepts] = await Promise.allSettled([
    UserAPI.listRoleOptions(),
    UserAPI.listResponsibleDeptOptions(),
  ]);
  if (roles.status === "fulfilled" && roles.value) {
    roleFilterOptions.value = roles.value.data.data ?? [];
  }
  if (responsibleDepts.status === "fulfilled" && responsibleDepts.value) {
    responsibleDeptOptions.value = responsibleDepts.value.data.data ?? [];
  }
}

onMounted(loadSearchOptions);

async function loadBasicOptions() {
  const request = drawerRequest;
  deptLoadFailed.value = false;
  positionsLoadFailed.value = false;
  const [depts, positions] = await Promise.allSettled([
    hasAuth("module_system:dept:query") ? DeptAPI.listDept({}) : undefined,
    hasAuth("module_system:position:query") ? PositionAPI.getPositionOptions() : undefined,
  ]);
  if (request !== drawerRequest) return;
  if (depts.status === "fulfilled" && depts.value) {
    deptOptions.value = formatTree(depts.value.data.data ?? []);
  }
  if (positions.status === "fulfilled" && positions.value) {
    positionOptions.value = positions.value.data.data ?? [];
  }
  deptLoadFailed.value = depts.status === "rejected";
  positionsLoadFailed.value = positions.status === "rejected";
}

async function handleSearchBarSearch(params: UserSearchForm) {
  await searchBarRef.value?.validate?.();
  replaceSearchParams(buildUserReplaceParams(params));
  await getData();
}

async function onResetSearch() {
  searchForm.value = {
    keyword: undefined,
    role_id: undefined,
    responsible_dept_id: undefined,
    status: undefined,
  };
  await resetSearchParams();
}

async function handleImportUpload(formDataUpload: FormData) {
  uploadLoading.value = true;
  try {
    await UserAPI.importUser(formDataUpload);
    importVisible.value = false;
    await refreshData();
    // 失败分支提示由 axios 拦截器统一处理
  } catch (error: unknown) {
    if (import.meta.env.DEV) console.error(error);
    // 接口错误已由拦截器提示
  } finally {
    uploadLoading.value = false;
  }
}

async function resetForm() {
  if (dataFormRef.value) {
    dataFormRef.value.resetFields();
    dataFormRef.value.clearValidate();
  }
  Object.assign(formData.value, initialFormData);
  businessRoleRows.value = [];
  periodResponsibilities.value = [];
  businessGrantsSnapshot.value = "";
  businessLoading.value = false;
  businessLoadFailed.value = false;
  businessDeptLoadFailed.value = false;
  originalSystemRoleIds.value = undefined;
  roleOptions.value = [];
  rolesLoading.value = false;
  roleLoadFailed.value = false;
  basicAccountSnapshot.value = undefined;
  deptOptions.value = undefined;
  positionOptions.value = undefined;
  formTab.value = "basic";
}

async function handleCloseDialog() {
  drawerRequest++;
  dialogVisible.visible = false;
  await resetForm();
}

async function handleAdd() {
  createLoading.value = true;
  try {
    await handleOpenDialog("create");
  } finally {
    createLoading.value = false;
  }
}

async function handleOpenDialog(type: "create" | "update" | "detail", id?: number) {
  const request = ++drawerRequest;
  await resetForm();
  dialogVisible.type = type;
  if (id) {
    const response = await UserAPI.detailUser(id).catch(() => undefined);
    if (!response || request !== drawerRequest) return;
    const user = response.data.data;
    originalSystemRoleIds.value = user.system_role_ids;

    if (type === "detail") {
      dialogVisible.title = t("module_system.user.titleDetail");
      detailFormData.value = user;
    } else {
      dialogVisible.title = t("module_system.user.titleUpdate");
      Object.assign(formData.value, user);
      formData.value.role_ids = user.system_role_ids ? [...user.system_role_ids] : undefined;
      formData.value.position_ids =
        user.position_ids?.filter((item): item is number => item != null) ?? [];
      captureBasicAccountSnapshot();
    }
  } else {
    dialogVisible.title = t("module_system.user.titleCreate");
  }
  userFormRenderKey.value += 1;
  dialogVisible.visible = true;

  await Promise.all([
    loadBasicOptions(),
    loadSystemRoles(),
    loadBusinessContext(id),
    type === "update" ? loadBusinessDepartments() : undefined,
  ]);
}

function captureBasicAccountSnapshot() {
  const { dept_id, employee_no, position_ids, status } = formData.value;
  basicAccountSnapshot.value = {
    dept_id,
    employee_no,
    position_ids: [...(position_ids ?? [])],
    status,
  };
}

function buildBasicUserPayload(creating: boolean): UserForm {
  const {
    username,
    password,
    employee_no,
    name,
    gender,
    mobile,
    email,
    dept_id,
    position_ids,
    status,
    description,
  } = formData.value;
  const previous = basicAccountSnapshot.value;
  const positionsChanged =
    JSON.stringify(position_ids ?? []) !== JSON.stringify(previous?.position_ids ?? []);
  return {
    ...(creating ? { username, password } : {}),
    ...(userStore.basicInfo.is_admin && (creating || employee_no !== previous?.employee_no)
      ? { employee_no: employee_no || null }
      : {}),
    name,
    gender,
    mobile,
    email,
    ...(deptOptions.value && (creating || dept_id !== previous?.dept_id) ? { dept_id } : {}),
    ...(positionOptions.value && (creating || positionsChanged) ? { position_ids } : {}),
    ...(creating || status !== previous?.status ? { status } : {}),
    description,
  };
}

async function handleSubmit() {
  if (dialogVisible.type === "detail") {
    await handleCloseDialog();
    return;
  }
  if (!canSaveTab.value || submitLoading.value) return;
  const tab = formTab.value;
  const id = formData.value.id;
  const creating = dialogVisible.type === "create";
  const label = saveTabLabel.value;
  submitLoading.value = true;
  try {
    if (tab === "basic") {
      const valid = await dataFormRef.value?.validate()?.catch(() => false);
      if (!valid) return;
      if (creating) {
        await UserAPI.createUser(buildBasicUserPayload(true));
        await handleCloseDialog();
        // 新账号不在当前周期名册内，切到全部账号，避免创建后列表看不到该账号
        if (rosterScope.value === "current") rosterScope.value = "all";
        await refreshCreate();
        return;
      }
      if (!id) return;
      await UserAPI.updateUser(id, buildBasicUserPayload(false));
      captureBasicAccountSnapshot();
      if (id === userStore.basicInfo.id) await userStore.getUserInfo();
    } else if (tab === "roles" && id) {
      const roleIds = formData.value.role_ids ?? [];
      await UserAPI.updateUser(id, { role_ids: roleIds });
      originalSystemRoleIds.value = [...roleIds];
    } else if (tab === "business" && id) {
      const grants = buildBusinessGrantsPayload();
      await PerfUserAPI.updateUserRoles(id, grants);
      businessGrantsSnapshot.value = JSON.stringify(grants);
    }
    ElMessage.success(t("module_system.user.msgSaveSuccess", { label }));
    await refreshUpdate();
  } catch (error: unknown) {
    if (import.meta.env.DEV) console.error(error);
  } finally {
    submitLoading.value = false;
  }
}

async function handleBatchDelete() {
  const ids = selectedIds.value;
  if (ids.length === 0) return;
  try {
    await confirmBatchDelete(
      ids.length,
      selectedRows.value.map((r) => String(r.name ?? r.username ?? r.id))
    );
    batchDeleting.value = true;
    await UserAPI.deleteUser(ids);
    if (userStore.basicInfo.id && ids.includes(userStore.basicInfo.id)) {
      userStore.clearUserInfo();
    } else {
      console.info(`删除 ${ids.length} 条数据`);
    }
    selectedRows.value = [];
    await refreshRemove();
  } catch {
    // 用户取消
  } finally {
    batchDeleting.value = false;
  }
}

async function handleMoreClick(value: "enable" | "disable") {
  const ids = selectedIds.value;
  if (!ids.length) {
    ElMessage.warning(t("module_system.user.msgSelectData"));
    return;
  }
  try {
    await confirmToggleStatus(value);
    moreLoading.value = true;
    const status = value === "enable" ? 0 : 1;
    await UserAPI.batchUser({ ids, status });
    await refreshData();
  } catch {
    // 用户取消
  } finally {
    moreLoading.value = false;
  }
}
</script>

<style lang="scss" scoped>
.user-grant-panel {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.user-grant-row {
  display: flex;
  gap: 12px;
  align-items: center;
}

.user-grant-hint {
  margin: 0;
  font-size: var(--font-size-caption);
  line-height: var(--line-height-caption);
  color: var(--el-text-color-secondary);
}
</style>
