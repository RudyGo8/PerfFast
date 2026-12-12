<!--
  信息提示：图标 + 悬浮说明，对齐 SopFast 的备注/注释表达。
  - 悬停显示深色气泡，内容支持换行；读屏通过 aria-label 读取同一段说明；
  - 点击不向上冒泡，避免在可点击卡片里误触发父级操作。
-->
<template>
  <ElTooltip :placement="placement" effect="dark">
    <template #content>
      <slot name="content"
        ><span class="fa-info-tip__content">{{ content }}</span></slot
      >
    </template>
    <slot v-if="$slots.default" />
    <span v-else class="fa-info-tip" role="img" :aria-label="content" @click.stop>
      <FaSvgIcon :icon="icon" />
    </span>
  </ElTooltip>
</template>

<script setup lang="ts">
import FaSvgIcon from "@/components/base/fa-svg-icon/index.vue";

defineOptions({ name: "FaInfoTip" });

withDefaults(
  defineProps<{
    /** 悬浮说明文本，换行原样展示 */
    content?: string;
    placement?: "top" | "bottom" | "left" | "right" | "top-start" | "bottom-start";
    icon?: string;
  }>(),
  { placement: "bottom", icon: "ri:information-fill" }
);
</script>

<style scoped>
.fa-info-tip {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 14px;
  height: 14px;
  font-size: var(--font-size-body);
  line-height: 1;
  vertical-align: middle;
  color: var(--el-text-color-placeholder);
  cursor: help;
  border-radius: 50%;
  transition: color 0.15s ease;
}

.fa-info-tip:hover,
.fa-info-tip:focus-visible {
  color: var(--el-color-primary);
}

.fa-info-tip:focus-visible {
  outline: 2px solid var(--el-color-primary-light-7);
  outline-offset: 1px;
}

/* Tooltip 内容挂在 body 上，不能走 scoped 作用域 */
:global(.fa-info-tip__content) {
  display: block;
  max-width: 280px;
  font-size: var(--font-size-data);
  line-height: 1.6;
  text-align: left;
  white-space: pre-line;
}
</style>
