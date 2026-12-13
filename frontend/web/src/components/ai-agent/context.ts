/**
 * AI 页面上下文：页面只发布结构化范围，不复制业务响应、不触发业务请求。
 * 上下文仅作为理解问题的提示，数据权限与身份最终由后端按登录会话判定。
 */
import { onActivated, onBeforeUnmount, onDeactivated, reactive, readonly, ref, watch } from "vue";
import { useRoute } from "vue-router";
import { useI18n } from "vue-i18n";

/**
 * 入口场景：完整问答页 / 全局悬浮 / 工作台 / 业务页内嵌 / 策略分析 / 数据诊断。
 * 只用于会话归类、引导与头像配色，不参与任何授权判定（授权始终按登录会话在后端重新计算）。
 */
export type AgentScene = "assistant" | "floating" | "workbench" | "embedded" | "strategy" | "data";

export interface AgentPageContext {
  page?: string;
  title?: string;
  path?: string;
  entity?: string;
  filters?: Record<string, string>;
}

const scene = ref<AgentScene>("assistant");

export function setAgentScene(next: AgentScene): void {
  scene.value = next;
}

export function getAgentScene(): AgentScene {
  return scene.value;
}

const state = reactive<AgentPageContext>({});
export const agentPageContext = readonly(state);

export function setAgentPageContext(next: Partial<AgentPageContext>): void {
  Object.assign(state, next);
}

export function resetAgentPageContext(): void {
  for (const key of Object.keys(state)) delete (state as Record<string, unknown>)[key];
}

/** 业务页面可选接入：发布页面名称、当前对象与筛选条件。 */
export function useAgentPageContext(getter: () => AgentPageContext): void {
  let active = true;
  const publish = () => {
    if (active) setAgentPageContext(getter());
  };
  watch(getter, publish, { immediate: true, flush: "sync" });
  onActivated(() => {
    active = true;
    publish();
  });
  onDeactivated(() => {
    active = false;
  });
  onBeforeUnmount(() => {
    active = false;
  });
}

/** 兜底：按路由名称/标题生成上下文，页面未显式发布时也能描述当前页面。 */
export function useRouteAgentContext(): void {
  const route = useRoute();
  const { t } = useI18n();
  const publish = () => {
    const filters: Record<string, string> = {};
    for (const [key, value] of Object.entries(route.query)) {
      if (typeof value === "string" && value.length <= 120 && filters[key] === undefined) {
        filters[key] = value;
      }
    }
    const rawTitle = String(route.meta?.title ?? "");
    // 菜单标题是 i18n key（如 menu.home.title），先翻译再发布；翻译缺失时保留原值。
    const title = /^[a-z][a-z0-9_.]*$/.test(rawTitle) ? t(rawTitle) : rawTitle;
    setAgentPageContext({
      page: String(route.name ?? route.path),
      title: title === rawTitle && rawTitle.includes(".") ? "" : title,
      path: route.path,
      filters: Object.keys(filters).length ? filters : undefined,
    });
  };
  watch(() => route.fullPath, publish, { immediate: true, flush: "sync" });
  onBeforeUnmount(resetAgentPageContext);
}
