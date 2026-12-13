/**
 * AI 智能体注册表：八种 Agent 的名称、职责、完成文案与头像配色唯一维护在这里。
 *
 * 入口场景只描述入口来源与会话隔离，不再决定头像颜色；头像与强调色一律按
 * ``agent``（后端真实执行身份）取色。真实执行智能体仍以 Trace 为准，
 * 本文件只提供身份展示所需的静态配置。
 */
import type { AgentScene } from "./context";

/** 后端 Agent 标识 → 品牌身份；名称用于按钮/标题/回答身份，不得在业务页面另写一份。 */
export const AGENT_BRANDS = {
  manager: { name: "智汇", role: "企业智能助手", done: "回答完成" },
  knowledge: { name: "智识", role: "知识智能", done: "检索完成" },
  index: { name: "智标", role: "指标智能", done: "分析完成" },
  contract: { name: "智约", role: "合约智能", done: "审查完成" },
  evaluation: { name: "智评", role: "评价智能", done: "评价完成" },
  analytics: { name: "智析", role: "分析智能", done: "分析完成" },
  data: { name: "智数", role: "数据智能", done: "诊断完成" },
  navigator: { name: "智导", role: "导航智能", done: "导航完成" },
} as const;

export type AgentIdentity = keyof typeof AGENT_BRANDS;

/** 兼容旧命名：入口场景里的 agent 字段现在直接使用后端身份标识。 */
export type AgentBrandKey = AgentIdentity;

export function isAgentIdentity(value?: string): value is AgentIdentity {
  return Boolean(value && Object.prototype.hasOwnProperty.call(AGENT_BRANDS, value));
}

/** 身份展示名；未知标识原样返回，避免把真实执行主体吞成「智汇」。 */
export function agentName(agent?: string): string {
  return agent && isAgentIdentity(agent) ? AGENT_BRANDS[agent].name : (agent ?? "");
}

export interface AgentSceneMeta {
  /** 外部入口名称：按钮文案与无障碍标签共用（AI + 智能体名称） */
  label: string;
  /** 内部面板标题：智能体名称 · 具体业务功能 */
  panelTitle: string;
  /** 该入口归属的智能体：入口/头像/标题按此保持同一身份 */
  agent: AgentIdentity;
  /** 具体功能说明：入口 tooltip 与无障碍描述使用，不进入品牌名称 */
  hint: string;
}

export const AGENT_SCENES = {
  // 全局悬浮助手保留独立入口样式；名称与问答页同属智汇。
  floating: {
    label: "AI 智汇",
    panelTitle: "智汇 · 全局助手",
    agent: "manager",
    hint: "AI 智汇",
  },
  assistant: {
    label: "AI 智汇",
    panelTitle: "智汇 · 智能问答",
    agent: "manager",
    hint: "企业智能助手：业务分析与智能问答",
  },
  // 智析：工作台洞察、策略分析、业务页内嵌统一科技蓝。
  workbench: {
    label: "AI 智析",
    panelTitle: "智析 · 智能洞察",
    agent: "analytics",
    hint: "智能洞察：绩效分析与风险诊断",
  },
  embedded: {
    label: "AI 智析",
    panelTitle: "智析 · 业务分析",
    agent: "analytics",
    hint: "业务分析：当前页面数据与风险",
  },
  strategy: {
    label: "AI 智析",
    panelTitle: "智析 · 战略分析",
    agent: "analytics",
    hint: "战略分析：目标承接、执行与风险",
  },
  data: {
    label: "AI 智数",
    panelTitle: "智数 · 数据智能",
    agent: "data",
    hint: "数据智能：质量诊断、证据覆盖与需求建议",
  },
  index: {
    label: "AI 智标",
    panelTitle: "智标 · 指标智能",
    agent: "index",
    hint: "指标智能：指标草拟、查重与健康度诊断",
  },
  contract: {
    label: "AI 智约",
    panelTitle: "智约 · 合约审查",
    agent: "contract",
    hint: "合约智能：编制辅助、提交前审查与版本对比",
  },
  evaluation: {
    label: "AI 智评",
    panelTitle: "智评 · 智能评价",
    agent: "evaluation",
    hint: "评价智能：佐证核查、评分差异与审核简报",
  },
} as const satisfies Record<AgentScene, AgentSceneMeta>;

export function sceneMeta(scene: AgentScene): AgentSceneMeta {
  return AGENT_SCENES[scene] ?? AGENT_SCENES.floating;
}

/** 场景强调色：按入口归属的 Agent 身份取色，同一智能体在任何入口保持同色。 */
export function sceneAccentStyle(scene: AgentScene): Record<string, string> {
  const { agent } = sceneMeta(scene);
  return {
    "--agent-scene-accent": `var(--ai-agent-${agent}-deep)`,
    "--agent-scene-accent-mid": `var(--ai-agent-${agent}-mid)`,
    "--agent-scene-accent-soft": `var(--ai-agent-${agent}-light)`,
  };
}
