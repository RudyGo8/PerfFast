import * as XLSX from "xlsx";
import { describe, expect, it } from "vitest";
import { IMPORT_SHEETS, buildTemplate, parseWorkbook } from "../import-workbook";

/** 模板三个页签各追加一行，并真实写入再读回（与用户上传走同一条解析链路） */
function uploaded(rename?: Record<string, string>): XLSX.WorkBook {
  const workbook = buildTemplate();
  const append = (sheet: string, row: (string | number)[]) => {
    const worksheet = workbook.Sheets[sheet]!;
    if (rename?.[sheet]) {
      const header = XLSX.utils.sheet_to_json<string[]>(worksheet, { header: 1 })[0]!;
      XLSX.utils.sheet_add_aoa(
        worksheet,
        [header.map((item) => (item === rename[sheet] ? `${rename[sheet]}（改）` : item))],
        { origin: "A1" }
      );
    }
    XLSX.utils.sheet_add_aoa(worksheet, [row], { origin: -1 });
    // 模板尾部留一行空行，解析时应跳过
    XLSX.utils.sheet_add_aoa(worksheet, [[]], { origin: -1 });
  };
  append("公司战略", ["S-26-09", "新战略", "于锋", 2026, "概述"]);
  append("一级策略", ["L1-26-09", "新一级", "S-26-09", "于锋", "年度", "Q1", "Q2", "Q3", "Q4"]);
  append("二级策略", [
    "L2-26-09",
    "STR-2601",
    "新二级",
    "L1-26-09",
    "销售中心、研发中心",
    "年度",
    "Q1",
    "Q2",
    "Q3",
    "Q4",
  ]);
  return XLSX.read(XLSX.write(workbook, { type: "buffer", bookType: "xlsx" }), {
    type: "buffer",
  });
}

describe("导入模板", () => {
  it("三个页签的表头与三张主表一一对应", () => {
    const workbook = buildTemplate();
    expect(workbook.SheetNames).toEqual(["公司战略", "一级策略", "二级策略"]);
    expect(Object.keys(workbook.Sheets["公司战略"]!)).toEqual(
      expect.arrayContaining(["A1", "B1", "C1", "D1", "E1"])
    );
    expect(IMPORT_SHEETS.map((sheet) => sheet.columns.map((column) => column.header))).toEqual([
      ["战略编号", "公司战略名称", "主将", "年度", "战略概述"],
      [
        "一级策略编号",
        "一级策略名称",
        "所属战略编号",
        "主将",
        "年度目标",
        "Q1目标",
        "Q2目标",
        "Q3目标",
        "Q4目标",
      ],
      [
        "二级策略编号",
        "指标编号",
        "二级策略名称",
        "上级一级策略编号",
        "承接部门",
        "年度目标",
        "Q1目标",
        "Q2目标",
        "Q3目标",
        "Q4目标",
      ],
    ]);
  });
});

describe("上传解析", () => {
  it("按模板表头解析三张表，行号按 Excel 实际行号，尾部空行跳过", () => {
    const errors = new Map<string, string>();
    const payload = parseWorkbook(uploaded(), 2026, "年度无效", errors);
    expect(errors.size).toBe(0);
    expect(payload.year).toBe(2026);
    expect(payload.strategies).toEqual([
      {
        row: 2,
        code: "S-26-09",
        name: "新战略",
        leader_name: "于锋",
        year: 2026,
        overview: "概述",
      },
    ]);
    expect(payload.level1).toEqual([
      {
        row: 2,
        code: "L1-26-09",
        name: "新一级",
        strategy_code: "S-26-09",
        owner_name: "于锋",
        annual_target: "年度",
        q1_target: "Q1",
        q2_target: "Q2",
        q3_target: "Q3",
        q4_target: "Q4",
      },
    ]);
    expect(payload.level2[0]).toMatchObject({
      row: 2,
      code: "L2-26-09",
      indicator_code: "STR-2601",
      level1_code: "L1-26-09",
      dept_names: ["销售中心", "研发中心"],
      q2_target: "Q2",
    });
  });

  it("表头被改名时按别名匹配", () => {
    const payload = parseWorkbook(
      uploaded({ 一级策略: "所属战略编号" }),
      2026,
      "年度无效",
      new Map()
    );
    expect(payload.level1[0]!.strategy_code).toBe("S-26-09");
  });

  it("年度不是四位数字时记为行级问题，且不写入入参", () => {
    const workbook = buildTemplate();
    XLSX.utils.sheet_add_aoa(
      workbook.Sheets["公司战略"]!,
      [["S-26-09", "新战略", "于锋", "2026年"]],
      {
        origin: -1,
      }
    );
    const errors = new Map<string, string>();
    const payload = parseWorkbook(workbook, 2026, "年度无效", errors);
    expect(errors.get("strategy:2")).toBe("年度无效");
    expect(payload.strategies[0]!.year).toBeNull();
  });

  it("缺少页签时不报错，只返回已有数据", () => {
    const workbook = XLSX.utils.book_new();
    XLSX.utils.book_append_sheet(
      workbook,
      XLSX.utils.aoa_to_sheet([
        ["战略编号", "公司战略名称", "主将", "年度", "战略概述"],
        ["S-26-09", "新战略", "于锋", "", ""],
      ]),
      "Sheet1_公司战略"
    );
    const payload = parseWorkbook(workbook, 2026, "年度无效", new Map());
    expect(payload.strategies).toHaveLength(1);
    expect(payload.level1).toEqual([]);
    expect(payload.level2).toEqual([]);
  });
});
