<!-- 系统 logo：优先使用接口 sys_web_logo，缺省用官方字标（紧凑入口用方形字标） -->
<template>
  <div class="flex shrink-0 items-center justify-center">
    <img
      :style="logoStyle"
      :src="resolvedSrc"
      :alt="customSrc ? 'Logo' : 'MAGENE'"
      class="object-contain"
      @error="onImgError"
    />
  </div>
</template>

<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { useSettingsStore } from "@stores";
import orangeLogoUrl from "@/assets/brand/magene-orange.svg";
import whiteLogoUrl from "@/assets/brand/magene-white.svg";

defineOptions({ name: "FaLogo" });

interface Props {
  /** 标识容器高度（含官方安全区），单位 px */
  size?: number | string;
  /** 自定义地址（如配置接口 sys_web_logo）；不传则用内置字标 */
  src?: string;
  /** 紧凑入口：使用方形字标，容器最小 40px */
  compact?: boolean;
  /** 按标识所在区域背景指定明暗；不传时跟随系统主题 */
  dark?: boolean;
}

const props = withDefaults(defineProps<Props>(), {
  size: 36,
  src: undefined,
  compact: false,
  dark: undefined,
});

const settings = useSettingsStore();
const fallbackTriggered = ref(false);
/** 自定义地址加载失败后回退内置字标 */
const customSrc = computed(() => !fallbackTriggered.value && props.src?.trim());

const resolvedSrc = computed(() => {
  if (customSrc.value) return customSrc.value;
  if (props.compact) return `${import.meta.env.BASE_URL.replace(/\/$/, "")}/magene-wordmark.svg`;
  return (props.dark ?? settings.isDark) ? whiteLogoUrl : orangeLogoUrl;
});

function onImgError() {
  if (!fallbackTriggered.value) {
    fallbackTriggered.value = true;
  }
}

const logoStyle = computed(() => {
  // 紧凑字标维持 1:1 容器并保证最小可见尺寸；官方横版字标按 2.5:1 显示
  const size =
    props.compact && !customSrc.value ? Math.max(40, Number(props.size)) : Number(props.size);
  return {
    width: `${size * (customSrc.value || props.compact ? 1 : 2.5)}px`,
    height: `${size}px`,
  };
});

watch(
  () => props.src,
  () => {
    fallbackTriggered.value = false;
  }
);
</script>
