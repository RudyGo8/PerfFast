<!-- 登录、注册、忘记密码左侧品牌背景 -->
<template>
  <div class="login-left-view">
    <div v-if="!hideTopBranding" class="login-left-view__brand">
      <FaLogo size="46" :src="webLogoSrc" />
      <span>{{ siteTitle }}</span>
    </div>
    <div class="login-left-view__content">
      <FaLogo size="140" :src="webLogoSrc" />
      <div class="login-left-view__copy">
        <h1>
          {{ loginTitle || $t("login.leftView.title") }}
        </h1>
        <p>
          {{ loginSubtitle || $t("login.leftView.subTitle") }}
        </p>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import AppConfig from "@/config";
import { useConfigStore } from "@stores";

defineOptions({ name: "FaLoginLeftView" });

interface Props {
  /** 顶栏已展示 Logo/标题/版本时隐藏左侧重复顶栏 */
  hideTopBranding?: boolean;
}

withDefaults(defineProps<Props>(), {
  hideTopBranding: false,
});

const configStore = useConfigStore();

const loginTitle = computed(() => configStore.configData.login_title?.config_value?.trim() || "");
const loginSubtitle = computed(
  () => configStore.configData.login_subtitle?.config_value?.trim() || ""
);

/** 接口 logo_url，空则 FaLogo 内置默认图 */
const webLogoSrc = computed(
  () => configStore.configData.logo_url?.config_value?.trim() || undefined
);

const siteTitle = computed(
  () => configStore.configData.sys_name?.config_value?.trim() || AppConfig.systemInfo.name
);
</script>

<style lang="scss" scoped>
.login-left-view {
  position: relative;
  display: flex;
  align-items: center;
  justify-content: center;
  height: 100%;
  padding: 32px;
  background: var(--brand-gray);
  border-right: 1px solid var(--brand-border);
}

.login-left-view__brand {
  position: absolute;
  top: 20px;
  left: 32px;
  display: flex;
  gap: 12px;
  align-items: center;
}

.login-left-view__content {
  display: flex;
  flex-direction: column;
  gap: 36px;
  align-items: flex-start;
  width: min(560px, 100%);
}

.login-left-view__copy {
  position: relative;
  padding-left: 26px;

  &::before {
    position: absolute;
    top: 32px;
    left: 0;
    width: 3px;
    height: 48px;
    content: "";
    background: var(--brand-orange);
    border-radius: 2px;
  }

  h1 {
    margin: 0;
    font-size: clamp(26px, 2vw, 34px);
    font-weight: 600;
    line-height: 1.4;
    color: var(--brand-blue);
    text-wrap: balance;
  }

  p {
    max-width: 420px;
    margin: 18px 0 0;
    font-size: var(--font-size-body);
    line-height: var(--line-height-body);
    color: var(--el-text-color-regular);
    text-wrap: pretty;
  }
}

html.dark .login-left-view {
  background: #191919;
  border-color: #333;
}

html.dark .login-left-view__copy h1 {
  color: var(--brand-white);
}

@media (width <= 1180px) {
  .login-left-view {
    display: none;
  }
}
</style>
