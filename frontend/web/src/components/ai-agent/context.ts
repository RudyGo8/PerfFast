/**
 * AI 页面上下文：页面只发布结构化范围，不复制业务响应、不触发业务请求。
 * 上下文仅作为理解问题的提示，数据权限与身份最终由后端按登录会话判定。
 */
import { onActivated, onBeforeUnmount, onDeactivated, reactive, readonly, ref, watch } from "vue";
import { useRoute } from "vue-router";
import { requestLanguage } from "@/locales";
import { formatMenuTitle } from "@/utils/navigation";

/**
 * 入口场景：完整问答页 / 全局悬浮 / 工作台 / 业务页内嵌 / 策略分析 / 数据诊断。
 * 只用于会话归类、引导与头像配色，不参与任何授权判定（授权始终按登录会话在后端重新计算）。
 */
export type AgentScene =
  | "assistant"
  | "floating"
  | "workbench"
  | "embedded"
  | "strategy"
  | "data"
  | "index"
  | "contract"
  | "evaluation";

export interface AgentPageContext {
  page?: string;
  title?: string;
  path?: string;
  entity?: string;
  filters?: Record<string, string>;
  /** 业务范围：页面当前选择的考核周期 / 年度季度 / 部门 / 多部门范围。 */
  period_code?: string;
  period_id?: number | string;
  period_name?: string;
  year?: number | string;
  quarter?: string;
  dept_id?: number | string;
  dept_name?: string;
  org_scope?: Array<number | string>;
}

/** 业务页面可发布的动态范围；每次发送消息时由 store 重新取快照。 */
export type AgentBusinessContext = Pick<
  AgentPageContext,
  | "entity"
  | "filters"
  | "period_code"
  | "period_id"
  | "period_name"
  | "year"
  | "quarter"
  | "dept_id"
  | "dept_name"
  | "org_scope"
>;

const BUSINESS_KEYS = [
  "entity",
  "filters",
  "period_code",
  "period_id",
  "period_name",
  "year",
  "quarter",
  "dept_id",
  "dept_name",
  "org_scope",
] as const satisfies readonly (keyof AgentPageContext)[];

/** 统一动态业务上下文入口：页面把当前筛选发布到这里，AI 每次提问重新取最新值。 */
export function useAgentBusinessContext(getter: () => AgentBusinessContext): void {
  const publish = () => {
    const value = getter();
    const clean: Partial<AgentPageContext> = {};
    for (const key of BUSINESS_KEYS) {
      let item = value[key];
      if (typeof item === "string") item = item.trim() as typeof item;
      if (item === undefined || item === null || item === "") continue;
      if (Array.isArray(item) && !item.length) continue;
      (clean as Record<string, unknown>)[key] = item;
    }
    setAgentPageContext(clean);
  };
  const clear = () => {
    // 离开页面即清空业务范围，防止旧筛选被带到下一个页面。
    const cleared = Object.fromEntries(BUSINESS_KEYS.map((key) => [key, undefined]));
    setAgentPageContext(cleared as Partial<AgentPageContext>);
  };
  watch(getter, publish, { immediate: true, flush: "sync", deep: true });
  // 页面被 KeepAlive 缓存时不会重新挂载：失活清空、激活重新发布，保证上下文跟着当前页。
  onDeactivated(clear);
  onActivated(publish);
  onBeforeUnmount(clear);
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
  const publish = () => {
    const filters: Record<string, string> = {};
    for (const [key, value] of Object.entries(route.query)) {
      if (typeof value === "string" && value.length <= 120 && filters[key] === undefined) {
        filters[key] = value;
      }
    }
    const rawTitle = String(route.meta?.title ?? "");
    // 菜单标题是 i18n key 或后端中文名：统一走 formatMenuTitle 翻译，翻译缺失时保留原值。
    const title = formatMenuTitle(rawTitle) || rawTitle;
    // 路由里带的范围字段同时提升为扁平字段，后端按同一 Schema 读取。
    const lift = (key: string) =>
      typeof route.query[key] === "string" ? String(route.query[key]) : undefined;
    setAgentPageContext({
      page: String(route.name ?? route.path),
      title: title === rawTitle && rawTitle.includes(".") ? "" : title,
      path: route.path,
      filters: Object.keys(filters).length ? filters : undefined,
      period_code: lift("period_code"),
      period_id: lift("period_id"),
      year: lift("year"),
      quarter: lift("quarter"),
      dept_id: lift("dept_id"),
    });
  };
  watch(() => route.fullPath, publish, { immediate: true, flush: "sync" });
  // Keep the page's own filters and business context when switching languages.
  watch(requestLanguage, () => {
    const raw = String(route.meta?.title ?? "");
    if (raw && state.page === String(route.name ?? route.path)) {
      setAgentPageContext({ title: formatMenuTitle(raw) });
    }
  });
  onBeforeUnmount(resetAgentPageContext);
}
