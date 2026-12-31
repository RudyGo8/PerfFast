<template>
  <template v-if="allowed">
    <button
      v-if="!suspended && (!opened || minimized)"
      ref="launcher"
      type="button"
      class="agent-ai-launcher"
      data-testid="agent-launcher"
      :class="{ 'is-minimized': minimized, 'is-page-hidden': pageHidden }"
      :style="sceneAccentStyle(scene)"
      :aria-label="launcherLabel"
      :aria-expanded="opened && !minimized"
      @click="open"
    >
      <AgentAvatar
        interactive
        :scene="scene"
        :state="loadError ? 'failed' : store.stateForScene(scene)"
      />
      <span class="agent-ai-tip" aria-hidden="true">{{ launcherTip }}</span>
    </button>
    <AsyncWindow
      v-if="opened"
      :key="generation"
      :scene="scene"
      :visible="!minimized"
      :target="target"
      @minimize="minimize"
      @close="close"
    />
    <p v-if="loadError" role="alert" class="agent-ai-load-error">
      {{ $t("aiAgent.loadError") }}
    </p>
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
import { $t } from "@/locales";
import { checkPerm } from "@/utils/checkPerm";
import { agentPageContext, setAgentScene, useRouteAgentContext, type AgentScene } from "./context";
import { agentOpenRequest } from "./open";
import { sceneAccentStyle, sceneMeta } from "./scenes";
import AgentAvatar from "./AgentAvatar.vue";

const props = withDefaults(
  defineProps<{ target?: string; scene?: AgentScene; suspended?: boolean }>(),
  {
    target: "body",
    scene: "floating",
  }
);
const emit = defineEmits<{ dockChange: [opened: boolean] }>();
const route = useRoute();
const user = useUserStore();
const store = useAgentStore();
const opened = ref(false);
const minimized = ref(false);
const loadError = ref(false);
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

const launcherLabel = computed(() => {
  const label = sceneMeta(props.scene).label;
  return minimized.value ? $t("aiAgent.launcher.restore", { label }) : label;
});
// Tooltip 取场景提示文案；无障碍名称仍是外部入口名称。
const launcherTip = computed(() =>
  minimized.value
    ? $t("aiAgent.launcher.restore", { label: sceneMeta(props.scene).label })
    : sceneMeta(props.scene).hint
);
const hasContext = computed(() => !!agentPageContext.page || !!agentPageContext.path);
// 完整问答页已有独立会话入口。
const allowed = computed(
  () =>
    !!user.basicInfo.id &&
    hasContext.value &&
    route.name !== "AiAgent" &&
    checkPerm("module_ai:agent:query")
);

// 页面切换后预取当前身份可用的快捷提问；入口不可用时不发请求。
watch(
  () => [allowed.value, agentPageContext.path, JSON.stringify(agentPageContext.filters ?? {})],
  ([isAllowed]) => {
    if (isAllowed) void store.loadSuggestions(props.scene);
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
  // 场景由入口显式声明（不再按挂载位置推断）：只影响会话归类与引导，授权仍由后端按登录会话判定。
  setAgentScene(props.scene);
  // 业务身份可能被其他页面/标签页切换；打开前重新核对，避免沿用旧身份的会话。
  void store.syncIdentity();
  loadError.value = false;
  opened.value = true;
  minimized.value = false;
}

function focusLauncher() {
  void nextTick(() => launcher.value?.focus());
}

// 专业助手展开时保留智汇会话，关闭专业助手后由用户主动恢复。
watch(
  () => props.suspended,
  (suspended) => {
    if (suspended && opened.value) minimized.value = true;
  }
);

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
  if (request.prompt && !store.channel(props.scene).busy) {
    void store.send(props.scene, request.prompt, request.context);
  }
});

// 权限撤回、账号更换或进入完整问答页时关闭私有窗口。
watch(
  () => [allowed.value, user.basicInfo.id, user.prems.join("|"), user.basicInfo.is_superuser],
  ([isAllowed]) => {
    if (!isAllowed) {
      close(false);
      generation.value++;
      loadError.value = false;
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
  width: 40px;
  height: 40px;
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
  outline: 2px solid var(--agent-scene-accent, var(--brand-orange));
  outline-offset: 4px;
}

.agent-ai-launcher.is-minimized :deep(.agent-ai-avatar::before) {
  opacity: 0.165;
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
