/**
 * AI 场景注册表：入口名称、头像配色与强调色集中在这里维护。
 *
 * 场景由入口显式传入（AgentLauncher / AgentChatCore → AgentThread → AgentAvatar），
 * 不再根据 DOM 挂载位置推断；前端场景只描述入口来源，与后端 Agent 执行身份无关，
 * 真实执行智能体仍由 Supervisor 按任务动态调度，并以 Trace 为准。
 */
import type { AgentScene } from "./context";

export interface AgentSceneMeta {
  /** 入口名称：按钮文案、面板标题与无障碍标签共用 */
  label: string;
  /** 头像配色场景，取 styles/core/_brand.scss 的 --ai-avatar-* Token */
  avatar: AgentScene;
  /** 强调色 Token 前缀（同一组 Token 的 deep / mid / light 三档） */
  accent: string;
  /** 默认完成文案：回答完成 / 分析完成 / 洞察完成等，不展示执行智能体身份 */
  doneLabel: string;
}

export const AGENT_SCENES = {
  floating: {
    label: "AI 智能分析",
    avatar: "floating",
    accent: "--ai-avatar-floating",
    doneLabel: "分析完成",
  },
  assistant: {
    label: "智能问答",
    avatar: "assistant",
    accent: "--ai-avatar-assistant",
    doneLabel: "回答完成",
  },
  workbench: {
    label: "AI 智能洞察",
    avatar: "workbench",
    accent: "--ai-avatar-workbench",
    doneLabel: "洞察完成",
  },
  embedded: {
    label: "AI 分析",
    avatar: "embedded",
    accent: "--ai-avatar-embedded",
    doneLabel: "分析完成",
  },
  strategy: {
    label: "AI 分析",
    avatar: "strategy",
    accent: "--ai-avatar-strategy",
    doneLabel: "分析完成",
  },
  data: {
    label: "AI 数据诊断",
    avatar: "data",
    accent: "--ai-avatar-data",
    doneLabel: "诊断完成",
  },
} as const satisfies Record<AgentScene, AgentSceneMeta>;

export function sceneMeta(scene: AgentScene): AgentSceneMeta {
  return AGENT_SCENES[scene] ?? AGENT_SCENES.floating;
}

/** 场景强调色：面板主色、按钮与焦点环统一取这里，组件里不再写死颜色。 */
export function sceneAccentStyle(scene: AgentScene): Record<string, string> {
  const { accent } = sceneMeta(scene);
  return {
    "--agent-scene-accent": `var(${accent}-deep)`,
    "--agent-scene-accent-mid": `var(${accent}-mid)`,
    "--agent-scene-accent-soft": `var(${accent}-light)`,
  };
}
