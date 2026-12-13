<template>
  <span
    class="agent-ai-avatar"
    :class="[
      `is-${scene}`,
      `is-agent-${identity}`,
      {
        'is-complete': smiling,
        'is-running': isAgentRunning(state),
        'is-failed': state === 'failed',
        'agent-ai-float': interactive,
      },
    ]"
    :data-state="state"
    :style="size ? { width: size + 'px', height: size + 'px' } : undefined"
    v-on="interactive ? pointerEvents : {}"
    aria-hidden="true"
  >
    <svg class="agent-ai-avatar__svg" viewBox="0 0 64 64" focusable="false" aria-hidden="true">
      <defs>
        <radialGradient :id="badgeBaseId" cx="32%" cy="24%" r="85%">
          <stop offset="0" stop-color="var(--agent-ai-glass-top)" stop-opacity="0.8" />
          <stop offset="0.5" stop-color="var(--agent-ai-glass-mid)" stop-opacity="0.8" />
          <stop offset="1" stop-color="var(--agent-ai-glass-bottom)" stop-opacity="0.8" />
        </radialGradient>
        <linearGradient :id="headId" x1="20" y1="16" x2="44" y2="46" gradientUnits="userSpaceOnUse">
          <stop offset="0" stop-color="#ffffff" />
          <stop offset="0.7" stop-color="#fefdff" />
          <stop offset="1" stop-color="var(--agent-ai-light)" />
        </linearGradient>
        <linearGradient
          :id="visorId"
          x1="20"
          y1="24"
          x2="44"
          y2="38"
          gradientUnits="userSpaceOnUse"
        >
          <stop offset="0" stop-color="var(--agent-ai-visor-top)" />
          <stop offset="1" stop-color="var(--agent-ai-visor-bottom)" />
        </linearGradient>
        <linearGradient :id="eyeId" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stop-color="#ffffff" />
          <stop offset="0.45" stop-color="var(--agent-ai-light)" />
          <stop offset="1" stop-color="var(--agent-ai-mid)" />
        </linearGradient>
        <linearGradient :id="leafId" x1="32" y1="10" x2="32" y2="20" gradientUnits="userSpaceOnUse">
          <stop offset="0" stop-color="#ffffff" />
          <stop offset="0.6" stop-color="var(--agent-ai-light)" />
          <stop offset="1" stop-color="var(--agent-ai-tint)" />
        </linearGradient>
        <radialGradient :id="earId" cx="35%" cy="30%" r="75%">
          <stop offset="0" stop-color="#ffffff" />
          <stop offset="1" stop-color="var(--agent-ai-light)" />
        </radialGradient>
        <radialGradient :id="auraId" cx="50%" cy="50%" r="50%">
          <stop offset="0" stop-color="var(--agent-ai-light)" stop-opacity="0.06" />
          <stop offset="0.55" stop-color="var(--agent-ai-light)" stop-opacity="0.03" />
          <stop offset="1" stop-color="var(--agent-ai-mid)" stop-opacity="0" />
        </radialGradient>
      </defs>

      <circle cx="32" cy="32" r="31.1" :fill="`url(#${badgeBaseId})`" />
      <circle
        cx="32"
        cy="32"
        r="30.6"
        fill="none"
        stroke="var(--agent-ai-ring)"
        stroke-opacity="var(--agent-ai-ring-opacity)"
        stroke-width="0.95"
      />
      <circle
        cx="32"
        cy="32"
        r="29.4"
        fill="none"
        stroke="#ffffff"
        stroke-opacity="0.12"
        stroke-width="0.65"
      />
      <path
        d="M9.5 21.5A25 25 0 0 1 26 7.7"
        fill="none"
        stroke="#ffffff"
        stroke-opacity="0.45"
        stroke-width="1.4"
        stroke-linecap="round"
      />
      <ellipse class="ai-aura" cx="32" cy="31" rx="22" ry="21" :fill="`url(#${auraId})`" />

      <g transform="rotate(18 11 31)">
        <ellipse class="ai-ear" cx="11" cy="31" rx="5.5" ry="3.8" :fill="`url(#${earId})`" />
        <ellipse class="ai-ear-shade" cx="11.8" cy="31.4" rx="2.8" ry="1.7" />
      </g>
      <g transform="rotate(-18 53 31)">
        <ellipse class="ai-ear" cx="53" cy="31" rx="5.5" ry="3.8" :fill="`url(#${earId})`" />
        <ellipse class="ai-ear-shade" cx="52.2" cy="31.4" rx="2.8" ry="1.7" />
      </g>

      <rect
        class="ai-head"
        x="14.2"
        y="14.4"
        width="35.6"
        height="31.2"
        rx="12"
        :fill="`url(#${headId})`"
      />
      <path class="ai-head-glint" d="M19.2 21.8c2.5-3.7 6-5.6 10.2-5.9" />

      <path class="ai-leaf" d="M32 17c-6 1-9-3-9-7 6 0 9 2 9 7Z" :fill="`url(#${leafId})`" />
      <path class="ai-leaf" d="M32 17c6 1 9-3 9-7-6 0-9 2-9 7Z" :fill="`url(#${leafId})`" />
      <path class="ai-leaf-vein" d="m27 13 4 3m6-3-4 3" />
      <path class="ai-stem" d="M32 19.5q-.5-2 0-4" />

      <rect
        class="ai-visor"
        x="19.2"
        y="23.6"
        width="25.6"
        height="13.8"
        rx="5.8"
        :fill="`url(#${visorId})`"
      />
      <path class="ai-visor-glint" d="M22.9 26c2.1-1.2 4.3-1.8 6.7-1.8" />

      <g class="ai-eyes-track">
        <g class="ai-expression ai-expression--open">
          <g class="ai-eye ai-eye--left">
            <rect class="ai-eye-glow" x="24.7" y="24.4" width="5.6" height="9.9" rx="2.8" />
            <rect
              class="ai-eye-core"
              x="25.4"
              y="25.1"
              width="4.2"
              height="8.5"
              rx="2.1"
              :fill="`url(#${eyeId})`"
            />
            <ellipse class="ai-eye-shine" cx="26.7" cy="26.9" rx="0.75" ry="1.15" />
          </g>
          <g class="ai-eye ai-eye--right">
            <rect class="ai-eye-glow" x="33.7" y="24.4" width="5.6" height="9.9" rx="2.8" />
            <rect
              class="ai-eye-core"
              x="34.4"
              y="25.1"
              width="4.2"
              height="8.5"
              rx="2.1"
              :fill="`url(#${eyeId})`"
            />
            <ellipse class="ai-eye-shine" cx="35.7" cy="26.9" rx="0.75" ry="1.15" />
          </g>
        </g>

        <g
          class="ai-expression ai-expression--smile"
          @animationend.self="smiling = false"
          @animationcancel.self="smiling = false"
        >
          <path class="ai-smile-glow" d="M23.4 34.6c1.1-3.1 2.9-4.7 4.6-4.7s3.4 1.5 4.4 4.5" />
          <path class="ai-smile-glow" d="M31.6 34.6c1.1-3.1 2.9-4.7 4.6-4.7s3.4 1.5 4.4 4.5" />
          <path class="ai-smile-eye" d="M23.4 34.6c1.1-3.1 2.9-4.7 4.6-4.7s3.4 1.5 4.4 4.5" />
          <path class="ai-smile-eye" d="M31.6 34.6c1.1-3.1 2.9-4.7 4.6-4.7s3.4 1.5 4.4 4.5" />
        </g>
      </g>

      <path class="ai-mouth" d="M28.8 40.3c.8 1.8 1.9 2.7 3.2 2.7s2.4-.9 3.2-2.7" />

      <g class="ai-label">
        <line class="ai-label-line" x1="16.8" y1="51.4" x2="21.8" y2="51.4" />
        <line class="ai-label-line" x1="42.2" y1="51.4" x2="47.2" y2="51.4" />
        <text class="ai-label-text" x="32" y="54.2" text-anchor="middle">AI</text>
      </g>
    </svg>
  </span>
</template>

<script setup lang="ts">
import { computed, onActivated, onDeactivated, ref, useId, watch } from "vue";
import type { AgentScene } from "./context";
import { sceneMeta, type AgentIdentity } from "./scenes";
import { isAgentRunning, type AgentState } from "./state";

defineOptions({ name: "AgentAvatar" });
const props = withDefaults(
  defineProps<{
    scene?: AgentScene;
    /** 真实执行身份；不传时按入口归属的 Agent 取色，传了则覆盖入口场景。 */
    agent?: AgentIdentity;
    state?: AgentState;
    /** 未指定时填充已有头像容器。 */
    size?: number;
    interactive?: boolean;
  }>(),
  { state: "idle", scene: "floating" }
);
const identity = computed<AgentIdentity>(() => props.agent ?? sceneMeta(props.scene).agent);

// 只响应当前实例观察到的运行 → 成功边沿，历史回放和重新挂载不触发。
const smiling = ref(false);
let active = true;
watch(
  () => props.state,
  (state, previous) => {
    smiling.value =
      active &&
      state === "completed" &&
      isAgentRunning(previous) &&
      !window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
  }
);
onDeactivated(() => {
  active = false;
  smiling.value = false;
});
onActivated(() => {
  active = true;
});

function trackEyes(event: PointerEvent) {
  const avatar = event.currentTarget as HTMLElement | null;
  if (!avatar || window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) return;
  const rect = avatar.getBoundingClientRect();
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
  avatar.style.setProperty("--agent-eye-x", `${(x * 1.3).toFixed(2)}px`);
  avatar.style.setProperty("--agent-eye-y", `${(y * 0.8).toFixed(2)}px`);
}

function resetEyes(event: Event) {
  const avatar = event.currentTarget as HTMLElement | null;
  if (!avatar) return;
  avatar.style.setProperty("--agent-eye-x", "0px");
  avatar.style.setProperty("--agent-eye-y", "0px");
}

const pointerEvents = { pointermove: trackEyes, pointerleave: resetEyes, pointercancel: resetEyes };
const uid = useId().replace(/[^a-zA-Z0-9_-]/g, "");
const badgeBaseId = `agent-ai-badge-base-${uid}`;
const headId = `agent-ai-head-${uid}`;
const visorId = `agent-ai-visor-${uid}`;
const eyeId = `agent-ai-eye-${uid}`;
const leafId = `agent-ai-leaf-${uid}`;
const earId = `agent-ai-ear-${uid}`;
const auraId = `agent-ai-aura-${uid}`;
</script>

<style scoped>
/* 颜色只按 Agent 身份覆盖深/中/浅三档，入口场景不参与取色。
   三档颜色统一取 styles/core/_brand.scss 的 --ai-agent-* Token，组件内不再写死。 */
.agent-ai-avatar {
  --agent-ai-deep: var(--ai-agent-manager-deep);
  --agent-ai-mid: var(--ai-agent-manager-mid);
  --agent-ai-light: var(--ai-agent-manager-light);

  /* 玻璃球保持浅 → 中的通透感，深色留给描边与五官 */
  --agent-ai-glass-top: var(--agent-ai-light);
  --agent-ai-glass-mid: color-mix(in srgb, var(--agent-ai-mid) 45%, var(--agent-ai-light));
  --agent-ai-glass-bottom: var(--agent-ai-mid);
  --agent-ai-tint: color-mix(in srgb, var(--agent-ai-mid) 40%, var(--agent-ai-light));
  --agent-ai-ring: var(--agent-ai-deep);
  --agent-ai-ring-opacity: 0.6;
  --agent-ai-label: color-mix(in srgb, var(--agent-ai-deep) 85%, #000);
  --agent-ai-visor-top: color-mix(in srgb, var(--agent-ai-deep) 85%, #000);
  --agent-ai-visor-bottom: color-mix(in srgb, var(--agent-ai-deep) 60%, #000);

  position: relative;
  display: block;
  width: 100%;
  height: 100%;
  border-radius: 50%;
  box-shadow:
    0 6px 16px color-mix(in srgb, var(--agent-ai-deep) 9%, transparent),
    0 0 16px color-mix(in srgb, var(--agent-ai-light) 9%, transparent);
  isolation: isolate;
}

.agent-ai-avatar.is-agent-manager {
  --agent-ai-deep: var(--ai-agent-manager-deep);
  --agent-ai-mid: var(--ai-agent-manager-mid);
  --agent-ai-light: var(--ai-agent-manager-light);
}

.agent-ai-avatar.is-agent-knowledge {
  --agent-ai-deep: var(--ai-agent-knowledge-deep);
  --agent-ai-mid: var(--ai-agent-knowledge-mid);
  --agent-ai-light: var(--ai-agent-knowledge-light);
}

.agent-ai-avatar.is-agent-index {
  --agent-ai-deep: var(--ai-agent-index-deep);
  --agent-ai-mid: var(--ai-agent-index-mid);
  --agent-ai-light: var(--ai-agent-index-light);
}

.agent-ai-avatar.is-agent-contract {
  --agent-ai-deep: var(--ai-agent-contract-deep);
  --agent-ai-mid: var(--ai-agent-contract-mid);
  --agent-ai-light: var(--ai-agent-contract-light);
}

.agent-ai-avatar.is-agent-evaluation {
  --agent-ai-deep: var(--ai-agent-evaluation-deep);
  --agent-ai-mid: var(--ai-agent-evaluation-mid);
  --agent-ai-light: var(--ai-agent-evaluation-light);
}

.agent-ai-avatar.is-agent-analytics {
  --agent-ai-deep: var(--ai-agent-analytics-deep);
  --agent-ai-mid: var(--ai-agent-analytics-mid);
  --agent-ai-light: var(--ai-agent-analytics-light);
}

.agent-ai-avatar.is-agent-data {
  --agent-ai-deep: var(--ai-agent-data-deep);
  --agent-ai-mid: var(--ai-agent-data-mid);
  --agent-ai-light: var(--ai-agent-data-light);
}

.agent-ai-avatar.is-agent-navigator {
  --agent-ai-deep: var(--ai-agent-navigator-deep);
  --agent-ai-mid: var(--ai-agent-navigator-mid);
  --agent-ai-light: var(--ai-agent-navigator-light);
}

:global(html.dark .agent-ai-avatar) {
  --agent-ai-glass-top: var(--agent-ai-deep);
  --agent-ai-glass-mid: color-mix(in srgb, var(--agent-ai-deep) 80%, #000);
  --agent-ai-glass-bottom: color-mix(in srgb, var(--agent-ai-deep) 60%, #000);
  --agent-ai-ring: var(--agent-ai-mid);
  --agent-ai-ring-opacity: 0.85;
  --agent-ai-label: var(--agent-ai-light);

  box-shadow:
    0 4px 14px rgb(0 0 0 / 24%),
    0 0 12px color-mix(in srgb, var(--agent-ai-mid) 18%, transparent);
}

:global(html.dark .agent-ai-avatar::before) {
  background: radial-gradient(
    circle at 48% 50%,
    color-mix(in srgb, var(--agent-ai-mid) 25%, transparent) 30%,
    color-mix(in srgb, var(--agent-ai-deep) 45%, transparent) 46%,
    color-mix(in srgb, var(--agent-ai-deep) 20%, transparent) 61%,
    transparent 77%
  );
}

.agent-ai-avatar:is(.is-running, .is-failed)::after {
  position: absolute;
  inset: -2px;
  content: "";
  border: 2px solid var(--el-color-danger);
  border-radius: 50%;
}

.agent-ai-avatar.is-running::after {
  border-color: var(--agent-ai-mid) transparent var(--agent-ai-mid) var(--agent-ai-mid);
  animation: agent-running 1s linear infinite;
}
@keyframes agent-running {
  to {
    transform: rotate(360deg);
  }
}

.agent-ai-avatar::before {
  position: absolute;
  inset: -8px;
  z-index: -1;
  content: "";
  background: radial-gradient(
    circle at 48% 50%,
    rgb(255 255 255 / 95%) 30%,
    color-mix(in srgb, var(--agent-ai-light) 70%, transparent) 46%,
    color-mix(in srgb, var(--agent-ai-mid) 30%, transparent) 61%,
    transparent 77%
  );
  border-radius: 50%;
  opacity: 0.204;
  filter: blur(7.5px);
  transform: scale(1);
  transition:
    opacity 0.22s ease,
    transform 0.22s ease;
}

:global(.agent-ai-launcher:hover .agent-ai-avatar::before) {
  opacity: 0.288;
  transform: scale(1.07);
}

.agent-ai-avatar__svg {
  display: block;
  width: 100%;
  height: 100%;
  overflow: visible;
}

.ai-stem {
  opacity: 0.9;
  fill: none;
  stroke: var(--agent-ai-mid);
  stroke-width: 1.2;
  stroke-linecap: round;
}

.ai-leaf {
  filter: drop-shadow(0 1px 2px color-mix(in srgb, var(--agent-ai-deep) 22%, transparent));
  stroke: var(--agent-ai-mid);
  stroke-width: 0.7;
}

.ai-leaf-vein {
  fill: none;
  stroke: color-mix(in srgb, var(--agent-ai-mid) 65%, transparent);
  stroke-width: 0.65;
  stroke-linecap: round;
}

.ai-aura {
  opacity: 0.7;
}

.ai-ear {
  stroke: rgb(255 255 255 / 55%);
  stroke-width: 0.6;
}

.ai-ear-shade {
  opacity: 0.5;
  fill: var(--agent-ai-tint);
}

.ai-head {
  filter: drop-shadow(0 2px 2.5px color-mix(in srgb, var(--agent-ai-deep) 25%, transparent));
  stroke: rgb(255 255 255 / 95%);
  stroke-width: 0.7;
}

.ai-head-glint {
  opacity: 0.75;
  fill: none;
  stroke: #fff;
  stroke-width: 1.4;
  stroke-linecap: round;
}

.ai-visor {
  filter: drop-shadow(0 0 2px color-mix(in srgb, var(--agent-ai-mid) 28%, transparent));
  stroke: rgb(255 255 255 / 10%);
  stroke-width: 0.6;
}

.ai-visor-glint {
  fill: none;
  stroke: rgb(255 255 255 / 22%);
  stroke-width: 1;
  stroke-linecap: round;
}

.ai-eyes-track {
  transform: translate(var(--agent-eye-x, 0), var(--agent-eye-y, 0));
  transition: transform 0.12s ease-out;
}

.ai-expression--smile {
  opacity: 0;
}

.ai-eye {
  transform-origin: center;
  transform-box: fill-box;
  animation: agent-ai-blink 3.6s infinite;
  /* 首次出现后约一秒内眨眼，之后仍按原周期播放。 */
  animation-delay: -2.5s;
}

.ai-eye-glow {
  opacity: 0.5;
  fill: var(--agent-ai-mid);
}

.ai-eye-core {
  filter: drop-shadow(0 0 2px color-mix(in srgb, var(--agent-ai-light) 95%, transparent));
}

.ai-eye-shine {
  opacity: 0.95;
  fill: #fff;
}

.ai-mouth {
  fill: none;
  stroke: var(--agent-ai-deep);
  stroke-width: 1.3;
  stroke-linecap: round;
}

.ai-smile-glow {
  opacity: 0.22;
  fill: none;
  stroke: var(--agent-ai-light);
  stroke-width: 5.5;
  stroke-linecap: round;
}

.ai-smile-eye {
  fill: none;
  stroke: var(--agent-ai-light);
  stroke-width: 2;
  stroke-linecap: round;
}

.ai-label-line {
  opacity: 0.92;
  stroke: #fff;
  stroke-width: 1.5;
  stroke-linecap: round;
}

.ai-label-text {
  font-family: var(--brand-font);
  font-size: 8.8px;
  font-weight: var(--font-weight-bold);
  letter-spacing: 0.2px;
  fill: var(--agent-ai-label);
}

.agent-ai-avatar.is-complete .ai-expression--open {
  animation: agent-ai-open-hide 1.6s ease both;
}

.agent-ai-avatar.is-complete .ai-expression--smile {
  animation: agent-ai-smile-show 1.6s ease both;
}

/* 约 3.6 秒一次眨眼，全部由 CSS 驱动，不占用主线程。 */
@keyframes agent-ai-blink {
  0%,
  89%,
  100% {
    transform: scaleY(1);
  }

  91.5%,
  94% {
    transform: scaleY(0.08);
  }

  96% {
    transform: scaleY(1);
  }
}

@keyframes agent-ai-open-hide {
  0%,
  12% {
    opacity: 1;
  }

  16%,
  84% {
    opacity: 0;
  }

  92%,
  100% {
    opacity: 1;
  }
}

@keyframes agent-ai-smile-show {
  0%,
  12% {
    opacity: 0;
  }

  16%,
  84% {
    opacity: 1;
  }

  92%,
  100% {
    opacity: 0;
  }
}

.agent-ai-float {
  animation: agent-ai-float 14s ease-in-out infinite;
}

:global(.agent-ai-launcher:is(:hover, :focus-visible, .is-page-hidden) .agent-ai-float) {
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

@media (prefers-reduced-motion: reduce) {
  .agent-ai-float,
  .agent-ai-avatar.is-running::after,
  .agent-ai-avatar .ai-eye {
    animation: none !important;
  }

  .agent-ai-avatar.is-complete .ai-expression--open,
  .agent-ai-avatar.is-complete .ai-expression--smile {
    animation: none;
  }

  .ai-eyes-track {
    transform: none;
    transition: none;
  }

  .agent-ai-avatar::before {
    transform: none;
    transition: none;
  }

  :global(.agent-ai-launcher:hover .agent-ai-avatar::before) {
    transform: none;
  }
}
</style>
