<!-- 角色授权 -->
<template>
  <FaDrawer
    v-model="drawerVisible"
    :title="t('module_system.role.permDialog.title', { name: props.roleName })"
    :size="drawerSize"
    destroy-on-close
    @close="handleCancel"
  >
    <ElAlert
      v-if="loadFailed"
      :title="t('module_system.role.permDialog.loadFailed')"
      type="error"
      :closable="false"
    >
      <ElButton link type="primary" :disabled="loading" @click="init">{{
        t("common.retry")
      }}</ElButton>
    </ElAlert>
    <div v-else class="drawer-perm-content flex flex-col flex-1 overflow-hidden">
      <ElContainer class="h-full min-h-0 flex-1">
        <!-- 菜单权限 -->
        <ElMain>
          <div class="flex gap-2.5">
            <div class="w-2.5 bg-(--el-color-primary)"></div>
            <div>
              <span class="text-lg font-semibold">{{
                t("module_system.role.permDialog.menuAuth")
              }}</span>
              <FaInfoTip
                placement="right"
                :content="t('module_system.role.permDialog.menuAuthTip')"
              />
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
        <ElButton @click="handleCancel">{{ t("module_system.role.permDialog.cancel") }}</ElButton>
        <ElButton
          type="primary"
          :loading="loading"
          :disabled="!ready"
          @click.stop="handleDrawerSave"
        >
          {{ t("common.confirm") }}
        </ElButton>
      </div>
    </template>
  </FaDrawer>
</template>

<script setup lang="ts">
import RoleAPI, { type permissionDataType } from "@/api/module_system/role";
import MenuAPI, { type MenuTable } from "@/api/module_system/menu";
import { DeviceEnum } from "@/enums/settings/device.enum";
import { useUserStore, useAppStore } from "@stores";
import type FaMenuTreeTable from "@/components/navigation/fa-menu-tree-table/index.vue";
import FaDrawer from "@/components/modal/fa-drawer/index.vue";

const { t } = useI18n();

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
