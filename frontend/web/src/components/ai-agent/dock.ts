import type { InjectionKey, ShallowRef } from "vue";

/** 页面内的专业助手共用布局右侧的唯一停靠区。 */
export const agentDockKey: InjectionKey<{
  target: string;
  closeActive: ShallowRef<(() => void) | undefined>;
}> = Symbol("agentDock");
