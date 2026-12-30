<!-- 居中布局：与左侧栏一致的浅灰中性底（不参与交互） -->
<template>
  <div
    class="login-center-backdrop"
    :class="{ 'login-center-backdrop--viewport-fixed': viewportFixed }"
    aria-hidden="true"
  />
</template>

<script setup lang="ts">
defineOptions({ name: "LoginCenterBackdrop" });

interface Props {
  /** 铺满视口并置于底层（与固定顶栏配合） */
  viewportFixed?: boolean;
}

withDefaults(defineProps<Props>(), { viewportFixed: false });
</script>

<style scoped lang="scss">
.login-center-backdrop {
  position: absolute;
  inset: 0;
  z-index: 0;
  pointer-events: none;
  background: var(--brand-gray);
}

.login-center-backdrop--viewport-fixed {
  position: fixed;
}

html.dark .login-center-backdrop {
  background: var(--vi-canvas-solid);
}
</style>
