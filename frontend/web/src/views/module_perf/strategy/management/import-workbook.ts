/**
 * 年度策略导入的模板与解析（纯函数）：三个页签的表头定义、模板生成、上传文件 → 导入入参。
 *
 * 表头先精确匹配，被改名时再按别名模糊匹配；行号按 Excel 实际行号（含表头）计，
 * 整行为空的行视为模板尾部空行跳过。业务校验（外键、人员、部门、指标）由后端 `/import/check` 完成。
 */
import * as XLSX from "xlsx";
import type {
  StrategyImportL1Row,
  StrategyImportL2Row,
  StrategyImportPayload,
  StrategyImportSheet,
  StrategyImportStrategyRow,
} from "@/api/module_perf/strategy";

export interface SheetColumn {
  header: string;
  field: string;
  /** 表头被改名时的模糊匹配词 */
  aliases?: string[];
}

export interface SheetDef {
  key: StrategyImportSheet;
  /** 页签名（模板页签名与匹配词相同） */
  name: string;
  columns: SheetColumn[];
}

/** 前端解析阶段发现的行级问题，key = `页签:行号` */
export type ImportParseErrors = Map<string, string>;

const QUARTERS = ["Q1", "Q2", "Q3", "Q4"];

const targetColumns = (): SheetColumn[] => [
  { header: "年度目标", field: "annual_target" },
  ...QUARTERS.map((quarter) => ({
    header: `${quarter}目标`,
    field: `${quarter.toLowerCase()}_target`,
  })),
];

export const IMPORT_SHEETS: SheetDef[] = [
  {
    key: "strategy",
    name: "公司战略",
    columns: [
      { header: "战略编号", field: "code" },
      { header: "公司战略名称", field: "name" },
      { header: "主将", field: "leader_name" },
      { header: "年度", field: "year" },
      { header: "战略概述", field: "overview" },
    ],
  },
  {
    key: "level1",
    name: "一级策略",
    columns: [
      { header: "一级策略编号", field: "code" },
      { header: "一级策略名称", field: "name" },
      { header: "所属战略编号", field: "strategy_code", aliases: ["所属战略"] },
      { header: "主将", field: "owner_name" },
      ...targetColumns(),
    ],
  },
  {
    key: "level2",
    name: "二级策略",
    columns: [
      { header: "二级策略编号", field: "code" },
      { header: "指标编号", field: "indicator_code" },
      { header: "二级策略名称", field: "name" },
      { header: "上级一级策略编号", field: "level1_code", aliases: ["上级一级策略"] },
      { header: "承接部门", field: "dept_names" },
      ...targetColumns(),
    ],
  },
];

/** 标准三 Sheet 模板：只有表头，页签与页面三张主表一一对应 */
export function buildTemplate(): XLSX.WorkBook {
  const workbook = XLSX.utils.book_new();
  for (const sheet of IMPORT_SHEETS) {
    const worksheet = XLSX.utils.aoa_to_sheet([sheet.columns.map((column) => column.header)]);
    worksheet["!cols"] = sheet.columns.map((column) => ({
      wch: column.field.endsWith("_target") || column.field === "name" ? 32 : 16,
    }));
    XLSX.utils.book_append_sheet(workbook, worksheet, sheet.name);
  }
  return workbook;
}

function pick(raw: Record<string, unknown>, column: SheetColumn): string {
  const entries = Object.entries(raw).map(
    ([header, value]) => [header.trim(), String(value ?? "").trim()] as const
  );
  const exact = entries.find(([header]) => header === column.header);
  if (exact) return exact[1];
  const alias = entries.find(([header]) =>
    (column.aliases ?? [column.header]).some((item) => header.includes(item))
  );
  return alias?.[1] ?? "";
}

/** 三个页签 → 导入入参；`errors` 收集解析阶段发现的行级问题（与后端校验结果合并展示） */
export function parseWorkbook(
  workbook: XLSX.WorkBook,
  year: number,
  invalidYearMessage: string,
  errors: ImportParseErrors
): StrategyImportPayload {
  const result: StrategyImportPayload = { year, strategies: [], level1: [], level2: [] };
  for (const sheet of IMPORT_SHEETS) {
    const sheetName = workbook.SheetNames.find((name) => name.includes(sheet.name));
    const worksheet = sheetName ? workbook.Sheets[sheetName] : undefined;
    if (!worksheet) continue;
    const rawRows = XLSX.utils.sheet_to_json<Record<string, unknown>>(worksheet, { defval: "" });
    rawRows.forEach((raw, index) => {
      const row = index + 2;
      const values: Record<string, string | undefined> = Object.fromEntries(
        sheet.columns.map((column) => [column.field, pick(raw, column)])
      );
      if (Object.values(values).every((value) => !value)) return;
      const yearValue = Number(values.year);
      const validYear = values.year && Number.isInteger(yearValue) ? yearValue : null;
      if (values.year && validYear == null) errors.set(`${sheet.key}:${row}`, invalidYearMessage);
      if (sheet.key === "strategy") {
        result.strategies.push({
          row,
          code: values.code,
          name: values.name,
          leader_name: values.leader_name,
          year: validYear,
          overview: values.overview,
        } satisfies StrategyImportStrategyRow);
      } else if (sheet.key === "level1") {
        result.level1.push({
          row,
          code: values.code,
          name: values.name,
          strategy_code: values.strategy_code,
          owner_name: values.owner_name,
          annual_target: values.annual_target,
          q1_target: values.q1_target,
          q2_target: values.q2_target,
          q3_target: values.q3_target,
          q4_target: values.q4_target,
        } satisfies StrategyImportL1Row);
      } else {
        result.level2.push({
          row,
          code: values.code,
          indicator_code: values.indicator_code,
          name: values.name,
          level1_code: values.level1_code,
          dept_names: (values.dept_names ?? "")
            .split(/[、,，;；\n]/)
            .map((item) => item.trim())
            .filter(Boolean),
          annual_target: values.annual_target,
          q1_target: values.q1_target,
          q2_target: values.q2_target,
          q3_target: values.q3_target,
          q4_target: values.q4_target,
        } satisfies StrategyImportL2Row);
      }
    });
  }
  return result;
}
