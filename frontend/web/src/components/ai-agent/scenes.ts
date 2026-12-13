/**
 * AI 智能体注册表：外部入口名称、内部定位、头像配色与强调色集中在这里维护。
 *
 * 场景由入口显式传入（AgentLauncher / AgentChatCore → AgentThread → AgentAvatar），
 * 不再根据 DOM 挂载位置推断；前端场景只描述入口来源，与后端 Agent 执行身份无关，
 * 真实执行智能体仍由 Supervisor 按任务动态调度，并以 Trace 为准。
 */
import type { AgentScene } from "./context";

/** 智能体品牌：外部入口统一「AI + 名称」，内部标题统一「名称 · 业务功能」。 */
export const AGENT_BRANDS = {
  hui: { name: "智汇", role: "企业智能助手" },
  shi: { name: "智识", role: "知识智能" },
  biao: { name: "智标", role: "指标智能" },
  yue: { name: "智约", role: "合约智能" },
  ping: { name: "智评", role: "评价智能" },
  xi: { name: "智析", role: "分析智能" },
  shu: { name: "智数", role: "数据智能" },
  dao: { name: "智导", role: "导航智能" },
} as const;

export type AgentBrandKey = keyof typeof AGENT_BRANDS;

export interface AgentSceneMeta {
  /** 外部入口名称：按钮文案与无障碍标签共用（AI + 智能体名称） */
  label: string;
  /** 内部面板标题：智能体名称 · 具体业务功能 */
  panelTitle: string;
  /** 该入口归属的智能体：入口/头像/标题按此保持同一身份 */
  agent: AgentBrandKey;
  /** 头像配色场景，取 styles/core/_brand.scss 的 --ai-avatar-* Token */
  avatar: AgentScene;
  /** 强调色 Token 前缀（同一组 Token 的 deep / mid / light 三档） */
  accent: string;
  /** 默认完成文案：回答完成 / 分析完成 / 洞察完成等，不展示执行智能体身份 */
  doneLabel: string;
  /** 具体功能说明：入口 tooltip 与无障碍描述使用，不进入品牌名称 */
  hint: string;
}

export const AGENT_SCENES = {
  // 全局悬浮助手保留独立入口样式；名称与问答页同属智汇。
  floating: {
    label: "AI 智汇",
    panelTitle: "智汇 · 全局助手",
    agent: "hui",
    avatar: "floating",
    accent: "--ai-avatar-floating",
    doneLabel: "分析完成",
    hint: "全局智能助手：业务问答与页面分析",
  },
  assistant: {
    label: "AI 智汇",
    panelTitle: "智汇 · 智能问答",
    agent: "hui",
    avatar: "assistant",
    accent: "--ai-avatar-assistant",
    doneLabel: "回答完成",
    hint: "企业智能助手：业务分析与智能问答",
  },
  // 智析：工作台洞察、策略分析、业务页内嵌统一科技蓝。
  workbench: {
    label: "AI 智析",
    panelTitle: "智析 · 智能洞察",
    agent: "xi",
    avatar: "workbench",
    accent: "--ai-avatar-strategy",
    doneLabel: "洞察完成",
    hint: "智能洞察：绩效分析与风险诊断",
  },
  embedded: {
    label: "AI 智析",
    panelTitle: "智析 · 业务分析",
    agent: "xi",
    avatar: "embedded",
    accent: "--ai-avatar-strategy",
    doneLabel: "分析完成",
    hint: "业务分析：当前页面数据与风险",
  },
  strategy: {
    label: "AI 智析",
    panelTitle: "智析 · 战略分析",
    agent: "xi",
    avatar: "strategy",
    accent: "--ai-avatar-strategy",
    doneLabel: "分析完成",
    hint: "战略分析：目标承接、执行与风险",
  },
  data: {
    label: "AI 智数",
    panelTitle: "智数 · 数据智能",
    agent: "shu",
    avatar: "data",
    accent: "--ai-avatar-data",
    doneLabel: "诊断完成",
    hint: "数据智能：质量诊断、证据覆盖与需求建议",
  },
  index: {
    label: "AI 智标",
    panelTitle: "智标 · 指标智能",
    agent: "biao",
    avatar: "index",
    accent: "--ai-avatar-index",
    doneLabel: "查重完成",
    hint: "指标智能：指标草拟、查重与健康度诊断",
  },
  contract: {
    label: "AI 智约",
    panelTitle: "智约 · 合约审查",
    agent: "yue",
    avatar: "contract",
    accent: "--ai-avatar-contract",
    doneLabel: "审查完成",
    hint: "合约智能：编制辅助、提交前审查与版本对比",
  },
  evaluation: {
    label: "AI 智评",
    panelTitle: "智评 · 智能评价",
    agent: "ping",
    avatar: "evaluation",
    accent: "--ai-avatar-evaluation",
    doneLabel: "评价完成",
    hint: "评价智能：佐证核查、评分差异与审核简报",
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
