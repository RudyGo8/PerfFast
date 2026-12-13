"""统一推荐上下文：部门/战略/历史/档案/记忆/制度条款一次组装。

原则：
- 所有来源都由服务端按当前身份重新查询并做权限过滤，前端只能传关键词、部门与周期；
- 档案、记忆与制度条款只影响「相关性排序与解释」，不改变指标库事实与正式规则；
- 只取命中的摘要与引用定位，不把整份档案、全部记忆或整篇制度塞进上下文；
- 每一步都可缺席：没有档案/记忆/知识库或服务不可用时，推荐仍按确定性规则工作。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from time import perf_counter

from sqlalchemy.ext.asyncio import AsyncSession

from app.config.setting import settings
from app.core.base_schema import AuthSchema
from app.core.logger import logger
from app.modules.ai.knowledge.access import KnowledgeAccess
from app.modules.ai.knowledge.search import search_knowledge
from app.modules.ai.memory.retrieval import MemoryRetriever
from app.modules.perf.profile.service import ProfileService

MAX_PROFILES = 3
MAX_MEMORIES = 3
MAX_CLAUSES = 3


@dataclass
class RecommendationContext:
    """一次推荐可用的全部上下文；``trace`` 记录每类来源的取用情况。"""

    keyword: str = ""
    dept_id: int | None = None
    dept_name: str = ""
    period_id: int | None = None
    period_code: str = ""
    page: dict = field(default_factory=dict)
    strategies: list[str] = field(default_factory=list)
    history_names: list[str] = field(default_factory=list)
    profiles: list[dict] = field(default_factory=list)
    memories: list[dict] = field(default_factory=list)
    knowledge: list[dict] = field(default_factory=list)
    gaps: dict = field(default_factory=dict)
    trace: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {
            "keyword": self.keyword,
            "dept_id": self.dept_id,
            "dept_name": self.dept_name,
            "period_id": self.period_id,
            "period_code": self.period_code,
            "page": self.page,
            "strategies": self.strategies,
            "history_names": self.history_names,
            "profiles": self.profiles,
            "memories": self.memories,
            "knowledge": self.knowledge,
            "gaps": self.gaps,
            "trace": self.trace,
        }


async def enrich(
    auth: AuthSchema,
    db: AsyncSession,
    *,
    keyword: str,
    dept_id: int | None,
    include_profiles: bool = True,
    include_dept_profile: bool = False,
    include_memory: bool = True,
    include_knowledge: bool = True,
) -> tuple[list[dict], list[dict], list[dict], dict]:
    """补充档案、记忆与制度条款；任何一类失败都只记录原因，不阻断推荐。"""
    query = (keyword or "").strip()
    trace: dict = {}
    profiles: list[dict] = []
    memories: list[dict] = []
    knowledge: list[dict] = []
    if not query and not include_dept_profile:
        return profiles, memories, knowledge, {"reason": "empty_keyword"}

    if include_profiles:
        started = perf_counter()
        try:
            if query:
                profiles = await ProfileService.retrieve(
                    db, KnowledgeAccess.from_auth(auth), query, dept_id=dept_id, limit=MAX_PROFILES
                )
            if include_dept_profile:
                # 智约在关键词为空时也要继承部门职责：按目标部门读取有效档案并去重。
                dept_profiles = await ProfileService.retrieve_dept(
                    db, KnowledgeAccess.from_auth(auth), dept_id, limit=MAX_PROFILES
                )
                known = {item["profile_id"] for item in profiles}
                profiles.extend(item for item in dept_profiles if item["profile_id"] not in known)
            trace["profiles"] = {"count": len(profiles), "ms": round((perf_counter() - started) * 1000, 1)}
        except Exception as exc:  # noqa: BLE001 - 档案不可用不影响推荐
            logger.warning(f"推荐上下文读取档案失败 错误类型={type(exc).__name__}")
            trace["profiles"] = {"count": 0, "error": type(exc).__name__}

    if include_memory and query:
        started = perf_counter()
        try:
            pack = await MemoryRetriever(auth, db).retrieve(query, limit=MAX_MEMORIES, touch=False)
            memories = [
                {
                    "memory_id": item.memory_id,
                    "title": item.title,
                    "scope": item.scope,
                    "kind": item.kind,
                    "version": item.version,
                    "content": item.content[:160],
                }
                for item in pack.items
            ]
            trace["memory"] = {"count": len(memories), "ms": round((perf_counter() - started) * 1000, 1)}
        except Exception as exc:  # noqa: BLE001 - 记忆不可用不影响推荐
            logger.warning(f"推荐上下文读取记忆失败 错误类型={type(exc).__name__}")
            trace["memory"] = {"count": 0, "error": type(exc).__name__}

    if include_knowledge and query and settings.KNOWLEDGE_ENABLE:
        started = perf_counter()
        try:
            result = await search_knowledge(db, KnowledgeAccess.from_auth(auth), query, top_k=MAX_CLAUSES)
            knowledge = [
                {
                    "document_id": hit["document_id"],
                    "title": hit["title"],
                    "clause_no": hit["clause_no"],
                    "section_path": hit["section_path"],
                    "page_number": hit["page_number"],
                    "version_label": hit["version_label"],
                    "text": hit["text"][:200],
                }
                for hit in result.get("hits") or []
            ]
            trace["knowledge"] = {
                "count": len(knowledge),
                "ms": round((perf_counter() - started) * 1000, 1),
                "degraded": (result.get("trace") or {}).get("degraded", ""),
            }
        except Exception as exc:  # noqa: BLE001 - 知识库不可用不影响推荐
            logger.warning(f"推荐上下文读取制度条款失败 错误类型={type(exc).__name__}")
            trace["knowledge"] = {"count": 0, "error": type(exc).__name__}

    return profiles, memories, knowledge, trace


def gap_categories(existing: list[str], candidates: list[str]) -> dict:
    """结构缺口：候选类别中当前草稿尚未覆盖的部分，用于「补齐维度」提示。"""
    present = {item for item in existing if item}
    missing = sorted({item for item in candidates if item and item not in present})
    return {"missing_categories": missing, "existing_categories": sorted(present)}
