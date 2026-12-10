"""制度文档结构化分块：按章节与条款切分，保留条款编号、章节路径与页码。

为什么不用通用字符窗口：制度问答必须能回答「第几条怎么规定」，引用也要精确到条款。
因此这里先按「第X章/第X节/第X条/一、（一）」这些制度文档的固定标记切分，只有单条过长时
才在条款内部按字符窗口再切，切出来的每一块仍带同一个条款编号。

分块规则是确定性的：同样的正文与文档标识，永远产出同样的条款 ID，重复入库可以直接
判断是否需要重建索引。
"""

from __future__ import annotations

import hashlib
import math
import re
from collections import Counter
from dataclasses import dataclass

from app.config.setting import settings
from app.modules.ai.knowledge.parser import ParsedDocument, ParsedSection
from app.modules.ai.rag.chunker import char_windows

CHAPTER_RE = re.compile(r"^第[一二三四五六七八九十百零\d]+[编章节]")
CLAUSE_RE = re.compile(r"^第[一二三四五六七八九十百零\d]+条")
CLAUSE_NO_RE = re.compile(r"^(第[一二三四五六七八九十百零\d]+条)")
ITEM_RE = re.compile(r"^(?:[一二三四五六七八九十]+[、.．]|（[一二三四五六七八九十\d]+）)")
PAGE_TITLE_RE = re.compile(r"^第\s*\d+\s*页$")
MD_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*#*$")
HEADING_MAX_CHARS = 40

# 中文二元词 + 英文数字整词；与组织记忆同一口径，避免两套分词互相打脸。
_ASCII_WORD = re.compile(r"[a-z0-9]{2,}")
_CJK_RUN = re.compile(r"[一-鿿]{2,}")
_STOP = frozenset(
    {
        "指标", "管理", "提升", "部门", "公司", "情况", "工作", "业务", "进行", "完成",
        "相关", "数据", "规定", "制度", "办法", "本条", "以及", "或者", "应当", "按照",
    }
)


@dataclass
class Clause:
    """一个可检索、可引用的制度条款片段。"""

    clause_id: str
    text: str
    seq: int
    clause_no: str = ""
    section_path: str = ""
    page_number: int = 0
    location: str = ""


def knowledge_terms(text: str) -> dict[str, float]:
    """词项权重：中文二元词 + 英文数字词，按词频归一化；同一文本在任何节点结果一致。"""
    value = (text or "").lower()
    tokens: Counter[str] = Counter(_ASCII_WORD.findall(value))
    for run in _CJK_RUN.findall(value):
        tokens.update(run[index : index + 2] for index in range(len(run) - 1))
    tokens = Counter({token: count for token, count in tokens.items() if token not in _STOP})
    norm = math.sqrt(sum(count * count for count in tokens.values()))
    if not norm:
        return {}
    return {token: round(count / norm, 4) for token, count in tokens.items()}


def keyword_prefilter(terms: dict[str, float], *, limit: int = 6) -> list[str]:
    """取权重最高的若干词项做 SQL 预筛，控制单次检索扫描的条款数量。"""
    return [term for term, _ in sorted(terms.items(), key=lambda item: -item[1])[:limit]]


def _section_path(stack: list[str]) -> str:
    return " / ".join(stack)[:500]


def _segments(sections: list[ParsedSection]) -> list[tuple[str, int, str, int]]:
    """把解析结果摊平成 ``(行, 页码, 来源位置, 标题层级)``；层级 0 表示正文。"""
    rows: list[tuple[str, int, str, int]] = []
    for section in sections:
        page = section.page_number or 0
        location = section.location or (f"第 {page} 页" if page else "")
        title = section.title.strip()
        if title and not PAGE_TITLE_RE.match(title):
            # 解析器给出的章节标题：条款切分时记进章节路径，本身不单独成条。
            rows.append((title, page, location, section.level or 1))
        for line in section.text.splitlines():
            text = line.strip()
            if not text:
                continue
            markdown = MD_HEADING_RE.match(text)
            if markdown:
                rows.append((markdown.group(2).strip(), page, location, len(markdown.group(1))))
            else:
                rows.append((text, page, location, 0))
    return rows


def _heading_level(line: str, level: int) -> int:
    """正文里以「第一章」「一、」开头的短行按标题处理，避免整段制度挤成一条。"""
    if level or len(line) > HEADING_MAX_CHARS:
        return level
    if CHAPTER_RE.match(line):
        return 2
    if ITEM_RE.match(line):
        return 3
    return 0


def build_clauses(document: ParsedDocument, *, document_id: str) -> list[Clause]:
    """按条款切分；没有条款标记的文档退化为按章节/段落切分。"""
    clauses: list[Clause] = []
    levels: dict[int, str] = {}
    buffer: list[str] = []
    state = {"no": "", "page": 0, "location": "", "heading_only": False}

    def flush() -> None:
        text = "\n".join(buffer).strip()
        heading_only = state["heading_only"]
        buffer.clear()
        # 只有标题、没有正文的行不单独成条：它只负责建立章节路径。
        if not text or heading_only:
            return
        clauses.append(
            Clause(
                clause_id="",
                text=text,
                seq=len(clauses),
                clause_no=state["no"],
                section_path=_section_path([levels[key] for key in sorted(levels)]),
                page_number=state["page"],
                location=state["location"],
            )
        )

    for line, page, location, level in _segments(document.sections):
        level = _heading_level(line, level)
        if level:
            flush()
            levels[level] = line
            for deeper in [key for key in levels if key > level]:
                levels.pop(deeper)
            state = {"no": "", "page": page, "location": location, "heading_only": True}
            buffer.append(line)
            continue
        if CLAUSE_RE.match(line):
            flush()
            state = {"no": CLAUSE_NO_RE.match(line).group(1), "page": page, "location": location, "heading_only": False}
            buffer.append(line)
            continue
        if not buffer:
            state = {"no": "", "page": page, "location": location, "heading_only": False}
        else:
            state["heading_only"] = False
        buffer.append(line)
    flush()

    # 条款过长时在条款内部再切，切出的每一块沿用同一个条款编号与来源位置。
    expanded: list[Clause] = []
    for clause in clauses:
        for text in char_windows(clause.text, settings.RAG_CHUNK_SIZE, settings.RAG_CHUNK_OVERLAP) or [clause.text]:
            expanded.append(
                Clause(
                    clause_id=clause_id(document_id, clause.clause_no, len(expanded), text),
                    text=text,
                    seq=len(expanded),
                    clause_no=clause.clause_no,
                    section_path=clause.section_path,
                    page_number=clause.page_number,
                    location=clause.location,
                )
            )
    return expanded


def clause_id(document_id: str, clause_no: str, seq: int, text: str) -> str:
    """稳定条款 ID：正文、编号与文档标识相同即相同，可用于判断索引是否需要重建。"""
    digest = hashlib.sha256("|".join((document_id, clause_no, str(seq), text)).encode()).hexdigest()
    return digest[:32]


def index_fingerprint(clauses: list[Clause], version: str) -> str:
    """整篇索引指纹：用于「文件更新后旧索引失效」与增量判断。"""
    digest = hashlib.sha256(version.encode())
    for clause in clauses:
        digest.update(clause.clause_id.encode())
    return f"{version}:{digest.hexdigest()[:32]}"
