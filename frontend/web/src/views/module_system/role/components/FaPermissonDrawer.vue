<!-- 角色授权 -->
<template>
  <FaDrawer
    v-model="drawerVisible"
    :title="'【' + props.roleName + '】权限分配'"
    :size="drawerSize"
    destroy-on-close
    @close="handleCancel"
  >
    <ElAlert v-if="loadFailed" title="角色权限加载失败" type="error" :closable="false">
      <ElButton link type="primary" :disabled="loading" @click="init">重试</ElButton>
    </ElAlert>
    <div v-else class="drawer-perm-content flex flex-col flex-1 overflow-hidden">
      <ElContainer class="h-full min-h-0 flex-1">
        <!-- 数据权限 -->
        <ElAside>
          <div
            class="border-r border-r-(--el-border-color-lighter) b-r-solid h-full p-5 box-border"
          >
            <div class="flex items-center">
              <div class="flex gap-2.5">
                <div class="w-2.5 bg-(--el-color-primary)"></div>
                <div>
                  <span class="text-lg font-semibold">{{ t("roleManagement.genericScope") }}</span>
                  <ElTooltip placement="right">
                    <template #content>
                      <span>授权用户可操作的数据范围</span>
                    </template>
                    <ElIcon class="ml-1 inline-block cursor-pointer">
                      <QuestionFilled />
                    </ElIcon>
                  </ElTooltip>
                </div>
              </div>
            </div>
            <div class="mt-3">
              <ElForm v-if="systemScopeEnabled" :model="permissionState">
                <ElFormItem prop="data_scope">
                  <ElSelect v-model="permissionState.data_scope" :disabled="!ready || loading">
                    <ElOption :key="1" :label="t('roleManagement.me')" :value="1" />
                    <ElOption :key="2" :label="t('roleManagement.department')" :value="2" />
                    <ElOption :key="3" :label="t('roleManagement.all')" :value="3" />
                  </ElSelect>
                </ElFormItem>
              </ElForm>
              <p v-else-if="ready" class="text-sm text-(--el-text-color-secondary)">
                {{ t("roleManagement.genericScopeHint") }}
              </p>
              <p v-if="hasDuty" class="mt-2 text-sm text-(--el-text-color-secondary)">
                {{ t("roleManagement.dutyScopeHint") }}
              </p>
            </div>
          </div>
        </ElAside>

        <!-- 菜单权限 -->
        <ElMain>
          <div class="flex gap-2.5">
            <div class="w-2.5 bg-(--el-color-primary)"></div>
            <div>
              <span class="text-lg font-semibold">菜单授权</span>
              <ElTooltip placement="right">
                <template #content>
                  <span>勾选菜单和对应的功能按钮权限</span>
                </template>
                <ElIcon class="ml-1 inline-block cursor-pointer">
                  <QuestionFilled />
                </ElIcon>
              </ElTooltip>
            </div>
          </div>
          <div class="mt-3 flex-1 min-h-0">
            <FaMenuTreeTable
              ref="menuTreeTableRef"
              :menu-tree="rawMenuTree"
              :checked-ids="menuCheckedIds"
              :loading="loading"
            />
          </div>
        </ElMain>
      </ElContainer>
    </div>

    <template #footer>
      <div class="dialog-footer">
        <ElButton @click="handleCancel">取 消</ElButton>
        <ElButton
          type="primary"
          :loading="loading"
          :disabled="!ready"
          @click.stop="handleDrawerSave"
        >
          确定
        </ElButton>
      </div>
    </template>
  </FaDrawer>
</template>

<script setup lang="ts">
import { QuestionFilled } from "@element-plus/icons-vue";
import { useI18n } from "vue-i18n";
import RoleAPI, { type permissionDataType } from "@/api/module_system/role";
import MenuAPI, { type MenuTable } from "@/api/module_system/menu";
import { DeviceEnum } from "@/enums/settings/device.enum";
import { useUserStore, useAppStore } from "@stores";
import type FaMenuTreeTable from "@/components/navigation/fa-menu-tree-table/index.vue";
import FaDrawer from "@/components/modal/fa-drawer/index.vue";

const props = defineProps<{
  roleName: string;
  roleId: number;
  modelValue: boolean;
}>();

interface Emits {
  "update:modelValue": [v: boolean];
  saved: [];
}

const emit = defineEmits<Emits>();

const { t } = useI18n();
const appStore = useAppStore();
const drawerSize = computed(() => (appStore.device === DeviceEnum.DESKTOP ? "740px" : "90%"));

const drawerVisible = computed({
  get: () => props.modelValue,
  set(v) {
    emit("update:modelValue", v);
  },
});

const loading = ref(false);
const loadFailed = ref(false);
const ready = ref(false);
const systemScopeEnabled = ref(false);
const hasDuty = ref(false);
const rawMenuTree = ref<MenuTable[]>([]);
const menuCheckedIds = ref<number[]>([]);
const menuTreeTableRef = ref<InstanceType<typeof FaMenuTreeTable>>();

const permissionState = ref<permissionDataType>({
  role_ids: [],
  menu_ids: [],
  data_scope: 1,
  dept_ids: [],
});

const init = async () => {
  loading.value = true;
  loadFailed.value = false;
  ready.value = false;
  try {
    const [menuResponse, roleResponse] = await Promise.all([
      MenuAPI.listMenu(),
      RoleAPI.detailRole(props.roleId),
    ]);
    const role = roleResponse.data.data;
    const savedMenuIds = role.menus?.map((menu) => menu.id) ?? [];
    rawMenuTree.value = menuResponse.data.data ?? [];
    systemScopeEnabled.value = role.system_scope_enabled ?? role.category !== "business";
    hasDuty.value =
      role.duty_code === undefined ? role.category === "business" : Boolean(role.duty_code);
    permissionState.value = {
      role_ids: [props.roleId],
      menu_ids: savedMenuIds,
      data_scope: role.data_scope ?? 1,
      dept_ids: [],
    };
    menuCheckedIds.value = savedMenuIds;
    ready.value = true;
  } catch {
    loadFailed.value = true;
  } finally {
    loading.value = false;
  }
};

function handleCancel() {
  drawerVisible.value = false;
}

async function handleDrawerSave() {
  const tree = menuTreeTableRef.value;
  if (!ready.value || loading.value || !tree) return;
  try {
    loading.value = true;

    const checkedIds = tree.getCheckedIds();
    const menu_ids = expandMenuIdsWithAncestors(checkedIds, rawMenuTree.value);

    const submitData: permissionDataType = {
      role_ids: [props.roleId],
      menu_ids,
      data_scope: permissionState.value.data_scope,
      dept_ids: [],
    };

    await RoleAPI.setPermission(submitData);

    const userStore = useUserStore();
    await userStore.refreshPermissions();

    drawerVisible.value = false;
    emit("saved");
  } catch (error: unknown) {
    console.error(error);
  } finally {
    loading.value = false;
  }
}

/** 将选中的菜单/按钮 ID 展开为包含所有祖先菜单的完整集合 */
function expandMenuIdsWithAncestors(checkedIds: number[], roots: MenuTable[]): number[] {
  const parentById = new Map<number, number | undefined>();
  const walk = (nodes: MenuTable[], parent: number | undefined) => {
    for (const n of nodes) {
      const id = n.id!;
      parentById.set(id, parent);
      if (n.children?.length) walk(n.children as MenuTable[], id);
    }
  };
  walk(roots, undefined);
  const out = new Set<number>();
  for (const id of checkedIds) {
    let cur: number | undefined = id;
    while (cur !== undefined) {
      out.add(cur);
      cur = parentById.get(cur);
    }
  }
  return [...out];
}

onMounted(async () => {
  await init();
});
</script>
