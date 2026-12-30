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
        <div class="login-left-view__eyebrow">
          {{ siteTitle }} · {{ $t("login.leftView.eyebrow") }}
        </div>
        <h1>
          {{ loginTitle || $t("login.leftView.title") }}
        </h1>
        <p>
          {{ loginSubtitle || $t("login.leftView.subTitle") }}
        </p>
        <ul class="login-left-view__capabilities">
          <li>{{ $t("login.leftView.strategy") }}</li>
          <li>{{ $t("login.leftView.goal") }}</li>
          <li>{{ $t("login.leftView.review") }}</li>
        </ul>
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

/** 旧版模板种子文案不再展示，回退到当前 i18n 品牌文案；后台自定义内容保持优先。 */
const LEGACY_TITLES = [
  "一款兼具设计美学与高效开发的后台系统",
  "A backend system of beauty and efficiency",
  "数据驱动绩效管理平台",
  "Data-driven performance management",
];
const LEGACY_SUBTITLES = [
  "提供安全、高效、可扩展的管理解决方案，助力企业数字化转型与业务增长。",
  "Provide secure, efficient, and scalable management solutions to help enterprises digitalize and grow their businesses.",
  "贯通目标、合约与评价数据，让考核更客观、决策更高效。",
  "Connect goals, contracts and review data for fairer evaluation and faster decisions.",
];

const loginTitle = computed(() => {
  const value = configStore.configData.login_title?.config_value?.trim() || "";
  return LEGACY_TITLES.includes(value) ? "" : value;
});
const loginSubtitle = computed(() => {
  const value = configStore.configData.login_subtitle?.config_value?.trim() || "";
  return LEGACY_SUBTITLES.includes(value) ? "" : value;
});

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

.login-left-view__eyebrow {
  margin-bottom: 12px;
  font-size: var(--font-size-caption);
  font-weight: var(--font-weight-medium);
  line-height: 1.5;
  color: var(--el-text-color-regular);
  letter-spacing: 0.08em;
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
    font-weight: var(--font-weight-semibold);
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

.login-left-view__capabilities {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  padding: 0;
  margin: 26px 0 0;
  list-style: none;

  li {
    padding: 5px 12px;
    font-size: var(--font-size-caption);
    line-height: 1.5;
    color: var(--brand-blue);
    background: color-mix(in srgb, var(--brand-blue) 5%, transparent);
    border: 1px solid color-mix(in srgb, var(--brand-blue) 12%, transparent);
    border-radius: 4px;
  }
}

html.dark .login-left-view {
  background: var(--vi-sidebar-bg);
  border-color: var(--vi-sidebar-border);
}

html.dark .login-left-view__copy h1 {
  color: var(--vi-white);
}

html.dark .login-left-view__capabilities li {
  color: var(--vi-sidebar-text);
  background: var(--vi-sidebar-hover-bg);
  border-color: var(--vi-sidebar-border);
}

@media (width <= 1180px) {
  .login-left-view {
    display: none;
  }
}
</style>
