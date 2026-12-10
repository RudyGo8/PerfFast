"""档案资料解析结果：指标候选、目标值与职责片段。

解析本身复用制度知识库的通用管线（``ai.knowledge.parser``），指标候选与目标值复用合约
文档的抽取规则（同一业务域内复用，不复制正则）。这里只补档案特有的三件事：
把结果整理成前端可采纳的候选项、标出需人工确认的部分、给出提取方式。
"""

from __future__ import annotations

import re

from app.modules.ai.knowledge.parser import ParsedDocument
from app.modules.perf.contract_ai.document import extract_items
from app.modules.perf.contract_ai.schema import ContractDocumentSection, ContractDocumentTable

# 职责类内容的判定词：命中即作为「业务职责」候选，仍需人工确认。
DUTY_HINTS = ("职责", "负责", "分工", "主管", "承办", "流程", "归口")
MAX_DUTIES = 10
MAX_SNIPPET = 300


def _sections(parsed: ParsedDocument) -> list[ContractDocumentSection]:
    return [
        ContractDocumentSection(title=item.title, level=item.level, text=item.text, location=item.location)
        for item in parsed.sections
    ]


def _tables(parsed: ParsedDocument) -> list[ContractDocumentTable]:
    return [ContractDocumentTable(name=item.name, location=item.location, rows=item.rows) for item in parsed.tables]


def _duties(sections: list[ContractDocumentSection]) -> list[dict]:
    """按段落抽取职责片段；标题命中或句内出现职责词都算候选，不做语义改写。"""
    duties: list[dict] = []
    for section in sections:
        title_hit = any(word in section.title for word in DUTY_HINTS)
        for line in section.text.splitlines():
            text = line.strip()
            if not text:
                continue
            matched = [word for word in DUTY_HINTS if word in text]
            if not matched and not title_hit:
                continue
            duties.append(
                {
                    "text": re.sub(r"\s+", " ", text)[:MAX_SNIPPET],
                    "location": section.location,
                    "matched": sorted(set(matched)) or ["标题"],
                    "confidence": 0.8 if matched else 0.6,
                }
            )
            if len(duties) >= MAX_DUTIES:
                return duties
    return duties


def extract_from_document(parsed: ParsedDocument) -> dict:
    """统一解析产物 → 档案候选项；不写任何业务表，采纳由人工在前端确认。"""
    sections = _sections(parsed)
    tables = _tables(parsed)
    items, warnings = extract_items(sections, tables)
    candidates = [
        {
            "name": item.index_name,
            "definition": item.definition,
            "formula": item.formula,
            "target": item.annual_target,
            "weight": item.weight,
            "index_type": item.index_type,
            "measure_dimension": item.measure_dimension,
            "dept_name": item.dept_name,
            "period_code": item.period_code,
            "location": item.location,
            "source_text": item.source_text,
            "kind": item.kind,
            "confidence": item.confidence,
        }
        for item in items
    ]
    pending = [
        {"reason": "置信度偏低，需人工核对", **candidate}
        for candidate in candidates
        if candidate["confidence"] < 0.7 or candidate["kind"] in {"unrecognized", "inferred"}
    ]
    if not candidates:
        pending.append({"reason": "未识别到指标字段，可手工补充或改用结构化文档"})
    return {
        "method": parsed.parser or parsed.file_type,
        "candidates": candidates,
        "targets": [item for item in candidates if item["target"]],
        "duties": _duties(sections),
        "pending": pending,
        "warnings": [*parsed.warnings, *warnings],
        "elapsed_ms": parsed.elapsed_ms,
    }
