import type { SopDocumentInfo, SopForecastCheck, SopSpuInfo } from "@/api/module_sop/types";
import { $t } from "@/locales";

type ValidationLike = Pick<SopForecastCheck, "level" | "evaluable">;

export function formatOptional(value: unknown, unit = ""): string {
  if (value === null || value === undefined || value === "") return "—";
  return `${String(value)}${unit}`;
}

export function formatSpuLabel(spu: Pick<SopSpuInfo, "spu_code" | "spu_name">): string {
  const code = spu.spu_code.trim();
  const name = spu.spu_name.trim();
  if (!name || name.toLocaleLowerCase() === code.toLocaleLowerCase()) return code;
  return `${code} · ${name}`;
}

export function buildKnowledgeMetrics(documents: SopDocumentInfo[] = []) {
  const chunkCount = documents.reduce(
    (sum, document) => sum + (Number(document.chunk_count) || 0),
    0
  );
  return {
    documentCount: documents.length,
    chunkCount,
    indexStatus: documents.length ? $t("shared.sop.indexReady") : $t("shared.sop.noDocuments"),
  };
}

export function buildForecastValidationSummary(checks: ValidationLike[] = []) {
  return {
    total: checks.length,
    evaluable: checks.filter((item) => item.evaluable !== false).length,
    normal: checks.filter((item) => item.level === "low").length,
    warning: checks.filter((item) => item.level === "medium").length,
    critical: checks.filter((item) => item.level === "high").length,
    notEvaluable: checks.filter((item) => item.evaluable === false).length,
  };
}

export function buildSourceContext({
  spu,
  region,
  asOfDate,
}: {
  spu?: string;
  region?: string;
  asOfDate?: string;
}): string {
  return [
    `${$t("shared.sop.spuLabel")}${spu || "—"}`,
    `${$t("shared.sop.regionLabel")}${region || $t("shared.sop.allRegions")}`,
    $t("shared.sop.sourceLabel"),
    `${$t("shared.sop.asOfLabel")}${asOfDate || "—"}`,
  ].join(" · ");
}

export function buildForecastValidationRows(checks: SopForecastCheck[] = []) {
  return checks.map((check) => ({
    month: String(check.forecast_month || "").slice(0, 7) || "—",
    scope: `${check.region || $t("shared.sop.allRegions")} / ${check.channel || $t("shared.sop.allChannels")}`,
    forecastQty: check.forecast_qty,
    baselineQty: check.baseline_qty,
    deviationRatio: check.deviation_ratio,
    evaluable: check.evaluable !== false,
    level: check.level,
    ruleVersion: check.rule_version || "—",
    findingText:
      (check.findings || [])
        .map((item) => item.message)
        .filter(Boolean)
        .join("；") || $t("shared.sop.noRuleHit"),
  }));
}

export function getFilePresentation(filename = "") {
  const extension = filename.split(".").pop()?.toUpperCase() || "FILE";
  if (extension === "PDF") return { icon: "document", tone: "danger", extension };
  if (["DOC", "DOCX"].includes(extension)) return { icon: "document", tone: "primary", extension };
  if (["XLS", "XLSX"].includes(extension)) return { icon: "tickets", tone: "success", extension };
  if (["MD", "TXT"].includes(extension)) return { icon: "document", tone: "info", extension };
  if (["PNG", "JPG", "JPEG", "WEBP"].includes(extension))
    return { icon: "picture", tone: "warning", extension };
  return { icon: "document", tone: "info", extension };
}
