import { useI18n } from "vue-i18n";

const copy = {
  title: ["战略地图", "Strategy map"],
  subtitle: ["从公司战略到执行落地的全景视图", "From company strategy to execution"],
  theme: ["战略主题", "Strategy theme"],
  supervisor: ["分管领导", "Executive sponsor"],
  version: ["版本", "Version"],
  company: ["公司战略", "Company strategy"],
  companyName: ["青岛迈金智能科技股份有限公司", "Qingdao Magene Intelligence Technology Co., Ltd."],
  year: ["年度", "Year"],
  quarter: ["季度", "Quarter"],
  viewport: ["地图视图", "Map viewport"],
  fit: ["全局视图", "Fit map"],
  focus: ["聚焦当前", "Focus selection"],
  expandAll: ["展开全部", "Expand all"],
  collapseAll: ["收起全部", "Collapse all"],
  layout: ["自动布局", "Auto layout"],
  minimap: ["缩略导航", "Minimap"],
  fullscreen: ["全屏", "Full screen"],
  exitFullscreen: ["退出全屏", "Exit full screen"],
  fullscreenUnavailable: ["当前环境无法全屏展示", "Full screen is unavailable"],
  legend: ["图例", "Legend"],
  normal: ["正常", "Normal"],
  atRisk: ["进度风险", "Progress risk"],
  severe: ["严重风险", "Severe risk"],
  missing: ["未填报", "Not reported"],
  unavailable: ["暂无可见季度跟踪", "No visible quarterly record"],
  notAvailable: ["暂无数据", "No data"],
  noResults: ["没有符合条件的战略或策略", "No matching strategies"],
  close: ["关闭详情", "Close details"],
  resize: ["调整详情宽度", "Resize details panel"],
  basic: ["基本信息", "Overview"],
  annual: ["年度目标", "Annual target"],
  targets: ["季度目标", "Quarterly targets"],
  execution: ["执行进展", "Execution"],
  overall: ["整体进度", "Overall progress"],
  overallRisk: ["整体风险", "Overall risk"],
  inQuarter: ["所选季度跟踪", "Selected quarter"],
  quarterRisk: ["季度风险", "Quarterly risk"],
  leader: ["战略主将", "Strategy lead"],
  progress: ["进度", "Progress"],
  noTracking: ["未跟踪", "Not tracked"],
  trackingError: ["季度跟踪加载失败", "Quarterly tracking could not be loaded"],
} as const;

export function useMapCopy() {
  const { t, locale } = useI18n();
  const label = (key: keyof typeof copy) => copy[key][locale.value.startsWith("zh") ? 0 : 1];
  const mapLabel = (key: string, params: Record<string, string | number> = {}) =>
    t(`module_perf.strategy.map.${key}`, params);
  const levelLabel = (level: string) => t(`module_perf.strategy.level.${level}`);
  const quarterLabel = (quarter: string) => t(`module_perf.strategy.tracking.${quarter}`);
  return { t, label, mapLabel, levelLabel, quarterLabel };
}
