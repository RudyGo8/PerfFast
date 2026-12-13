"""P11.2 个性化推荐：上下文装配、可解释排序、资料抽取与降级。

全部使用 SQLite 内存库与本地临时文件；不连接 PostgreSQL、不调用外部模型与嵌入服务。
"""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.api.v1.routers  # noqa: F401  注册全部 ORM 模型
from app.config.setting import settings
from app.core.base_model import MappedBase
from app.core.base_schema import AuthSchema, CoreUserSchema
from app.core.exceptions import CustomException
from app.modules.ai.knowledge.model import PARSE_INDEXED, STATUS_EFFECTIVE, KnowledgeDocumentModel
from app.modules.ai.memory.schema import MemoryCreateSchema
from app.modules.ai.memory.service import MemoryService
from app.modules.perf.index.schema import IndexOutSchema
from app.modules.perf.index_ai.context import RecommendationContext, enrich, gap_categories
from app.modules.perf.index_ai.schema import IndexDraftFromDocumentRequest, IndexRecommendRequest
from app.modules.perf.index_ai.service import IndexAdvisorService, recommend_weights
from app.modules.perf.index_ai.terms import terms as _terms
from app.modules.perf.profile.schema import ProfileContent, ProfileCreateSchema
from app.modules.perf.profile.service import ProfileService

PERMISSIONS = [
    "module_perf:contract:query",
    "module_perf:contract:edit",
    "module_perf:index:query",
    "module_ai:memory:query",
    "module_ai:memory:manage",
    "module_ai:memory:govern",
]


def _auth(*, user_id: int = 7, dept_id: int = 3, admin: bool = False) -> AuthSchema:
    return AuthSchema(
        user=CoreUserSchema(id=user_id, username=f"u{user_id}", is_superuser=admin, dept_id=dept_id),
        is_admin=admin,
        permissions=list(PERMISSIONS),
        identity=None if admin else {"kind": "dept", "role_code": "editor", "dept_id": dept_id},
    )


def _candidate(**overrides) -> IndexOutSchema:
    values = {
        "id": 11,
        "name": "供应链成本下降率",
        "code": "C011",
        "index_type": "业务指标",
        "category": "成本",
        "attribute": "权重指标",
        "depts": "通用",
        "definition": "统计周期内供应链成本较基期的下降比例",
        "target_ref": "年度≥5%",
        "status": 0,
        "version": 1,
        "usage_count": 1,
    }
    values.update(overrides)
    return IndexOutSchema(**values)


def _run(scenario):
    async def wrapped():
        engine = create_async_engine("sqlite+aiosqlite://")
        async with engine.begin() as conn:
            await conn.run_sync(MappedBase.metadata.create_all)
        session = async_sessionmaker(engine, expire_on_commit=False)()
        try:
            async with session:
                return await scenario(session)
        finally:
            await session.close()
            await engine.dispose()

    return asyncio.run(wrapped())


# ==================== 排序与解释 ====================


def test_weights_are_configurable_and_default_to_documented_values():
    weights = recommend_weights()
    assert weights["profile"] == 2.5 and weights["memory"] == 1.5 and weights["keyword"] == 1.0


def test_profile_and_memory_terms_raise_score_and_explain_basis():
    service = IndexAdvisorService(_auth(), db=None)  # type: ignore[arg-type]
    base = service._score_candidate(
        _candidate(),
        terms=_terms("供应链成本"),
        keyword="供应链成本",
        dept_id=3,
        dept_name="运营部",
        strategy_names=[],
        history_names=[],
        semantic_score=None,
    )
    enriched = service._score_candidate(
        _candidate(),
        terms=_terms("供应链成本"),
        keyword="供应链成本",
        dept_id=3,
        dept_name="运营部",
        strategy_names=[],
        history_names=[],
        semantic_score=None,
        profile_terms={"供应链", "成本"},
        memory_terms={"成本"},
        context=RecommendationContext(
            profiles=[{"profile_id": "p1", "title": "运营部档案", "text": "负责供应链成本下降"}],
            memories=[{"memory_id": "m1", "title": "成本口径", "content": "成本按万元口径统计"}],
        ),
    )
    assert base is not None and enriched is not None
    assert enriched.score > base.score
    sources = {item["source"] for item in enriched.basis}
    assert {"profile", "memory"} <= sources
    assert any(item["ref"] == "p1" for item in enriched.basis)


def test_gap_category_is_rewarded_and_explained():
    service = IndexAdvisorService(_auth(), db=None)  # type: ignore[arg-type]
    candidate = service._score_candidate(
        _candidate(),
        terms=_terms("供应链成本"),
        keyword="供应链成本",
        dept_id=3,
        dept_name="运营部",
        strategy_names=[],
        history_names=[],
        semantic_score=None,
        gaps={"成本"},
    )
    assert candidate is not None
    assert any(item["source"] == "gap" for item in candidate.basis)
    assert "补齐结构缺口" in candidate.reason


def test_gap_categories_only_reports_missing():
    gaps = gap_categories(["质量", "成本"], ["成本", "交付", "效率"])
    assert gaps["missing_categories"] == ["交付", "效率"]


def test_keyword_can_be_soft_signal_for_contract_recommendation():
    service = IndexAdvisorService(_auth(), db=None)  # type: ignore[arg-type]
    kwargs = {
        "terms": _terms("AI工具"),
        "keyword": "AI工具",
        "dept_id": 3,
        "dept_name": "运营部",
        "strategy_names": [],
        "history_names": [],
        "semantic_score": None,
    }
    assert service._score_candidate(_candidate(), keyword_required=True, **kwargs) is None
    soft = service._score_candidate(_candidate(), keyword_required=False, **kwargs)
    assert soft is not None and soft.name == "供应链成本下降率"


def test_enrich_reads_dept_profile_without_keyword_when_requested():
    async def scenario(db):
        auth = _auth()
        await ProfileService(auth, db).create(
            ProfileCreateSchema(
                scope_type="dept",
                dept_id=3,
                title="运营部档案",
                content=ProfileContent(duty="负责供应链成本下降与交付周期管理", strategy="承接降本增效"),
            )
        )
        profiles, memories, knowledge, trace = await enrich(
            auth, db, keyword="", dept_id=3, include_dept_profile=True
        )
        assert profiles and profiles[0]["scope_type"] == "dept"
        assert "供应链成本下降" in profiles[0]["text"]
        assert memories == [] and knowledge == []
        assert trace["profiles"]["count"] == 1

    _run(scenario)



# ==================== 上下文装配 ====================


def test_enrich_reads_profiles_and_confirmed_memory_without_models():
    async def scenario(db):
        auth = _auth()
        await ProfileService(auth, db).create(
            ProfileCreateSchema(
                scope_type="dept",
                dept_id=3,
                title="运营部档案",
                content=ProfileContent(duty="负责供应链成本下降与交付周期管理", strategy="承接降本增效"),
            )
        )
        memory = await MemoryService(auth, db).create_candidate(
            MemoryCreateSchema(content="成本口径统一按万元统计，含运费", title="成本口径", scope="dept")
        )
        # 候选记忆不参与推荐，确认后才生效。
        before = await enrich(auth, db, keyword="供应链成本", dept_id=3)
        assert before[0] and not before[1]
        await MemoryService(auth, db).confirm([memory.memory_id])
        profiles, memories, knowledge, trace = await enrich(auth, db, keyword="供应链成本", dept_id=3)
        assert profiles and profiles[0]["scope_type"] == "dept"
        assert memories and memories[0]["title"] == "成本口径"
        assert trace["profiles"]["count"] == 1 and trace["memory"]["count"] == 1

    _run(scenario)


def test_enrich_is_scoped_by_identity():
    async def scenario(db):
        owner = _auth(user_id=7, dept_id=3)
        await ProfileService(owner, db).create(
            ProfileCreateSchema(
                scope_type="personal",
                title="个人档案",
                content=ProfileContent(duty="负责供应链成本下降"),
            )
        )
        stranger = _auth(user_id=8, dept_id=4)
        profiles, _, _, trace = await enrich(stranger, db, keyword="供应链成本", dept_id=3)
        assert profiles == [] and trace["profiles"]["count"] == 0

    _run(scenario)


def test_enrich_skips_everything_without_keyword():
    async def scenario(db):
        profiles, memories, knowledge, trace = await enrich(_auth(), db, keyword="  ", dept_id=3)
        assert (profiles, memories, knowledge) == ([], [], [])
        assert trace["reason"] == "empty_keyword"

    _run(scenario)


def test_context_degrades_when_knowledge_disabled(monkeypatch):
    async def scenario(db):
        monkeypatch.setattr(settings, "KNOWLEDGE_ENABLE", False)
        profiles, memories, knowledge, trace = await enrich(_auth(), db, keyword="供应链成本", dept_id=3)
        assert knowledge == []
        assert "knowledge" not in trace

    _run(scenario)


def test_context_assembles_department_scope(monkeypatch):
    async def scenario(db):
        service = IndexAdvisorService(_auth(), db)
        monkeypatch.setattr(settings, "INDEX_RECOMMEND_CONTEXT_ENABLE", False)
        ctx = await service.context(IndexRecommendRequest(keyword="供应链成本", dept_id=None, period_id=None))
        assert ctx.dept_id == 3  # 缺省取当前身份部门
        assert ctx.trace == {} or "reason" in ctx.trace
        assert ctx.as_dict()["dept_id"] == 3

    _run(scenario)


# ==================== 资料 → 指标候选 ====================

DOC = """# 运营部业务资料

## 一、部门职责

运营部负责供应链成本控制、交付周期与供应商管理。

## 二、指标表

| 指标名称 | 指标定义 | 年度目标值 | 权重 | 责任部门 |
| --- | --- | --- | --- | --- |
| 供应链成本下降率 | 统计周期内供应链成本较基期下降比例 | ≥5% | 20 | 运营部 |
| 供应商准时交付率 | 供应商按约定日期交付的批次占比 | ≥95% | 15 | 运营部 |
"""


def _env(monkeypatch, tmp_path):
    engine = create_async_engine("sqlite+aiosqlite://")
    factory = async_sessionmaker(engine, expire_on_commit=False)

    async def _init():
        async with engine.begin() as conn:
            await conn.run_sync(MappedBase.metadata.create_all)

    asyncio.run(_init())
    monkeypatch.setattr(settings, "UPLOAD_FILE_PATH", tmp_path)
    return factory


async def _document(db, tmp_path: Path, *, title: str = "运营部业务资料") -> KnowledgeDocumentModel:
    path = tmp_path / "knowledge" / "doc.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(DOC, encoding="utf-8")
    row = KnowledgeDocumentModel(
        document_id="doc-1234567890",
        tenant_id="knowledge",
        title=title,
        filename="doc.md",
        file_type="md",
        file_hash="hash-doc",
        file_size=path.stat().st_size,
        storage_path=str(path),
        category="profile",
        status=STATUS_EFFECTIVE,
        is_current=True,
        scope_type="personal",
        scope_ids=[7],
        parse_status=PARSE_INDEXED,
        created_by=7,
    )
    db.add(row)
    await db.flush()
    return row


def test_draft_from_document_extracts_candidates_and_duties(monkeypatch, tmp_path):
    factory = _env(monkeypatch, tmp_path)

    async def scenario():
        async with factory() as db:
            row = await _document(db, tmp_path)
            await db.commit()
            result = await IndexAdvisorService(_auth(), db).draft_from_document(
                IndexDraftFromDocumentRequest(document_id=row.document_id)
            )
        names = [item.name for item in result.candidates]
        assert "供应链成本下降率" in names and "供应商准时交付率" in names
        first = next(item for item in result.candidates if item.name == "供应链成本下降率")
        assert first.target == "≥5%" and first.action == "create"
        assert first.location.startswith("表格")
        assert result.duties and "供应链成本控制" in result.duties[0]["text"]
        assert result.method == "md"

    asyncio.run(scenario())


def test_draft_from_document_rejects_unreadable_document(monkeypatch, tmp_path):
    factory = _env(monkeypatch, tmp_path)

    async def scenario():
        async with factory() as db:
            row = await _document(db, tmp_path)
            await db.commit()
            stranger = _auth(user_id=99, dept_id=9)
            with pytest.raises(CustomException):
                await IndexAdvisorService(stranger, db).draft_from_document(
                    IndexDraftFromDocumentRequest(document_id=row.document_id)
                )

    asyncio.run(scenario())


def test_image_parsing_reports_limitation_instead_of_inventing(monkeypatch, tmp_path):
    from app.modules.ai.knowledge.parser import DocumentError, parse_document

    monkeypatch.setattr(settings, "UPLOAD_FILE_PATH", tmp_path)
    monkeypatch.setattr(settings, "KNOWLEDGE_OCR_ENABLE", False)
    monkeypatch.setattr(settings, "KNOWLEDGE_VISION_ENABLE", False)
    path = tmp_path / "knowledge" / "chart.png"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 64)
    with pytest.raises(DocumentError, match="未启用图片解析"):
        parse_document(str(path))
