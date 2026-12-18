import type { AgentChatMessage } from "@stores";
import { availableArtifacts, selectArtifacts, metricRows } from "./resultSelection";

type Answer = Pick<
  AgentChatMessage,
  "content" | "artifacts" | "pending" | "question" | "verification" | "evidence"
>;
type Fact = {
  label?: string;
  metric?: string;
  subject?: string;
  period?: string;
  value?: string;
  unit?: string;
  status?: string;
};

const compact = (text: string) => text.replace(/[\s*｜|]/g, "").replace(/(\d),(?=\d{3}\b)/g, "$1");

// 与结果区使用同一套筛选规则，折叠的证据、未展示的行不能替代正文。
export function answerText(message: Answer, focus?: boolean): string {
  const { content, pending, question, verification, evidence } = message;
  if (!content) return "";
  if (
    !message.artifacts?.length &&
    !verification?.length &&
    !evidence?.length &&
    !content.includes("已核验") &&
    !/verified facts/i.test(content)
  )
    return content;
  const artifacts = selectArtifacts(
    availableArtifacts(message.artifacts ?? [], pending),
    focus,
    question
  );
  const rows: Fact[] = artifacts.length
    ? artifacts.flatMap((a) =>
        a.type === "metric_cards" ? a.data.items : a.type === "table" ? a.data.rows : []
      )
    : metricRows(verification?.length ? verification : (evidence ?? []));
  const facts = new Set<string>();
  for (const row of rows) {
    const label = row.metric || row.label;
    if (!label || row.value == null || (row.status && row.status !== "verified")) continue;
    const value = compact(String(row.value) + (row.unit || ""));
    const scope = (row.subject || "") + (row.period || "");
    for (const prefix of [label, scope + label]) {
      facts.add(compact(prefix) + ":" + value);
      facts.add(compact(prefix) + value);
    }
    if (
      String(row.value) === "0" &&
      /^(?:my )?(?:total )?(?:pending tasks|to-dos|pending items)$/i.test(label)
    ) {
      const name = label.replace(/^(?:my )?(?:total )?/i, "").toLowerCase();
      facts.add(compact("no " + name));
    }
    if (String(row.value) === "0" && /总数$/.test(label)) {
      const name = label.replace(/^我的/, "").replace(/总数$/, "");
      facts.add("没有" + name);
      facts.add("没有" + name + "事项");
    }
  }

  // 只消去完整匹配的事实短句，保留同一行中的风险、建议和异常说明。
  let fenced = false;
  return content
    .split("\n")
    .map((line) => {
      if (/^\s*(?:```|~~~)/.test(line)) fenced = !fenced;
      if (fenced || !line.trim()) return line;
      if (/^\s*(?:#{1,6}\s*)?\**(?:已核验的?事实(?:如下)?|verified facts)[：:*\s]*$/i.test(line))
        return null;
      if (!facts.size) return line;
      // EvidenceBook 的来源括号内含分号，只对比业务事实。
      const plain = line.replace(/（依据 [^）]*?；来源批次 [^）]*?；来源时点 [^）]*）/g, "");
      const parts = plain
        .replace(/ \(Evidence [^()]*?; batch [^()]*?; as of [^()]*?\)/g, "")
        .split(/(?<=[；。，;])|(?<=\.)(?=\s)/);
      const kept = parts.filter((part) => {
        let text = part.replace(/^\s*(?:[-*+]\s+|\d+[.)、]\s*)?/, "").trim();
        const periodEn = text.match(/^(?:this|last) (?:month|quarter|year)\b/i)?.[0];
        if (periodEn && question?.toLowerCase().includes(periodEn.toLowerCase())) {
          text = text.slice(periodEn.length).replace(/^[,:\s]+/, "");
        }
        const key = compact(
          text.replace(
            /^(?:you have |there are )?(no (?:pending tasks|to-dos|pending items))[.;]?$/i,
            (_, name: string) => name.toLowerCase()
          )
        )
          .replace(/^(?:你当前|当前)(?=没有)/, "")
          .replace(/[；。，.;]$/, "")
          .replace(/[：为是=](?=[+-]?\d)/, ":");
        if (facts.has(key)) return false;
        // 问题中的相对时间可能被模型原样带回，卡片仍保留实际期间。
        const period = key.match(/^(本月|本季度|本年|今年|上月|上季度)/)?.[0];
        return !period || !question?.includes(period) || !facts.has(key.slice(period.length));
      });
      if (kept.length === parts.length) return line;
      return (
        kept
          .join("")
          .replace(/^根据已核验证据，/, "")
          .trim() || null
      );
    })
    .filter((line) => line !== null)
    .join("\n")
    .trim();
}
