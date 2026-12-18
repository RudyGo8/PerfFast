/**
 * AI 智能体注册表：八种 Agent 的名称、职责、完成文案与头像配色唯一维护在这里。
 *
 * 入口场景只描述入口来源与会话隔离，不再决定头像颜色；头像与强调色一律按
 * ``agent``（后端真实执行身份）取色。真实执行智能体仍以 Trace 为准，
 * 本文件只提供身份展示所需的静态配置。
 */
import { $t } from "@/locales";
import type { AgentScene } from "./context";

/** 后端 Agent 标识 → 品牌身份；名称用于按钮/标题/回答身份，不得在业务页面另写一份。 */
export const AGENT_BRANDS = {
  manager: {
    get name() {
      return $t("aiAgent.brands.manager.name");
    },
    get role() {
      return $t("aiAgent.brands.manager.role");
    },
    get done() {
      return $t("aiAgent.brands.manager.done");
    },
  },
  knowledge: {
    get name() {
      return $t("aiAgent.brands.knowledge.name");
    },
    get role() {
      return $t("aiAgent.brands.knowledge.role");
    },
    get done() {
      return $t("aiAgent.brands.knowledge.done");
    },
  },
  index: {
    get name() {
      return $t("aiAgent.brands.index.name");
    },
    get role() {
      return $t("aiAgent.brands.index.role");
    },
    get done() {
      return $t("aiAgent.brands.index.done");
    },
  },
  contract: {
    get name() {
      return $t("aiAgent.brands.contract.name");
    },
    get role() {
      return $t("aiAgent.brands.contract.role");
    },
    get done() {
      return $t("aiAgent.brands.contract.done");
    },
  },
  evaluation: {
    get name() {
      return $t("aiAgent.brands.evaluation.name");
    },
    get role() {
      return $t("aiAgent.brands.evaluation.role");
    },
    get done() {
      return $t("aiAgent.brands.evaluation.done");
    },
  },
  analytics: {
    get name() {
      return $t("aiAgent.brands.analytics.name");
    },
    get role() {
      return $t("aiAgent.brands.analytics.role");
    },
    get done() {
      return $t("aiAgent.brands.analytics.done");
    },
  },
  data: {
    get name() {
      return $t("aiAgent.brands.data.name");
    },
    get role() {
      return $t("aiAgent.brands.data.role");
    },
    get done() {
      return $t("aiAgent.brands.data.done");
    },
  },
  navigator: {
    get name() {
      return $t("aiAgent.brands.navigator.name");
    },
    get role() {
      return $t("aiAgent.brands.navigator.role");
    },
    get done() {
      return $t("aiAgent.brands.navigator.done");
    },
  },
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
  floating: {
    get label() {
      return $t("aiAgent.scenes.floating.label");
    },
    get panelTitle() {
      return $t("aiAgent.scenes.floating.panelTitle");
    },
    agent: "manager",
    get hint() {
      return $t("aiAgent.scenes.floating.hint");
    },
  },
  assistant: {
    get label() {
      return $t("aiAgent.scenes.assistant.label");
    },
    get panelTitle() {
      return $t("aiAgent.scenes.assistant.panelTitle");
    },
    agent: "manager",
    get hint() {
      return $t("aiAgent.scenes.assistant.hint");
    },
  },
  workbench: {
    get label() {
      return $t("aiAgent.scenes.workbench.label");
    },
    get panelTitle() {
      return $t("aiAgent.scenes.workbench.panelTitle");
    },
    agent: "analytics",
    get hint() {
      return $t("aiAgent.scenes.workbench.hint");
    },
  },
  embedded: {
    get label() {
      return $t("aiAgent.scenes.embedded.label");
    },
    get panelTitle() {
      return $t("aiAgent.scenes.embedded.panelTitle");
    },
    agent: "analytics",
    get hint() {
      return $t("aiAgent.scenes.embedded.hint");
    },
  },
  strategy: {
    get label() {
      return $t("aiAgent.scenes.strategy.label");
    },
    get panelTitle() {
      return $t("aiAgent.scenes.strategy.panelTitle");
    },
    agent: "analytics",
    get hint() {
      return $t("aiAgent.scenes.strategy.hint");
    },
  },
  data: {
    get label() {
      return $t("aiAgent.scenes.data.label");
    },
    get panelTitle() {
      return $t("aiAgent.scenes.data.panelTitle");
    },
    agent: "data",
    get hint() {
      return $t("aiAgent.scenes.data.hint");
    },
  },
  index: {
    get label() {
      return $t("aiAgent.scenes.index.label");
    },
    get panelTitle() {
      return $t("aiAgent.scenes.index.panelTitle");
    },
    agent: "index",
    get hint() {
      return $t("aiAgent.scenes.index.hint");
    },
  },
  contract: {
    get label() {
      return $t("aiAgent.scenes.contract.label");
    },
    get panelTitle() {
      return $t("aiAgent.scenes.contract.panelTitle");
    },
    agent: "contract",
    get hint() {
      return $t("aiAgent.scenes.contract.hint");
    },
  },
  evaluation: {
    get label() {
      return $t("aiAgent.scenes.evaluation.label");
    },
    get panelTitle() {
      return $t("aiAgent.scenes.evaluation.panelTitle");
    },
    agent: "evaluation",
    get hint() {
      return $t("aiAgent.scenes.evaluation.hint");
    },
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
