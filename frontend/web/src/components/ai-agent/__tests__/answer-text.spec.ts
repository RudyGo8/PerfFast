import { describe, expect, it } from "vitest";
import type { AgentArtifact } from "@/api/module_ai/agent";
import { answerText } from "../answerText";

const row = { label: "销售额", subject: "华东", period: "2026-11", value: "1200", unit: "万元" };
const cards: AgentArtifact = {
  artifact_id: "m",
  type: "metric_cards",
  title: "数据结果",
  status: "verified",
  data: { items: [row] },
};
const render = (content: string) => answerText({ content, artifacts: [cards] });

describe("公共回答正文", () => {
  it("纯查询与快速路径只显示卡片", () => {
    expect(render("根据已核验证据，销售额为 1,200 万元。")).toBe("");
    expect(render("华东｜2026-11｜销售额：1200 万元。")).toBe("");
    expect(render("**销售额**：1200万元；销售额为1200万元。")).toBe("");
  });
  it("降级回答去除来源模板，保留每一条异常提示", () => {
    const warning =
      "部分数据暂未获取，无法核实完整结果。\n当前账号无权查看所请求的部分数据。\n必要说明：数据不完整";
    expect(
      render(
        "已核验的事实：\n- 华东｜2026-11｜销售额：1200 万元（依据 e1；来源批次 b1；来源时点 2026-12-01）\n" +
          warning
      )
    ).toBe(warning);
    expect(render("现有证据不足以展示可核验的事实。")).toBe("现有证据不足以展示可核验的事实。");
  });
  it("只去除独立的重复事实，保留不同范围、结论及建议", () => {
    expect(render("销售额为1200万元，低于目标。建议复核。")).toBe("低于目标。建议复核。");
    expect(render("华南｜2026-11｜销售额：1200 万元。")).toContain("华南");
    expect(render("销售额为1200万元时仍有风险。")).toContain("仍有风险");
  });
  it("按实际展示的行去重，保留隐藏和未核验的事实", () => {
    const content = "销售额：1200万元。";
    expect(
      answerText({ content, artifacts: [{ ...cards, status: "partial" }], pending: true })
    ).toBe(content);
    expect(
      answerText({
        content,
        evidence: [{ ...row, metric: row.label, verification_status: "verified" }],
      })
    ).toBe("");
    expect(
      answerText({
        content,
        evidence: [{ ...row, metric: row.label, verification_status: "insufficient" }],
      })
    ).toBe(content);
    expect(answerText({ content: "已核验的事实：\n" + content })).toBe(content);
  });
  it("零值摘要可由卡片表达，异常空数据提示仍保留", () => {
    const artifacts = [
      { ...cards, data: { items: [{ label: "我的申请总数", value: "0", unit: "条" }] } },
    ];
    expect(answerText({ content: "你当前没有申请事项。", artifacts })).toBe("");
    expect(answerText({ content: "当前没有权限查看申请事项。", artifacts })).toContain("权限");
  });
});

describe("English verified facts", () => {
  const renderEnglish = (content: string, label = "Sales", value = "1200") =>
    answerText({
      content,
      question: "Sales this quarter?",
      artifacts: [
        { ...cards, type: "metric_cards", data: { items: [{ ...row, label, value, unit: "" }] } },
      ],
    });
  it("keeps risks, decimal values and unrelated periods", () => {
    expect(renderEnglish("Verified facts:\nThis quarter, Sales: 1,200. Risk: 0.5%.")).toBe(
      "Risk: 0.5%."
    );
    expect(renderEnglish("Last quarter, Sales: 1200.")).toBe("Last quarter, Sales: 1200.");
    expect(
      renderEnglish("- 华东 | 2026-11 | Sales: 1200 (Evidence e1; batch b; as of today)")
    ).toBe("");
  });
  it("only drops verified zero counts", () => {
    expect(renderEnglish("You have no pending tasks.", "Pending tasks", "0")).toBe("");
    expect(renderEnglish("You have no pending tasks.", "Pending tasks", "1")).toBe(
      "You have no pending tasks."
    );
  });
});
