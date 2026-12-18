import type { AgentArtifact, AgentEvidenceItem } from "@/api/module_ai/agent";
const TREND_QUESTION =
  /趋势|变化|走势|环比|同比|对比|分布|trend|change|growth|distribution|compare/i;
const RISK_QUESTION = /风险|异常|问题|缺口|校验|失败|risk|issue|anomal|gap|fail/i;

/** 洞察对话按问题裁掉无关产物：图表只在问趋势时出现，风险卡片只在问风险时出现，同类只留一张。 */
function pickArtifacts(list: AgentArtifact[], question: string): AgentArtifact[] {
  const picks: AgentArtifact[] = [];
  const seen = new Set<string>();
  for (const artifact of list) {
    if (artifact.type === "line_chart" || artifact.type === "bar_chart") {
      if (!TREND_QUESTION.test(question) || seen.has("chart")) continue;
      seen.add("chart");
    } else if (artifact.type === "checklist") {
      if (!RISK_QUESTION.test(question)) continue;
      const key = `checklist:${artifact.title}`;
      if (seen.has(key)) continue;
      seen.add(key);
    } else if (artifact.type === "metric_cards" || artifact.type === "table") {
      if (seen.has(artifact.type)) continue;
      seen.add(artifact.type);
    }
    picks.push(artifact);
    if (picks.length >= 4) break;
  }
  return picks;
}

function meaningful({ type, data }: AgentArtifact) {
  switch (type) {
    case "table":
      return (
        data.columns?.length &&
        data.rows?.some((row: Record<string, unknown>) =>
          Object.values(row).some((value) => value != null && String(value).trim())
        )
      );
    case "line_chart":
    case "bar_chart":
      return (
        data.categories?.length &&
        data.series?.some((s: { values: number[] }) => s.values.some(Number.isFinite))
      );
    case "navigation":
    case "metric_cards":
    case "checklist":
    case "evidence_list":
      return data.items?.length;
    case "brief":
      return data.sections?.length;
    default:
      return true;
  }
}

export function availableArtifacts(artifacts: AgentArtifact[], pending?: boolean) {
  return artifacts.filter((a) => (!pending || a.status === "verified") && meaningful(a));
}
export function selectArtifacts(available: AgentArtifact[], focus?: boolean, question = "") {
  const list = available.filter((a) => a.type !== "evidence_list");
  return focus ? pickArtifacts(list, question) : list;
}
export function metricRows(items: AgentEvidenceItem[]) {
  const seen = new Set<string>();
  return (
    items
      // 只有已核验事实能进指标卡；部分核验、冲突与证据不足仍可在明细表查看。
      .filter((item) => item.verification_status === "verified" && !item.conflicting && item.metric)
      .filter((item) => {
        const key = `${item.metric}|${item.subject}|${item.period}|${item.unit}`;
        if (seen.has(key)) return false;
        seen.add(key);
        return true;
      })
      .slice(0, 8)
  );
}
