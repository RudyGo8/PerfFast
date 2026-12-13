import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

import type { AgentScene } from "../context";
import {
  AGENT_BRANDS,
  AGENT_SCENES,
  sceneAccentStyle,
  sceneMeta,
  type AgentIdentity,
} from "../scenes";

const SCENES: AgentScene[] = [
  "floating",
  "assistant",
  "workbench",
  "embedded",
  "strategy",
  "data",
  "index",
  "contract",
  "evaluation",
];

const IDENTITIES: AgentIdentity[] = [
  "manager",
  "knowledge",
  "index",
  "contract",
  "evaluation",
  "analytics",
  "data",
  "navigator",
];

const COLORS: Record<AgentIdentity, string> = {
  manager: "#de491e",
  knowledge: "#0f3f4d",
  index: "#b7791f",
  contract: "#318e72",
  evaluation: "#c04b78",
  analytics: "#3568d4",
  data: "#7957c8",
  navigator: "#64748b",
};

const SCENE_AGENTS: Record<AgentScene, AgentIdentity> = {
  floating: "manager",
  assistant: "manager",
  workbench: "analytics",
  embedded: "analytics",
  strategy: "analytics",
  data: "data",
  index: "index",
  contract: "contract",
  evaluation: "evaluation",
};

const brandScss = readFileSync(resolve(process.cwd(), "src/styles/core/_brand.scss"), "utf8");

describe("AI 智能体注册表", () => {
  it("固定八种 Agent 身份与后端标识", () => {
    expect(Object.keys(AGENT_BRANDS).sort()).toEqual([...IDENTITIES].sort());
    for (const agent of IDENTITIES) {
      expect(AGENT_BRANDS[agent].name.trim().length).toBeGreaterThan(0);
      expect(AGENT_BRANDS[agent].done.trim().length).toBeGreaterThan(0);
    }
  });

  it("覆盖全部入口场景，且入口只声明归属 Agent", () => {
    expect(Object.keys(AGENT_SCENES).sort()).toEqual([...SCENES].sort());
    for (const scene of SCENES) {
      const meta = sceneMeta(scene);
      expect(meta.label.startsWith("AI ")).toBe(true);
      expect(meta.panelTitle).toContain(" · ");
      expect(meta.panelTitle.startsWith(AGENT_BRANDS[meta.agent].name)).toBe(true);
      expect(meta.agent).toBe(SCENE_AGENTS[scene]);
      expect(meta.hint.trim().length).toBeGreaterThan(0);
    }
  });

  it("八种身份各有一组专属 Token，主色与规范一致", () => {
    for (const agent of IDENTITIES) {
      for (const suffix of ["deep", "mid", "light"]) {
        expect(brandScss).toContain(`--ai-agent-${agent}-${suffix}:`);
      }
      expect(brandScss).toContain(`--ai-agent-${agent}-deep: ${COLORS[agent]};`);
    }
  });

  it("强调色按 Agent 身份生成，同一智能体在不同入口保持同色", () => {
    const accentByAgent = new Map<AgentIdentity, string>();
    for (const scene of SCENES) {
      const { agent } = sceneMeta(scene);
      const style = sceneAccentStyle(scene);
      expect(style["--agent-scene-accent"]).toBe(`var(--ai-agent-${agent}-deep)`);
      expect(style["--agent-scene-accent-mid"]).toBe(`var(--ai-agent-${agent}-mid)`);
      expect(style["--agent-scene-accent-soft"]).toBe(`var(--ai-agent-${agent}-light)`);
      const signature = JSON.stringify(style);
      const existing = accentByAgent.get(agent);
      if (existing) expect(signature).toBe(existing);
      else accentByAgent.set(agent, signature);
    }
  });

  it("每种身份都有专属完成文案", () => {
    for (const agent of IDENTITIES) {
      expect(AGENT_BRANDS[agent].done.trim().length).toBeGreaterThan(0);
      expect(AGENT_BRANDS[agent].done).not.toContain("智能体");
    }
    expect(AGENT_BRANDS.manager.done).toBe("回答完成");
    expect(AGENT_BRANDS.analytics.done).toBe("分析完成");
    expect(AGENT_BRANDS.evaluation.done).toBe("评价完成");
  });

  it("未知场景回落到悬浮入口，不会渲染出无配色头像", () => {
    expect(sceneMeta("unknown" as AgentScene)).toBe(AGENT_SCENES.floating);
  });
});
