<template>
  <template v-if="allowed">
    <button
      v-if="!opened || minimized"
      ref="launcher"
      type="button"
      class="agent-ai-launcher"
      data-testid="agent-launcher"
      :class="{ 'is-minimized': minimized, 'is-error': loadError, 'is-page-hidden': pageHidden }"
      :aria-label="launcherLabel"
      :aria-expanded="opened && !minimized"
      @click="open"
      @pointermove="trackEyes"
      @pointerleave="resetEyes"
      @blur="resetEyes"
    >
      <AgentAvatar class="agent-ai-float" scene="floating" :complete="completed" />
      <span class="agent-ai-tip" aria-hidden="true">{{ launcherLabel }}</span>
    </button>
    <AsyncWindow
      v-if="opened"
      :key="generation"
      :visible="!minimized"
      :target="target"
      @minimize="minimize"
      @close="close"
      @complete="completed = true"
      @start="completed = false"
    />
    <p v-if="loadError" role="alert" class="agent-ai-load-error">AI 智能分析加载失败，请重试</p>
  </template>
</template>
<script setup lang="ts">
import {
  computed,
  defineAsyncComponent,
  nextTick,
  ref,
  shallowRef,
  watch,
  onMounted,
  onBeforeUnmount,
} from "vue";
import { useRoute } from "vue-router";
import { useAgentStore, useUserStore } from "@stores";
import { checkPerm } from "@/utils/checkPerm";
import { agentPageContext, setAgentScene, useRouteAgentContext } from "./context";
import { agentOpenRequest } from "./open";
import AgentAvatar from "./AgentAvatar.vue";

const props = withDefaults(defineProps<{ target?: string }>(), { target: "body" });
const emit = defineEmits<{ dockChange: [opened: boolean] }>();
const route = useRoute();
const user = useUserStore();
const store = useAgentStore();
const opened = ref(false);
const minimized = ref(false);
const loadError = ref(false);
const completed = ref(false);
const generation = ref(0);
const launcher = ref<HTMLButtonElement>();
const pageHidden = ref(false);

useRouteAgentContext();

// 账号切换（含退出后登录另一账号）时清空上一账号的会话与消息。
store.bindOwner(Number(user.basicInfo.id) || 0);
watch(
  () => user.basicInfo.id,
  (id) => store.bindOwner(Number(id) || 0),
  { flush: "sync" }
);

function syncPageVisibility() {
  pageHidden.value = document.hidden;
}
onMounted(() => {
  syncPageVisibility();
  document.addEventListener("visibilitychange", syncPageVisibility);
});

function trackEyes(event: PointerEvent) {
  const button = event.currentTarget as HTMLElement | null;
  if (!button || window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) return;
  const rect = button.getBoundingClientRect();
  if (!rect.width || !rect.height) return;
  const x = Math.max(
    -1,
    Math.min(1, (event.clientX - rect.left - rect.width / 2) / (rect.width / 2))
  );
  const y = Math.max(
    -1,
    Math.min(1, (event.clientY - rect.top - rect.height / 2) / (rect.height / 2))
  );
  // 直接写 CSS 变量，不进入 Vue 响应式，避免悬浮移动引发业务页重渲染。
  button.style.setProperty("--agent-eye-x", `${(x * 1.3).toFixed(2)}px`);
  button.style.setProperty("--agent-eye-y", `${(y * 0.8).toFixed(2)}px`);
}

function resetEyes(event: Event) {
  const button = event.currentTarget as HTMLElement | null;
  if (!button) return;
  button.style.setProperty("--agent-eye-x", "0px");
  button.style.setProperty("--agent-eye-y", "0px");
}

const launcherLabel = computed(() => (minimized.value ? "恢复 AI 智能分析" : "AI 智能分析"));
const hasContext = computed(() => !!agentPageContext.page || !!agentPageContext.path);
// 与 SopFast 一致：入口只出现在业务页。兜底上下文对所有路由都成立，
// 因此壳层页（meta.shellRoute：首页、个人中心）与已有完整会话的问答页要显式排除。
const allowed = computed(
  () =>
    !!user.basicInfo.id &&
    hasContext.value &&
    !route.meta.shellRoute &&
    route.name !== "AiAgent" &&
    checkPerm("module_ai:agent:query")
);

// 页面切换后预取当前身份可用的快捷提问；入口不可用时不发请求。
watch(
  () => [allowed.value, agentPageContext.path, JSON.stringify(agentPageContext.filters ?? {})],
  ([isAllowed]) => {
    if (isAllowed) void store.loadSuggestions();
  },
  { immediate: true }
);

function makeWindow() {
  return defineAsyncComponent({
    loader: () => import("./AgentFloatingWindow.vue"),
    onError(_error, _retry, fail) {
      opened.value = false;
      loadError.value = true;
      fail();
    },
  });
}
const AsyncWindow = shallowRef(makeWindow());

watch(
  () => allowed.value && opened.value && !minimized.value && !loadError.value,
  (value) => emit("dockChange", value),
  { immediate: true, flush: "sync" }
);

onBeforeUnmount(() => {
  document.removeEventListener("visibilitychange", syncPageVisibility);
  emit("dockChange", false);
});

function open() {
  if (loadError.value) AsyncWindow.value = makeWindow();
  // 挂在 body 上是全局悬浮入口，挂到业务页 dock 容器里是页面内嵌入口；
  // 打开时按当前入口声明场景：只影响会话归类与引导，授权仍由后端按登录会话判定。
  setAgentScene(props.target && props.target !== "body" ? "embedded" : "floating");
  // 业务身份可能被其他页面/标签页切换；打开前重新核对，避免沿用旧身份的会话。
  void store.syncIdentity();
  loadError.value = false;
  completed.value = false;
  opened.value = true;
  minimized.value = false;
}

function focusLauncher() {
  void nextTick(() => launcher.value?.focus());
}

function minimize() {
  minimized.value = true;
  focusLauncher();
}

function close(restoreFocus = true) {
  opened.value = false;
  minimized.value = false;
  if (restoreFocus) focusLauncher();
}

// 与 SopFast 一致：切换页面即收起浮窗，只有再次点击入口才显示；会话与消息保留在 store。
watch(
  () => route.path,
  () => {
    if (opened.value) close(false);
  },
  { flush: "sync" }
);

// 页面主动唤起（如工作台「生成简报」）：与点击入口同一套可见性判定；
// 带问题时沿用同一套 SSE/证据链路自动提交，正在分析时不重复发起。
watch(agentOpenRequest, (request) => {
  if (!request || !allowed.value) return;
  open();
  if (request.prompt && !store.busy) void store.send(request.prompt, request.context);
});

// 真实一轮对话完成后播放一次微笑；手动停止或失败不触发。
watch(
  () => store.busy,
  (busy, wasBusy) => {
    if (busy) {
      completed.value = false;
      return;
    }
    if (!wasBusy) return;
    const last = store.messages[store.messages.length - 1];
    if (last?.role === "assistant" && String(last.content || "").trim() && !last.error) {
      completed.value = true;
    }
  }
);

// 权限撤回、账号更换或进入完整问答页时关闭私有窗口。
watch(
  () => [allowed.value, user.basicInfo.id, user.prems.join("|"), user.basicInfo.is_superuser],
  ([isAllowed]) => {
    if (!isAllowed) {
      close(false);
      generation.value++;
      loadError.value = false;
      completed.value = false;
    }
  },
  { flush: "sync" }
);
</script>
<style scoped>
.agent-ai-launcher {
  position: fixed;
  /* 与 SopFast 一致：相对旧位置（38%）上移 100px，短屏用 96px 兜底避免贴顶。 */
  top: max(96px, calc(38% - 100px));
  right: 16px;
  z-index: 1800;
  box-sizing: border-box;
  width: 48px;
  height: 48px;
  padding: 0;
  cursor: pointer;
  background: transparent;
  border: 0;
  border-radius: 50%;
  transform: translateY(-50%);
  transition:
    transform 0.18s ease,
    filter 0.18s ease;
  -webkit-tap-highlight-color: transparent;
}

.agent-ai-launcher:hover {
  filter: brightness(1.03) saturate(1.04);
  transform: translateY(-50%) scale(1.06);
}

.agent-ai-launcher:active {
  transform: translateY(-50%) scale(0.98);
}

.agent-ai-launcher:focus-visible {
  outline: 2px solid var(--brand-orange);
  outline-offset: 4px;
}

.agent-ai-launcher.is-error {
  box-shadow: 0 0 0 2px rgb(244 63 94 / 62%);
}

.agent-ai-launcher.is-minimized :deep(.agent-ai-avatar::before) {
  opacity: 0.165;
}

.agent-ai-float {
  pointer-events: none;
  animation: agent-ai-float 14s ease-in-out infinite;
}

.agent-ai-launcher:is(:hover, :focus-visible, .is-page-hidden) .agent-ai-float {
  animation-play-state: paused;
}

/* 前 2 秒升起、再用 2 秒回落，剩余 10 秒保持原位。 */
@keyframes agent-ai-float {
  0%,
  28.571429%,
  100% {
    transform: translateY(0);
  }

  14.285714% {
    transform: translateY(-8px);
  }
}

.agent-ai-tip {
  position: absolute;
  top: 50%;
  right: calc(100% + 12px);
  padding: 6px 10px;
  font: 500 12px/1.5 var(--brand-font);
  color: var(--el-text-color-primary);
  white-space: nowrap;
  pointer-events: none;
  background: var(--el-bg-color);
  border: 1px solid var(--brand-border);
  border-radius: 8px;
  box-shadow: 0 6px 18px rgb(0 0 0 / 10%);
  opacity: 0;
  transform: translate(4px, -50%);
  transition:
    opacity 0.15s ease,
    transform 0.15s ease;
}

.agent-ai-tip::after {
  position: absolute;
  top: 50%;
  left: 100%;
  width: 6px;
  height: 6px;
  content: "";
  background: var(--el-bg-color);
  border-top: 1px solid var(--brand-border);
  border-right: 1px solid var(--brand-border);
  transform: translate(-50%, -50%) rotate(45deg);
}

.agent-ai-launcher:hover .agent-ai-tip,
.agent-ai-launcher:focus-visible .agent-ai-tip {
  opacity: 1;
  transform: translate(0, -50%);
}

.agent-ai-load-error {
  position: fixed;
  top: calc(max(96px, calc(38% - 100px)) + 42px);
  right: 16px;
  z-index: 1800;
  max-width: 240px;
  padding: 8px 10px;
  font-size: var(--font-size-caption);
  line-height: 1.5;
  color: var(--el-color-danger);
  background: var(--el-bg-color);
  border: 1px solid color-mix(in srgb, var(--el-color-danger) 35%, var(--brand-border));
  border-radius: 8px;
  box-shadow: 0 6px 18px rgb(0 0 0 / 8%);
}

@media (width < 600px) {
  .agent-ai-launcher {
    right: 10px;
    width: 40px;
    height: 40px;
  }

  .agent-ai-tip {
    right: calc(100% + 8px);
  }

  .agent-ai-load-error {
    top: calc(max(96px, calc(38% - 100px)) + 36px);
    right: 10px;
  }
}

@media (prefers-reduced-motion: reduce) {
  .agent-ai-float {
    animation: none;
  }

  .agent-ai-launcher,
  .agent-ai-tip {
    transition: none;
  }

  .agent-ai-launcher:hover,
  .agent-ai-launcher:active {
    transform: translateY(-50%);
  }
}
</style>
