<!-- 用户菜单：合并旧版顶栏（配置中心、Gitee、引导）+ 新版 Popover 与链接结构 -->
<template>
  <!-- inline-flex + items-center：与顶栏 FaIconButton 同一中线对齐，避免 Popover 触发层基线偏移 -->
  <div class="fa-user-menu inline-flex shrink-0 items-center leading-none">
    <ElPopover
      ref="userMenuPopover"
      placement="bottom-end"
      :width="240"
      :hide-after="0"
      :offset="10"
      trigger="hover"
      :show-arrow="false"
      popper-class="user-menu-popover"
      popper-style="padding: 5px 16px;"
    >
      <template #reference>
        <div
          class="fa-user-menu__avatar-ref mr-5 max-sm:mr-4 cursor-pointer flex size-11 shrink-0 items-center justify-center"
        >
          <img
            v-if="userAvatar"
            class="size-full rounded-full object-cover block"
            :src="userAvatar"
            alt="avatar"
          />
          <img
            v-else
            class="size-full rounded-full block"
            src="@imgs/user/avatar.png"
            alt="avatar"
          />
          <!-- 与旧版 NavbarActions.user-profile__online-indicator 一致 -->
          <span class="fa-user-menu__online-dot" aria-hidden="true" />
        </div>
      </template>
      <template #default>
        <div class="pt-3">
          <div class="flex items-center pb-1 px-0">
            <img
              v-if="userAvatar"
              class="w-10 h-10 mr-3 ml-0 overflow-hidden rounded-full float-left object-cover"
              :src="userAvatar"
              alt=""
            />
            <img
              v-else
              class="w-10 h-10 mr-3 ml-0 overflow-hidden rounded-full float-left"
              src="@imgs/user/avatar.png"
              alt=""
            />
            <div class="w-[calc(100%-60px)] h-full">
              <span class="block text-sm font-medium text-g-800 truncate">
                {{ displayName }}
              </span>
              <span class="block mt-0.5 text-xs text-g-500 truncate">{{ displayEmail }}</span>
            </div>
          </div>
          <div v-if="identities.length" class="identity-panel">
            <div class="identity-panel__head">
              <span>当前身份</span>
              <span
                v-if="activeIdentityLabel"
                class="identity-panel__current"
                :title="activeIdentityLabel"
              >
                {{ activeIdentityLabel }}
              </span>
            </div>
            <ElSelect
              v-if="!singleAdminIdentity"
              v-model="identityKey"
              size="small"
              class="identity-panel__select"
              :loading="identityLoading"
              :disabled="identityLoading"
              placeholder="按角色聚合（未切换）"
              @change="handleIdentityChange"
            >
              <ElOption
                v-for="item in identities"
                :key="item.key"
                :label="item.label"
                :value="item.key"
              />
            </ElSelect>
            <p v-if="!singleAdminIdentity && identityHint" class="identity-panel__hint">
              {{ identityHint }}
            </p>
          </div>
          <ul class="py-4 mt-3 border-t border-g-300/80">
            <li
              class="flex items-center p-2 mb-3 select-none rounded-md cursor-pointer last:mb-0 hover:bg-(--el-color-primary)/10"
              @click="goPage('/fastlink/profile')"
            >
              <FaSvgIcon icon="ri:user-3-line" class="mr-2 text-base" />
              <span class="text-sm">{{ $t("topBar.user.userCenter") }}</span>
            </li>
            <li
              class="flex items-center p-2 mb-3 select-none rounded-md cursor-pointer last:mb-0 hover:bg-(--el-color-primary)/10"
              @click="lockScreen()"
            >
              <FaSvgIcon icon="ri:lock-line" class="mr-2 text-base" />
              <span class="text-sm">{{ $t("topBar.user.lockScreen") }}</span>
            </li>
            <div class="w-full h-px my-2 bg-g-300/80"></div>
            <li
              class="flex p-2 select-none rounded-md cursor-pointer last:mb-0 hover:bg-(--fa-gray-200) justify-center mt-5 mb-0 py-1.5 text-xs border border-g-400 hover:text-(--el-color-danger) hover:border-(--el-color-danger-light-3)"
              @click="handleLogout"
            >
              {{ $t("topBar.user.logout") }}
            </li>
          </ul>
        </div>
      </template>
    </ElPopover>
  </div>
</template>

<script setup lang="ts">
import { useI18n } from "vue-i18n";
import { useRouter } from "vue-router";
import { ElMessage, ElMessageBox } from "element-plus";
import { useUserStore } from "@stores";
import { mittBus } from "@utils";
import PerfIdentityAPI, { type PerfIdentityItem } from "@/api/module_perf/identity";

defineOptions({ name: "FaUserMenu" });

const router = useRouter();
const { t } = useI18n();
const userStore = useUserStore();

const { info: userInfo } = storeToRefs(userStore);
const userMenuPopover = ref();
/** 后端默认头像地址固定，加时间戳避免浏览器命中旧品牌缓存 */
const defaultAvatarUrl = "/api/v1/static/image/avatar.png";
const refreshedDefaultAvatarUrl = `${defaultAvatarUrl}?v=${Date.now()}`;

const userAvatar = computed(() => {
  const a = (userInfo.value as { avatar?: string })?.avatar?.trim();
  return a === defaultAvatarUrl ? refreshedDefaultAvatarUrl : a || "";
});

const displayName = computed(
  () =>
    (userInfo.value as { name?: string; username?: string })?.name ||
    (userInfo.value as { username?: string })?.username ||
    "—"
);

const displayEmail = computed(() => (userInfo.value as { email?: string })?.email || "");

// ─── 绩效身份切换 ───
// 一个用户可能同时是多个部门的被考核人、多个职能角色：不切换时后端按全部角色聚合，
// 切换后数据范围与按钮权限只按该身份生效（防止以部门负责人身份操作 EMT 审批）。
const identities = ref<PerfIdentityItem[]>([]);
const identityKey = ref<string>("");
const identityLoading = ref(false);
const identityStale = ref(false);

const singleAdminIdentity = computed(() => {
  const [item] = identities.value;
  return !identityStale.value && identities.value.length === 1 && item?.kind === "admin"
    ? item
    : undefined;
});
const activeIdentityLabel = computed(
  () =>
    identities.value.find((item) => item.key === identityKey.value)?.label ??
    singleAdminIdentity.value?.label ??
    ""
);
const identityHint = computed(() => {
  if (identityStale.value) return "身份已失效，请重新选择";
  if (!identityKey.value) return "未切换时按全部角色聚合显示";
  return "";
});

async function loadIdentities(): Promise<void> {
  try {
    const response = await PerfIdentityAPI.options();
    const data = response.data.data;
    identities.value = data?.items ?? [];
    identityKey.value = data?.active ?? "";
    identityStale.value = Boolean(data?.stale);
    await applyDefaultIdentity(data?.active, data?.default_key, identities.value);
  } catch {
    identities.value = [];
  }
}

/**
 * 管理员默认进入非管理者身份（搭建§五.1）：仅当存在管理员身份且从未切换过时自动落到默认身份；
 * 纯业务多角色用户保持聚合口径，避免登录后看不到分管的全部部门。
 */
async function applyDefaultIdentity(
  active: string | null | undefined,
  defaultKey: string | null | undefined,
  items: PerfIdentityItem[]
): Promise<void> {
  if (active || !defaultKey || items.length < 2) return;
  if (!items.some((item) => item.kind === "admin")) return;
  try {
    const response = await PerfIdentityAPI.switch(defaultKey);
    identities.value = response.data.data?.items ?? items;
    identityKey.value = defaultKey;
    // 首次进入即按非管理员身份加载，重载一次让菜单/按钮与数据范围一致
    await userStore.getUserInfo();
    window.location.reload();
  } catch {
    // 默认身份切换失败不阻塞页面，用户可手动选择
  }
}

async function handleIdentityChange(value: string): Promise<void> {
  identityLoading.value = true;
  try {
    const response = await PerfIdentityAPI.switch(value);
    identities.value = response.data.data?.items ?? identities.value;
    identityKey.value = response.data.data?.active ?? value;
    identityStale.value = false;
    await userStore.getUserInfo();
    ElMessage.success("身份已切换，页面将按新身份重新加载");
    // 菜单/按钮权限已变，整页重载保证路由与按钮状态一致
    window.setTimeout(() => window.location.reload(), 300);
  } catch {
    // 失败时回滚选中项，避免显示与实际身份不一致
    const response = await PerfIdentityAPI.options().catch(() => null);
    identityKey.value = response?.data.data?.active ?? "";
  } finally {
    identityLoading.value = false;
  }
}

onMounted(loadIdentities);

function goPage(path: string): void {
  router.push(path);
}

function lockScreen(): void {
  mittBus.emit("openLockScreen");
}

function handleLogout(): void {
  closeUserMenu();
  setTimeout(async () => {
    try {
      await ElMessageBox.confirm(t("common.logoutTips"), t("common.tips"), {
        confirmButtonText: t("common.confirm"),
        cancelButtonText: t("common.cancel"),
        customClass: "login-out-dialog",
      });
      await userStore.logout();
    } catch {
      // 用户取消
    }
  }, 200);
}

function closeUserMenu(): void {
  setTimeout(() => {
    userMenuPopover.value?.hide?.();
  }, 100);
}
</script>

<style scoped>
/* ElPopover 基于 Tooltip：触发层默认 inline-block，与顶栏 flex 图标中线对齐 */
.fa-user-menu .el-tooltip__trigger {
  display: inline-flex !important;
  align-items: center;
  line-height: 1;
}

/* 顶栏头像右下角在线状态（对齐旧版顶栏）；占位与 FaIconButton size-8.5 一致 */
.fa-user-menu__avatar-ref {
  position: relative;
  box-sizing: border-box;
}

.fa-user-menu__online-dot {
  position: absolute;
  right: 0;
  bottom: 0;
  z-index: 1;
  width: 8px;
  height: 8px;
  pointer-events: none;
  background-color: var(--el-color-success);
  border-radius: 50%;
  box-shadow: 0 0 2px rgb(0 0 0 / 20%);
}

.identity-panel {
  padding-top: 12px;
  border-top: 1px solid var(--el-border-color-lighter);
}

.identity-panel__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 6px;
  font-size: 13px;
  color: var(--el-text-color-regular);
}

.identity-panel__current {
  max-width: calc(100% - 56px);
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: 12px;
  color: var(--el-color-primary);
  white-space: nowrap;
}

.identity-panel__select {
  width: 100%;
}

.identity-panel__hint {
  margin: 4px 0 0;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}
</style>
