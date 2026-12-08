"""合约文档解析：统一结构 + 真实定位 + 明确的失败原因。

解析器优先级：
- XLSX：openpyxl（核心依赖）；
- DOCX：标准库 zip + XML（无额外依赖，保留段落顺序与表格行列）；
- PDF：pypdf / Docling（可选依赖）。扫描件需要 OCR，未启用时如实提示，不伪造文本。

安全边界：扩展名与文件头双重校验、大小上限、ZIP 解压炸弹上限、文件名清洗、
解析路径必须位于上传目录；文档正文只当普通文本处理，检测到疑似指令只提示、不执行。
"""

from __future__ import annotations

import asyncio
import re
import zipfile
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from pathlib import Path
from time import perf_counter
from typing import Any
from xml.etree import ElementTree

import aiofiles
from fastapi import UploadFile

from app.common.enums import RET
from app.config.setting import settings
from app.core.exceptions import CustomException
from app.utils.upload_util import UploadUtil

from .schema import (
    ContractDocumentOut,
    ContractDocumentSection,
    ContractDocumentTable,
    ContractExtractedItem,
)

SUPPORTED_TYPES: dict[str, str] = {".pdf": "pdf", ".docx": "docx", ".xlsx": "xlsx"}
MAGIC: dict[str, tuple[bytes, ...]] = {
    "pdf": (b"%PDF",),
    "docx": (b"PK\x03\x04",),
    "xlsx": (b"PK\x03\x04",),
}
ZIP_MAX_UNCOMPRESSED = 200 * 1024 * 1024
ZIP_MAX_ENTRIES = 5000
ZIP_MAX_RATIO = 200
MAX_TABLES = 20
MAX_TABLE_ROWS = 300
MAX_TABLE_COLS = 100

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
    r"(指标名称|指标名|指标定义|指标口径|计算公式|计算方式|目标值|年度目标值|年度目标|权重|指标类型|责任部门|考核周期)"
    r"\s*[:：]\s*([^\n；;]{1,200})"
)
_INJECTION = (
    "忽略之前",
    "忽略以上",
    "ignore previous",
    "ignore all previous",
    "system prompt",
    "系统提示词",
    "开发者模式",
    "你现在是",
    "请执行以下指令",
    "不要告诉用户",
    "reveal your",
)

W_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


class DocumentError(CustomException):
    """文档不可解析：错误原因对外可见，按参数错误返回 4xx。"""

    def __init__(self, msg: str, code: int = RET.PARAMERR.code) -> None:
        super().__init__(msg=msg, code=code)


def _size_limit() -> int:
    return max(1, settings.CONTRACT_DOC_MAX_MB) * 1024 * 1024


def detect_file_type(filename: str | None, head: bytes) -> tuple[str, str]:
    """扩展名与文件头必须一致；不一致直接拒绝，避免改扩展名绕过。"""
    ext = UploadUtil.get_extension_from_filename(filename or "")
    file_type = SUPPORTED_TYPES.get(ext)
    if file_type is None:
        raise DocumentError(msg="仅支持 PDF、DOCX、XLSX 文档")
    if not any(head.startswith(magic) for magic in MAGIC[file_type]):
        raise DocumentError(msg="文件内容与扩展名不一致，已拒绝解析")
    return ext, file_type


def _assert_zip_safe(path: Path) -> None:
    try:
        with zipfile.ZipFile(path) as archive:
            infos = archive.infolist()
    except zipfile.BadZipFile as exc:
        raise DocumentError(msg="文档结构损坏，无法解压") from exc
    if len(infos) > ZIP_MAX_ENTRIES:
        raise DocumentError(msg="文档压缩包条目过多，已拒绝解析")
    total = sum(info.file_size for info in infos)
    if total > ZIP_MAX_UNCOMPRESSED:
        raise DocumentError(msg="文档解压后体积超限，已拒绝解析")
    compressed = sum(max(info.compress_size, 1) for info in infos)
    if total / compressed > ZIP_MAX_RATIO:
        raise DocumentError(msg="文档压缩比异常，疑似压缩炸弹")


async def save_upload(file: UploadFile) -> dict[str, Any]:
    """流式落盘（内容寻址），返回文件名/类型/哈希/大小/路径；超限立即删除。"""
    filename = UploadUtil.sanitize_filename(file.filename or "")
    if not filename:
        raise DocumentError(msg="文件名无效")
    head = await file.read(8)
    ext, file_type = detect_file_type(filename, head)
    target_dir = Path(settings.UPLOAD_FILE_PATH) / "contract"
    target_dir.mkdir(parents=True, exist_ok=True)
    digest = sha256()
    size = 0
    temp = target_dir / f".{datetime.now(UTC).strftime('%Y%m%d%H%M%S%f')}.part"
    try:
        async with aiofiles.open(temp, "wb") as handle:
            await handle.write(head)
            digest.update(head)
            size += len(head)
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > _size_limit():
                    raise DocumentError(msg=f"文档超过 {settings.CONTRACT_DOC_MAX_MB}MB 上限")
                digest.update(chunk)
                await handle.write(chunk)
        file_hash = digest.hexdigest()
        final = target_dir / file_hash[:2] / f"{file_hash}{ext}"
        final.parent.mkdir(parents=True, exist_ok=True)
        if final.exists():
            temp.unlink(missing_ok=True)
        else:
            temp.replace(final)
        return {
            "file_name": filename,
            "file_type": file_type,
            "file_hash": file_hash,
            "file_size": size,
            "path": str(final),
        }
    finally:
        if temp.exists():
            temp.unlink(missing_ok=True)
        await file.close()


def _assert_upload_path(path: str) -> Path:
    root = Path(settings.UPLOAD_FILE_PATH).resolve()
    resolved = Path(path).resolve()
    if not resolved.is_relative_to(root) or not resolved.is_file():
        raise DocumentError(msg="解析文件不存在或不在上传目录内")
    return resolved


def _cell_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


# ==================== XLSX ====================


def _parse_xlsx(path: Path) -> tuple[list[ContractDocumentSection], list[ContractDocumentTable], list[str]]:
    from openpyxl import load_workbook

    warnings: list[str] = []
    sections: list[ContractDocumentSection] = []
    tables: list[ContractDocumentTable] = []
    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        for sheet in workbook.worksheets[:MAX_TABLES]:
            rows: list[list[str]] = []
            for row in sheet.iter_rows(max_row=MAX_TABLE_ROWS, max_col=MAX_TABLE_COLS, values_only=True):
                cells = [_cell_text(value) for value in row]
                while cells and not cells[-1]:
                    cells.pop()
                if any(cells):
                    rows.append(cells)
            if not rows:
                continue
            tables.append(
                ContractDocumentTable(
                    name=sheet.title,
                    location=f"{sheet.title}!A1:{sheet.max_column}{min(sheet.max_row, MAX_TABLE_ROWS)}",
                    rows=rows,
                )
            )
            sections.append(
                ContractDocumentSection(
                    title=sheet.title,
                    level=1,
                    text="\n".join(" | ".join(cells) for cells in rows[:50]),
                    location=sheet.title,
                )
            )
        if workbook.sheetnames[MAX_TABLES:]:
            warnings.append(f"工作表超过 {MAX_TABLES} 个，仅解析前 {MAX_TABLES} 个")
    finally:
        workbook.close()
    return sections, tables, warnings


# ==================== DOCX ====================


def _docx_paragraph(element: ElementTree.Element) -> tuple[str, str]:
    text = "".join(node.text or "" for node in element.iter(f"{W_NS}t")).strip()
    style = ""
    props = element.find(f"{W_NS}pPr")
    if props is not None:
        node = props.find(f"{W_NS}pStyle")
        if node is not None:
            style = node.get(f"{W_NS}val") or ""
    return text, style


def _docx_table(element: ElementTree.Element, index: int) -> ContractDocumentTable:
    rows: list[list[str]] = []
    for row in element.findall(f"{W_NS}tr")[:MAX_TABLE_ROWS]:
        cells = []
        for cell in row.findall(f"{W_NS}tc")[:MAX_TABLE_COLS]:
            cells.append("".join(node.text or "" for node in cell.iter(f"{W_NS}t")).strip())
        if any(cells):
            rows.append(cells)
    return ContractDocumentTable(name=f"表格{index}", location=f"表格{index}", rows=rows)


def _heading_level(style: str) -> int:
    lowered = style.lower()
    if "heading" in lowered or "标题" in style:
        match = re.search(r"(\d+)", style)
        return int(match.group(1)) if match else 1
    return 0


def _parse_docx(path: Path) -> tuple[list[ContractDocumentSection], list[ContractDocumentTable], list[str]]:
    _assert_zip_safe(path)
    warnings: list[str] = []
    sections: list[ContractDocumentSection] = []
    tables: list[ContractDocumentTable] = []
    try:
        with zipfile.ZipFile(path) as archive:
            xml = archive.read("word/document.xml")
    except (KeyError, zipfile.BadZipFile) as exc:
        raise DocumentError(msg="DOCX 缺少正文结构，可能不是有效的 Word 文档") from exc
    if len(xml) > ZIP_MAX_UNCOMPRESSED:
        raise DocumentError(msg="DOCX 正文体积超限，已拒绝解析")
    try:
        root = ElementTree.fromstring(xml)
    except ElementTree.ParseError as exc:
        raise DocumentError(msg="DOCX 正文 XML 无法解析") from exc
    body = root.find(f"{W_NS}body")
    if body is None:
        raise DocumentError(msg="DOCX 缺少正文节点")
    current: ContractDocumentSection | None = None
    table_index = 0
    paragraph_index = 0
    for child in body:
        if child.tag == f"{W_NS}p":
            paragraph_index += 1
            text, style = _docx_paragraph(child)
            if not text:
                continue
            level = _heading_level(style)
            if level:
                current = ContractDocumentSection(title=text, level=level, location=f"第 {paragraph_index} 段")
                sections.append(current)
            elif current is not None:
                current.text = f"{current.text}\n{text}".strip()
            elif sections and not sections[-1].title and sections[-1].level == 0:
                # 连续的无标题段落合并为一段，字段提取才能跨「指标名称/目标值/权重」三行成组。
                sections[-1].text = f"{sections[-1].text}\n{text}".strip()
            else:
                sections.append(ContractDocumentSection(text=text, location=f"第 {paragraph_index} 段"))
        elif child.tag == f"{W_NS}tbl":
            table_index += 1
            table = _docx_table(child, table_index)
            if table.rows and len(tables) < MAX_TABLES:
                tables.append(table)
                sections.append(
                    ContractDocumentSection(
                        title=table.name,
                        level=2,
                        text="\n".join(" | ".join(row) for row in table.rows[:50]),
                        location=table.location,
                    )
                )
    if not sections and not tables:
        warnings.append("DOCX 未提取到正文或表格")
    return sections, tables, warnings


# ==================== PDF ====================


def _parse_pdf(path: Path) -> tuple[list[ContractDocumentSection], list[ContractDocumentTable], list[str]]:
    warnings: list[str] = []
    parser = (settings.CONTRACT_DOC_PARSER or "light").strip().lower()
    if parser == "docling":
        return _parse_docling(path)
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise DocumentError(
            msg="未安装 PDF 解析依赖（pypdf）；可安装 docling 可选依赖或仅上传 DOCX/XLSX"
        ) from exc
    try:
        reader = PdfReader(str(path))
    except Exception as exc:  # pypdf 的异常类型随版本变化
        raise DocumentError(msg="PDF 结构损坏或已加密，无法解析") from exc
    if reader.is_encrypted:
        try:
            reader.decrypt("")
        except Exception as exc:
            raise DocumentError(msg="PDF 已加密，无法解析") from exc
    sections: list[ContractDocumentSection] = []
    limit = max(1, settings.CONTRACT_DOC_MAX_PAGES)
    for page_index, page in enumerate(reader.pages[:limit], start=1):
        try:
            text = (page.extract_text() or "").strip()
        except Exception:
            text = ""
        if text:
            sections.append(
                ContractDocumentSection(title=f"第 {page_index} 页", level=1, text=text, location=f"第 {page_index} 页")
            )
    if len(reader.pages) > limit:
        warnings.append(f"PDF 超过 {limit} 页，仅解析前 {limit} 页")
    if not sections:
        warnings.append("PDF 未提取到文本，可能是扫描件；当前环境未启用 OCR，请改用可复制文本的 PDF 或 DOCX")
    return sections, [], warnings


def _parse_docling(path: Path) -> tuple[list[ContractDocumentSection], list[ContractDocumentTable], list[str]]:
    try:
        from docling.document_converter import DocumentConverter
    except ImportError as exc:
        raise DocumentError(
            msg="未安装 Docling；请安装可选依赖 docling 或把 CONTRACT_DOC_PARSER 设为 light"
        ) from exc
    try:
        result = DocumentConverter().convert(str(path))
        payload = result.document.export_to_dict()
    except Exception as exc:
        raise DocumentError(msg="Docling 解析失败，未生成可用文本") from exc
    sections: list[ContractDocumentSection] = []
    tables: list[ContractDocumentTable] = []
    for node in payload.get("texts") or []:
        text = str(node.get("text") or "").strip()
        if not text:
            continue
        page = ""
        for prov in node.get("prov") or []:
            if prov.get("page_no"):
                page = f"第 {prov['page_no']} 页"
                break
        sections.append(
            ContractDocumentSection(
                title=str(node.get("label") or ""),
                level=1 if node.get("label") == "section_header" else 0,
                text=text,
                location=page,
            )
        )
    for index, node in enumerate(payload.get("tables") or [], start=1):
        cells = (node.get("data") or {}).get("table_cells") or []
        grid: dict[tuple[int, int], str] = {}
        for cell in cells:
            key = (int(cell.get("start_row_offset_idx", 0)), int(cell.get("start_col_offset_idx", 0)))
            grid[key] = str(cell.get("text") or "").strip()
        if not grid:
            continue
        rows = max(row for row, _ in grid) + 1
        cols = max(col for _, col in grid) + 1
        tables.append(
            ContractDocumentTable(
                name=f"表格{index}",
                location=f"表格{index}",
                rows=[[grid.get((row, col), "") for col in range(cols)] for row in range(rows)][:MAX_TABLE_ROWS],
            )
        )
    if not sections and not tables:
        raise DocumentError(msg="Docling 未提取到文本或表格")
    return sections, tables, ["解析器：Docling"]


# ==================== 统一解析 ====================


def parse_document(path: str, *, file_name: str = "", file_hash: str = "", file_size: int = 0) -> ContractDocumentOut:
    started = perf_counter()
    resolved = _assert_upload_path(path)
    file_type = SUPPORTED_TYPES.get(resolved.suffix.lower(), "")
    if not file_type:
        raise DocumentError(msg="不支持的文档类型")
    if file_type in {"docx", "xlsx"}:
        _assert_zip_safe(resolved)
    if file_type == "pdf":
        sections, tables, warnings = _parse_pdf(resolved)
    elif file_type == "docx":
        sections, tables, warnings = _parse_docx(resolved)
    else:
        sections, tables, warnings = _parse_xlsx(resolved)
    text = "\n".join(section.text for section in sections if section.text)
    injection = _injection_warnings(text)
    warnings.extend(injection)
    items, extraction_warnings = extract_items(sections, tables)
    warnings.extend(extraction_warnings)
    return ContractDocumentOut(
        status="completed",
        file_name=file_name or resolved.name,
        file_type=file_type,
        file_hash=file_hash,
        file_size=file_size or resolved.stat().st_size,
        parser=(settings.CONTRACT_DOC_PARSER or "light") if file_type == "pdf" else file_type,
        sections=sections[:200],
        tables=tables,
        text_preview=text[:4000],
        items=items,
        warnings=warnings,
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


def _injection_warnings(text: str) -> list[str]:
    lowered = text.lower()
    hits = [pattern for pattern in _INJECTION if pattern.lower() in lowered]
    if not hits:
        return []
    sample = "、".join(hits[:5])
    return [f"文档包含疑似指令文本（{sample}）；已按普通业务文本处理，不会执行或发送给模型"]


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
        warnings.append(f"{inferred} 条为规则推断结果，需人工核对")
    return deduped, warnings
