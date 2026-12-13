import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

import type { AgentScene } from "../context";
import { AGENT_BRANDS, AGENT_SCENES, sceneAccentStyle, sceneMeta } from "../scenes";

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

const brandScss = readFileSync(resolve(process.cwd(), "src/styles/core/_brand.scss"), "utf8");

describe("AI 智能体注册表", () => {
  it("covers exactly the AgentScene entries", () => {
    expect(Object.keys(AGENT_SCENES).sort()).toEqual([...SCENES].sort());
  });

  it("每个入口都有外部名称、内部标题与归属智能体", () => {
    for (const scene of SCENES) {
      const meta = sceneMeta(scene);
      expect(meta.label.startsWith("AI ")).toBe(true);
      expect(meta.panelTitle).toContain(" · ");
      expect(meta.panelTitle.startsWith(AGENT_BRANDS[meta.agent].name)).toBe(true);
      expect(meta.avatar).toBe(scene);
      expect(meta.hint.trim().length).toBeGreaterThan(0);
    }
  });

  it("同一智能体的入口强调色一致，且 Token 在 _brand.scss 中有定义", () => {
    const accentByAgent = new Map<string, string>();
    for (const scene of SCENES) {
      const meta = sceneMeta(scene);
      expect(meta.accent).toMatch(/^--ai-avatar-[a-z]+$/);
      for (const suffix of ["deep", "mid", "light"]) {
        expect(brandScss).toContain(`${meta.accent}-${suffix}:`);
      }
      for (const value of Object.values(sceneAccentStyle(scene))) {
        expect(value).toMatch(/^var\(--ai-avatar-[a-z]+-(deep|mid|light)\)$/);
      }
      // 全局悬浮入口按产品约定保留独立橙色样式，不与问答页强制同色。
      if (scene === "floating") continue;
      const existing = accentByAgent.get(meta.agent);
      if (existing) expect(meta.accent).toBe(existing);
      else accentByAgent.set(meta.agent, meta.accent);
    }
  });

  it("每个入口都有默认完成文案，且不绑定执行智能体", () => {
    const labels = new Set<string>();
    for (const scene of SCENES) {
      const meta = sceneMeta(scene);
      expect(meta.doneLabel.trim().length).toBeGreaterThan(0);
      expect(meta.doneLabel).not.toContain("智能体");
      labels.add(meta.doneLabel);
    }
    // 至少区分「回答 / 分析 / 洞察」三类入口语义
    expect(labels.has("回答完成")).toBe(true);
    expect(labels.has("分析完成")).toBe(true);
    expect(labels.has("洞察完成")).toBe(true);
  });

  it("未知场景回落到悬浮入口，不会渲染出无配色头像", () => {
    expect(sceneMeta("unknown" as AgentScene)).toBe(AGENT_SCENES.floating);
  });
});
