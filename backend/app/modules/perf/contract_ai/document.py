"""合约文档解析：复用通用解析管线（``ai.knowledge.parser``）+ 业务指标抽取。

这里只保留合约专属的两件事：把通用解析结果转成 ``ContractDocumentOut`` 契约，
以及从表格/段落里抽取指标候选。文件类型、大小、压缩炸弹、注入提示等安全边界
与 PDF/DOCX/XLSX 的实际解析都在通用层，制度知识库复用同一套实现。
"""

from __future__ import annotations

import asyncio
import re
from decimal import Decimal, InvalidOperation
from pathlib import Path
from time import perf_counter
from typing import Any

from fastapi import UploadFile

from app.config.setting import settings
from app.modules.ai.knowledge.parser import (
    DocumentError,
)
from app.modules.ai.knowledge.parser import (
    detect_file_type as detect_generic_file_type,
)
from app.modules.ai.knowledge.parser import (
    parse_document as parse_generic_document,
)
from app.modules.ai.knowledge.parser import (
    save_upload as save_generic_upload,
)

from .schema import (
    ContractDocumentOut,
    ContractDocumentSection,
    ContractDocumentTable,
    ContractExtractedItem,
)

# 合约只接受这三种：Markdown/纯文本是制度知识库的输入，不进入指标抽取。
CONTRACT_TYPES: dict[str, str] = {".pdf": "pdf", ".docx": "docx", ".xlsx": "xlsx"}
MAX_TABLES = 20

# 表格列名 → 业务字段；长词优先，避免「指标」误吞「指标定义」。
_COLUMN_HINTS: tuple[tuple[str, str], ...] = (
    ("年度目标值", "annual_target"),
    ("年度目标", "annual_target"),
    ("目标值", "annual_target"),
    ("考核指标", "index_name"),
    ("指标名称", "index_name"),
    ("指标名", "index_name"),
    ("指标定义", "definition"),
    ("指标口径", "definition"),
    ("衡量维度", "measure_dimension"),
    ("衡量标准", "measure_dimension"),
    ("计算公式", "formula"),
    ("计算方式", "formula"),
    ("指标类型", "index_type"),
    ("指标属性", "attribute"),
    ("责任部门", "dept_name"),
    ("责任单位", "dept_name"),
    ("承接部门", "dept_name"),
    ("考核周期", "period_code"),
    ("权重", "weight"),
    ("公式", "formula"),
    ("定义", "definition"),
    ("口径", "definition"),
)

_FIELD_RE = re.compile(
    r"(指标名称|指标名|指标定义|指标口径|计算公式|计算方式|目标值|年度目标值|年度目标|权重|指标属性|指标类型|责任部门|考核周期)"
    r"\s*[:：]\s*([^\n；;]{1,200})"
)

__all__ = [
    "DocumentError",
    "detect_file_type",
    "extract_items",
    "parse_document",
    "parse_document_async",
    "save_upload",
]


# ==================== 统一解析 ====================


def detect_file_type(filename: str | None, head: bytes) -> tuple[str, str]:
    """合约只接受 PDF/DOCX/XLSX；扩展名与文件头必须一致。"""
    return detect_generic_file_type(filename, head, allowed=CONTRACT_TYPES)


async def save_upload(file: UploadFile) -> dict[str, Any]:
    """流式落盘到 ``upload/contract``，返回文件名/类型/哈希/大小/路径。"""
    return await save_generic_upload(file, subdir="contract", max_mb=settings.CONTRACT_DOC_MAX_MB)


def parse_document(path: str, *, file_name: str = "", file_hash: str = "", file_size: int = 0) -> ContractDocumentOut:
    started = perf_counter()
    parsed = parse_generic_document(
        path, max_pages=settings.CONTRACT_DOC_MAX_PAGES, parser=settings.CONTRACT_DOC_PARSER
    )
    sections = [
        ContractDocumentSection(title=item.title, level=item.level, text=item.text, location=item.location)
        for item in parsed.sections[:200]
    ]
    tables = [ContractDocumentTable(name=item.name, location=item.location, rows=item.rows) for item in parsed.tables]
    items, extraction_warnings = extract_items(sections, tables)
    resolved = Path(path)
    return ContractDocumentOut(
        status="completed",
        file_name=file_name or resolved.name,
        file_type=parsed.file_type,
        file_hash=file_hash,
        file_size=file_size or resolved.stat().st_size,
        parser=parsed.parser,
        sections=sections,
        tables=tables,
        text_preview=parsed.text[:4000],
        items=items,
        warnings=[*parsed.warnings, *extraction_warnings],
        elapsed_ms=int((perf_counter() - started) * 1000),
    )


async def parse_document_async(
    path: str,
    *,
    file_name: str = "",
    file_hash: str = "",
    file_size: int = 0,
) -> ContractDocumentOut:
    """线程池解析 + 超时控制；超时按业务错误返回，不无条件占住请求或 worker。"""
    try:
        return await asyncio.wait_for(
            asyncio.to_thread(
                parse_document,
                path,
                file_name=file_name,
                file_hash=file_hash,
                file_size=file_size,
            ),
            timeout=max(0.1, settings.CONTRACT_DOC_TIMEOUT_SECONDS),
        )
    except TimeoutError as exc:
        raise DocumentError(msg=f"文档解析超过 {settings.CONTRACT_DOC_TIMEOUT_SECONDS:.0f} 秒，请缩小文件或稍后重试") from exc


# ==================== 指标提取 ====================


def _map_header(row: list[str]) -> dict[int, str]:
    mapping: dict[int, str] = {}
    used: set[str] = set()
    for index, cell in enumerate(row):
        text = cell.strip()
        if not text:
            continue
        for hint, field in _COLUMN_HINTS:
            if hint in text and field not in used:
                mapping[index] = field
                used.add(field)
                break
    return mapping


def _normalize_weight(value: str) -> tuple[str, bool]:
    text = value.strip().replace("％", "%").rstrip("%").strip()
    try:
        number = Decimal(text)
    except InvalidOperation:
        return value.strip(), False
    if number != number.to_integral_value():
        return str(number.normalize()), True
    return str(int(number)), True


def _item(**kwargs: Any) -> ContractExtractedItem:
    return ContractExtractedItem(**kwargs)


def _table_items(table: ContractDocumentTable) -> list[ContractExtractedItem]:
    header_index = -1
    mapping: dict[int, str] = {}
    for index, row in enumerate(table.rows[:10]):
        candidate = _map_header(row)
        if "index_name" in candidate.values() and len(candidate) >= 2:
            header_index, mapping = index, candidate
            break
    if header_index < 0:
        if any("权重" in cell or "目标值" in cell for row in table.rows[:5] for cell in row):
            return [
                _item(
                    source_text=" | ".join(table.rows[0])[:500],
                    location=table.location,
                    kind="unrecognized",
                    confidence=0.0,
                )
            ]
        return []
    items: list[ContractExtractedItem] = []
    empty_streak = 0
    for row_number, row in enumerate(table.rows[header_index + 1 :], start=header_index + 2):
        values = {field: row[col].strip() if col < len(row) else "" for col, field in mapping.items()}
        if not any(values.values()):
            empty_streak += 1
            if empty_streak >= 3:
                break
            continue
        empty_streak = 0
        name = values.get("index_name", "")
        if not name:
            continue
        weight, converted = _normalize_weight(values.get("weight", ""))
        items.append(
            _item(
                index_name=name[:500],
                definition=values.get("definition", "")[:5000],
                formula=values.get("formula", "")[:2000],
                annual_target=values.get("annual_target", "")[:200],
                weight=weight[:20],
                attribute=values.get("attribute", "")[:20],
                index_type=values.get("index_type", "")[:50],
                measure_dimension=values.get("measure_dimension", "")[:2000],
                dept_name=values.get("dept_name", "")[:200],
                period_code=values.get("period_code", "")[:20],
                source_text=" | ".join(cell for cell in row if cell)[:1000],
                location=f"{table.location} 第 {row_number} 行",
                kind="converted" if converted else "extracted",
                confidence=0.9 if values.get("annual_target") else 0.7,
            )
        )
    return items


def _paragraph_items(sections: list[ContractDocumentSection]) -> list[ContractExtractedItem]:
    items: list[ContractExtractedItem] = []
    for section in sections:
        if not section.text:
            continue
        current: dict[str, str] = {}
        location = section.location

        def flush(values: dict[str, str], source_location: str) -> None:
            if not values.get("index_name"):
                return
            items.append(
                _item(
                    index_name=values["index_name"][:500],
                    definition=values.get("definition", "")[:5000],
                    formula=values.get("formula", "")[:2000],
                    annual_target=values.get("annual_target", "")[:200],
                    weight=_normalize_weight(values.get("weight", ""))[0][:20],
                    attribute=values.get("attribute", "")[:20],
                    index_type=values.get("index_type", "")[:50],
                    measure_dimension=values.get("measure_dimension", "")[:2000],
                    dept_name=values.get("dept_name", "")[:200],
                    period_code=values.get("period_code", "")[:20],
                    source_text="；".join(f"{key}：{value}" for key, value in values.items())[:1000],
                    location=source_location,
                    kind="extracted",
                    confidence=0.6,
                )
            )

        for match in _FIELD_RE.finditer(section.text):
            field, value = match.group(1), match.group(2).strip()
            key = next(
                (mapped for hint, mapped in _COLUMN_HINTS if hint == field),
                None,
            )
            if key is None:
                continue
            if key == "index_name" and current.get("index_name"):
                flush(current, location)
                current = {}
            current[key] = value
        flush(current, location)
    return items


def extract_items(
    sections: list[ContractDocumentSection],
    tables: list[ContractDocumentTable],
) -> tuple[list[ContractExtractedItem], list[str]]:
    """表格优先（结构化程度高），段落兜底；同名同目标值的重复行合并。"""
    warnings: list[str] = []
    items: list[ContractExtractedItem] = []
    for table in tables:
        items.extend(_table_items(table))
    if not items:
        items.extend(_paragraph_items(sections))
    deduped: list[ContractExtractedItem] = []
    seen: set[tuple[str, str, str]] = set()
    for item in items:
        key = (item.index_name, item.annual_target, item.location)
        if key in seen:
            continue
        seen.add(key)
        deduped.append(item)
    if not deduped:
        warnings.append("未识别到指标字段；请确认文档包含指标名称、目标值等列，或手工补充")
    inferred = sum(1 for item in deduped if item.kind == "inferred")
    if inferred:
        warnings.append(f"{int(inferred)} 条为规则推断结果，需人工核对")
    return deduped, warnings
