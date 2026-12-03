<!-- 用户管理：左部门树 + 右 Art 表格 -->
<template>
  <div class="fa-full-height user-manage-page">
    <ElSplitter :style="'height: 100%'">
      <ElSplitterPanel size="260px" :min="200" :max="400">
        <div class="user-dept-panel h-full pr-2">
          <ElCard class="tree-card fa-card-xs flex flex-col h-full mt-0" shadow="hover">
            <template #header>
              <h3>部门</h3>
            </template>
            <ElScrollbar class="dept-tree-scroll min-h-0 flex-1">
              <FaDeptTree
                v-model="deptFilterId"
                class="dept-tree-inner"
                @node-click="handleDeptNodeClick"
              />
            </ElScrollbar>
          </ElCard>
        </div>
      </ElSplitterPanel>

      <ElSplitterPanel :min="400">
        <div class="user-main-panel flex flex-col h-full min-w-0 min-h-0 pl-2">
          <FaSearchBar
            v-show="showSearchBar"
            ref="searchBarRef"
            v-model="searchForm"
            :items="userSearchItems"
            :rules="searchBarRules"
            :is-expand="false"
            :show-expand="true"
            :show-reset="true"
            :show-search="true"
            :disabled-search="false"
            :default-expanded="false"
            include-audit
            @search="handleSearchBarSearch"
            @reset="onResetSearch"
          />

          <ElCard class="fa-table-card" :style="{ 'margin-top': showSearchBar ? '12px' : '0' }">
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
                      {{ rosterScope === "current" ? "仅当前周期名册" : "全部账号" }}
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
          </ElCard>
        </div>
      </ElSplitterPanel>
    </ElSplitter>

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
            <FaStatusTag v-if="row?.gender === '0'" type="success" label="男" />
            <FaStatusTag v-else-if="row?.gender === '1'" type="warning" label="女" />
            <FaStatusTag v-else type="info" label="未知" />
          </template>
          <!-- 角色 → 仅系统角色，绩效业务身份单独展示 -->
          <template #roles="{ row }">
            {{ resolveLabels((row as UserInfo).system_role_ids, systemRoleOptions) }}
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
                {{ dept.name }}（{{ dept.roles.join("、") }}）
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
            title="部门或岗位选项加载失败"
            type="warning"
            :closable="false"
          >
            <ElButton link type="primary" @click="loadBasicOptions">重试</ElButton>
          </ElAlert>
          <ElTabPane label="基本信息" name="basic">
            <p v-if="dialogVisible.type === 'create'" class="user-grant-hint">
              创建账号后可配置角色及其部门授权。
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
                  placeholder="请选择上级部门"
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
                  placeholder="请选择岗位"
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
            <ElAlert v-if="roleLoadFailed" title="角色加载失败" type="error" :closable="false">
              <ElButton link type="primary" @click="loadSystemRoles">重试</ElButton>
            </ElAlert>
            <div v-else class="user-grant-panel">
              <ElSelect
                v-model="formData.role_ids"
                class="w-full"
                multiple
                placeholder="请选择角色"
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
              title="职责授权加载失败"
              type="error"
              :closable="false"
            >
              <ElButton link type="primary" @click="loadBusinessContext(formData.id)"
                >重试</ElButton
              >
            </ElAlert>
            <div v-else class="user-grant-panel">
              <ElAlert
                v-if="periodResponsibilities.length"
                title="周期责任授权由组织架构人员映射维护，此处只读"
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
                title="授权部门选项加载失败，当前仅可查看"
                type="warning"
                :closable="false"
              >
                <ElButton link type="primary" @click="loadBusinessDepartments">重试</ElButton>
              </ElAlert>
              <div v-for="role in businessRoleRows" :key="role.code" class="user-grant-row">
                <ElCheckbox
                  v-model="role.checked"
                  :disabled="!canEditBusinessGrants || (!role.active && !role.checked)"
                >
                  {{ role.name }}{{ role.active ? "" : "（已停用）" }}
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
                  placeholder="部门范围（留空表示全局）"
                />
              </div>
            </div>
          </ElTabPane>
        </ElTabs>
      </template>
      <template #footer>
        <ElButton @click="handleCloseDialog">{{
          dialogVisible.type === "detail" ? "关闭" : "取消"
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
      :title="`责任部门 · ${responsibilityUser.name ?? responsibilityUser.username ?? ''}`"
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
import FaDeptTree from "./components/FaDeptTree.vue";
import { ElButton, ElMessage, ElMessageBox, ElTag } from "element-plus";

const userStore = useUserStore();

type UserSearchForm = {
  username?: string;
  name?: string;
  status?: number;
  created_id?: number;
  updated_id?: number;
  created_time?: string[];
  updated_time?: string[];
};

function buildUserReplaceParams(u: UserSearchForm): Record<string, unknown> {
  return {
    username: u.username,
    name: u.name,
    status: u.status,
    created_id: u.created_id,
    updated_id: u.updated_id,
    created_time:
      Array.isArray(u.created_time) && u.created_time.length === 2 ? u.created_time : undefined,
    updated_time:
      Array.isArray(u.updated_time) && u.updated_time.length === 2 ? u.updated_time : undefined,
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
    dept_id:
      deptFilterId.value !== undefined && deptFilterId.value !== null && deptFilterId.value !== ""
        ? Number(deptFilterId.value)
        : undefined,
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
      label: "重置密码",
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
      label: "详情",
      artType: "view",
      perm: "module_system:user:detail",
      run: () => ctx.onDetail(row.id!),
    },
    {
      key: "edit",
      label: "编辑",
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
      label: "删除",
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

function businessRoleTags(row: UserInfo) {
  const roles = row.business_roles ?? [];
  if (!roles.length) return "—";
  return h(
    "div",
    { class: "inline-flex flex-wrap justify-center gap-1" },
    roles.map((role) => h(ElTag, { key: role.code, size: "small", type: "info" }, () => role.name))
  );
}

const responsibilityDialogVisible = ref(false);
const responsibilityUser = ref<UserInfo>({});

const responsibilityColumns = [
  { prop: "name", label: "部门", minWidth: 160, showOverflowTooltip: true },
  {
    prop: "roles",
    label: "责任角色",
    minWidth: 200,
    formatter: (row: NonNullable<UserInfo["responsible_depts"]>[number]) => row.roles.join("、"),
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
    () => `${count} 个`
  );
}

const dataFormRef = ref<InstanceType<typeof FaForm> | null>(null);
const userFormRenderKey = ref(0);
const submitLoading = ref(false);
const uploadLoading = ref(false);
const createLoading = ref(false);
const moreLoading = ref(false);
const deptFilterId = ref<string | number | undefined>(undefined);

const appStore = useAppStore();
const drawerSize = computed(() => (appStore.device === DeviceEnum.DESKTOP ? "580px" : "90%"));
const deptOptions = ref<OptionType[]>();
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
    if (!activeIds.has(id)) options.push({ value: id, label: `角色 #${id}（不可选）` });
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
    .join("、");
}

// 用户详情描述项配置 —— 数据驱动 + 关键字段用具名插槽覆盖
const userDetailItems: DescriptionsItem[] = [
  { label: "编号", prop: "id" },
  { label: "头像", prop: "avatar", slot: "avatar" }, // 自定义插槽渲染
  { label: "账号", prop: "username" },
  { label: "工号", prop: "employee_no" },
  { label: "用户名", prop: "name" },
  { label: "性别", prop: "gender", slot: "gender" }, // 三种状态 Tag
  { label: "部门", prop: "dept_name" },
  { label: "系统角色", prop: "roles", slot: "roles" }, // 数组 join 渲染
  { label: "业务角色", prop: "business", slot: "business" }, // 有效业务角色（含周期责任角色）
  { label: "责任部门", prop: "responsible_depts", slot: "responsible" }, // 当前周期映射授权（只读）
  { label: "岗位", prop: "positions", slot: "positions" }, // 数组 join 渲染
  { label: "邮箱", prop: "email" },
  { label: "手机号", prop: "mobile" },
  {
    label: "是否超管",
    prop: "is_superuser",
    tag: {
      map: { true: { type: "success", text: "是" }, false: { type: "info", text: "否" } },
    },
  },
  {
    label: "状态",
    prop: "status",
    tag: {
      map: { 0: { type: "success", text: "启用" }, 1: { type: "danger", text: "停用" } },
    },
  },
  { label: "上次登录时间", prop: "last_login" },
  { label: "创建人", prop: "created_by.name" },
  { label: "更新人", prop: "updated_by.name" },
  { label: "创建时间", prop: "created_time" },
  { label: "更新时间", prop: "updated_time" },
  { label: "描述", prop: "description", span: 4 },
];

// 基本信息页签表单配置 —— 部门树、岗位多选用插槽渲染；系统角色与业务身份各自独立页签
const userBasicFormItems = computed<FormItem[]>(() => [
  {
    key: "username",
    label: "账号",
    type: "input",
    props: { placeholder: "请输入账号", disabled: !!formData.value.id },
  },
  {
    key: "employee_no",
    label: "工号",
    type: "input",
    hidden: !userStore.basicInfo.is_superuser && !formData.value.employee_no,
    props: { maxlength: 64, disabled: !userStore.basicInfo.is_superuser, clearable: true },
  },
  { key: "name", label: "用户名", type: "input", props: { placeholder: "请输入用户名" } },
  {
    key: "gender",
    label: "性别",
    type: "select",
    props: {
      placeholder: "请选择性别",
      options: [
        { label: "男", value: "0" },
        { label: "女", value: "1" },
        { label: "未知", value: "2" },
      ],
    },
  },
  {
    key: "mobile",
    label: "手机号",
    type: "input",
    props: { placeholder: "请输入手机号码", maxlength: 11 },
  },
  {
    key: "email",
    label: "邮箱",
    type: "input",
    props: { placeholder: "请输入邮箱", maxlength: 50 },
  },
  { key: "dept_id", label: "部门", type: "input" /* 实际渲染由 #dept_id 插槽接管 */ },
  { key: "position_ids", label: "岗位", type: "input" /* 实际渲染由 #position_ids 插槽接管 */ },
  {
    key: "password",
    label: "密码",
    type: "input",
    hidden: !!formData.value.id,
    props: { placeholder: "请输入密码", type: "password", showPassword: true, clearable: true },
  },
  {
    key: "status",
    label: "状态",
    type: "radiogroup",
    props: {
      options: [
        { label: "启用", value: 0 },
        { label: "停用", value: 1 },
      ],
    },
  },
  {
    key: "description",
    label: "描述",
    type: "input",
    props: {
      type: "textarea",
      rows: 4,
      maxlength: 100,
      showWordLimit: true,
      placeholder: "请输入描述",
    },
  },
]);

const searchForm = ref<UserSearchForm>({
  username: undefined,
  name: undefined,
  status: undefined,
  created_id: undefined,
  updated_id: undefined,
  created_time: undefined,
  updated_time: undefined,
});

const showSearchBar = ref(true);
const searchBarRef = ref<InstanceType<typeof FaSearchBar> | null>(null);
const searchBarRules: Record<string, unknown> = {};

const STATUS_OPTIONS = [
  { label: "启用", value: 0 },
  { label: "停用", value: 1 },
] as const;

const userSearchItems = computed<SearchFormItem[]>(() => [
  {
    label: "账号",
    key: "username",
    type: "input",
    placeholder: "请输入账号",
    clearable: true,
    span: 6,
  },
  {
    label: "用户名",
    key: "name",
    type: "input",
    placeholder: "请输入用户名",
    clearable: true,
    span: 6,
  },
  {
    label: "状态",
    key: "status",
    type: "select",
    props: {
      placeholder: "请选择状态",
      options: STATUS_OPTIONS,
      clearable: true,
    },
    span: 6,
  },
]);

const faTableRef = ref<{ elTableRef?: { clearSelection: () => void } } | null>(null);
const { selectedRows, selectedIds, batchDeleting, onTableSelectionChange } =
  useTableSelection<UserInfo>();

async function handleResetPassword(row: UserInfo) {
  try {
    const { value } = await ElMessageBox.prompt(
      `请输入用户【${row.username ?? ""}】的新密码`,
      "重置密码",
      {
        confirmButtonText: "确定",
        cancelButtonText: "取消",
        inputType: "password",
        inputErrorMessage: "请输入密码",
        draggable: true,
      }
    );
    if (!value || value.length < 6) {
      ElMessage.warning("密码至少需要6位字符，请重新输入");
      return;
    }
    await UserAPI.resetUserPassword(row.id!, { password: value });
  } catch {
    // 用户取消
  }
}

async function deleteUserRow(id: number, name: string) {
  try {
    await confirmDelete(`确定删除「${name}」吗？`);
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
      { type: "globalIndex", width: 56, label: "序号", align: "right" },
      {
        prop: "avatar",
        label: "头像",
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
      { prop: "username", label: "账号", minWidth: 100, showOverflowTooltip: true },
      { prop: "name", label: "用户名", minWidth: 100, showOverflowTooltip: true },
      {
        prop: "status",
        label: "状态",
        width: 88,
        status: {
          0: { type: "success", text: "启用" },
          1: { type: "danger", text: "停用" },
        },
      },
      {
        prop: "dept_name",
        label: "所属部门",
        minWidth: 120,
        showOverflowTooltip: true,
        formatter: (row: UserInfo) => row.dept_name || "未设置",
      },
      {
        prop: "business_roles",
        label: "业务角色",
        minWidth: 180,
        formatter: (row: UserInfo) => businessRoleTags(row),
      },
      {
        prop: "responsible_depts",
        label: "责任部门",
        minWidth: 110,
        align: "center",
        formatter: (row: UserInfo) => responsibleDeptCell(row),
      },
      {
        prop: "gender",
        label: "性别",
        width: 88,
        status: {
          "0": { type: "success", text: "男" },
          "1": { type: "warning", text: "女" },
        },
      },
      {
        prop: "created_time",
        label: "创建时间",
        width: 168,
        sortable: true,
        showOverflowTooltip: true,
      },
      {
        prop: "updated_time",
        label: "更新时间",
        width: 168,
        sortable: true,
        showOverflowTooltip: true,
      },
      {
        prop: "operation",
        label: "操作",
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
  if (
    deptFilterId.value !== undefined &&
    deptFilterId.value !== null &&
    deptFilterId.value !== ""
  ) {
    (sp as Record<string, unknown>).dept_id = Number(deptFilterId.value);
  }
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

const rules = reactive({
  username: [
    { required: true, message: "请输入账号", trigger: "blur" },
    {
      pattern: /^[a-zA-Z][a-zA-Z0-9_.-]{1,31}$/,
      message: "账号需以字母开头，2-32位字母/数字/_.-",
      trigger: "blur",
    },
  ],
  name: [
    { required: true, message: "请输入用户名", trigger: "blur" },
    { max: 32, message: "用户名不能超过32位", trigger: "blur" },
  ],
  password: [
    { required: true, message: "请输入密码", trigger: "blur" },
    { min: 6, message: "密码不能少于6位", trigger: "blur" },
  ],
  gender: [{ required: false, message: "请选择性别", trigger: "blur" }],
  email: [
    {
      pattern: /\w[-\w.+]*@([A-Za-z0-9][-A-Za-z0-9]+\.)+[A-Za-z]{2,14}/,
      message: "请输入正确的邮箱地址",
      trigger: "blur",
    },
  ],
  mobile: [
    {
      pattern: /^1[3-9]\d{9}$/,
      message: "请输入正确的手机号码",
      trigger: "blur",
    },
  ],
  status: [{ required: true, message: "请选择状态", trigger: "blur" }],
});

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
const businessDeptOptions = ref<OptionType[]>();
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
  if (dialogVisible.type === "create") return "创建用户";
  if (formTab.value === "roles") return "保存角色";
  if (formTab.value === "business") return "保存职责授权";
  return "保存基本信息";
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
    username: undefined,
    name: undefined,
    status: undefined,
    created_id: undefined,
    updated_id: undefined,
    created_time: undefined,
    updated_time: undefined,
  };
  deptFilterId.value = undefined;
  await resetSearchParams();
}

async function handleDeptNodeClick() {
  await getData();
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
  businessDeptOptions.value = undefined;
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
      dialogVisible.title = "用户详情";
      detailFormData.value = user;
    } else {
      dialogVisible.title = "修改用户";
      Object.assign(formData.value, user);
      formData.value.role_ids = user.system_role_ids ? [...user.system_role_ids] : undefined;
      formData.value.position_ids =
        user.position_ids?.filter((item): item is number => item != null) ?? [];
      captureBasicAccountSnapshot();
    }
  } else {
    dialogVisible.title = "新增用户";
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
    ...(userStore.basicInfo.is_superuser && (creating || employee_no !== previous?.employee_no)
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
    ElMessage.success(label + "成功");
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
    ElMessage.warning("请先选择要操作的数据");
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

/* 左侧部门树内容区：card body 纵向 flex + 滚动条占满剩余高度（布局在 index，内边距在 DeptTree） */
.tree-card :deep(.el-card__body) {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-height: 0;
  padding: 0;
}
</style>
