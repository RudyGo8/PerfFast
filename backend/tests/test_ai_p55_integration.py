"""P5.5 智标真实数据验证：指标语义检索、查重、推荐、健康度与变更影响。

默认跳过；显式开启后连接开发库（只读）：

    AI_INTEGRATION_PG=1 ENVIRONMENT=dev uv run pytest tests/test_ai_p55_integration.py -q

验证点：结果全部来自真实指标库、只返回当前身份可见指标、相似度与评分可复算、
影响分析只报真实关联，工具不写任何业务数据。
"""

import asyncio
import os

import pytest
from sqlalchemy import func, select, text

from ai_integration_support import auth_for, call_tool, pick_active_user, register_all_tools

pytestmark = pytest.mark.skipif(
    os.getenv("AI_INTEGRATION_PG") != "1",
    reason="集成测试需要真实 PostgreSQL：设置 AI_INTEGRATION_PG=1 后运行",
)


@pytest.fixture(scope="module", autouse=True)
def _tools():
    register_all_tools()


async def _subject(db):
    user_id, role_code = await pick_active_user(db)
    return await auth_for(db, user_id, role_code)


async def _sample_index(db):
    """取一个真实启用指标作为样本（有编号优先）。"""
    row = (
        await db.execute(
            text(
                "select id, name, code from biz_index_library "
                "where is_deleted = false and status = 0 order by (code is null), id limit 1"
            )
        )
    ).first()
    if row is None:
        pytest.skip("开发库没有启用指标，跳过智标验证")
    return int(row[0]), row[1], row[2]


def test_metric_search_returns_real_indexes_with_reasons():
    """语义检索结果必须来自真实指标库，命中带匹配理由。"""
    from app.core.database import async_db_session

    async def run():
        async with async_db_session() as db:
            auth = await _subject(db)
            payload = await call_tool(auth, "perf_metric_search", {"query": "采购效率", "limit": 5})
            total = await db.scalar(
                text("select count(*) from biz_index_library where is_deleted = false and status = 0")
            )
            return payload, total, auth

    payload, total, auth = asyncio.run(run())
    assert payload["status"] == "ok", payload.get("error")
    assert total and total > 0
    if "module_perf:index:query" not in auth.permissions:
        assert payload["data"]["items"] == [], "无权限时不应返回指标"
    for item in payload["data"]["items"]:
        assert item["id"] and item["name"]
        assert item["matched_on"], "每条命中必须有匹配理由"
        assert 0 < item["score"]
    assert any(fact["metric"] == "指标检索命中数" for fact in payload["facts"])


def test_metric_duplicates_detects_exact_name():
    """用真实指标名查重必须命中完全重复，并给出高风险层级。"""
    from app.core.database import async_db_session

    async def run():
        async with async_db_session() as db:
            auth = await _subject(db)
            index_id, name, _code = await _sample_index(db)
            payload = await call_tool(auth, "perf_metric_duplicates", {"name": name})
            return payload, index_id, name

    payload, index_id, name = asyncio.run(run())
    assert payload["status"] == "ok", payload.get("error")
    items = payload["data"]["items"]
    assert any(item["id"] == index_id and item["match_type"] == "exact" for item in items), "同名指标应判为完全重复"
    assert all(item["level"] in {"high", "medium", "low"} for item in items)
    assert any(fact["metric"] == "同名指标数量" for fact in payload["facts"])


def test_metric_recommend_is_grounded_in_real_data():
    """推荐必须来自真实指标库，理由与匹配字段可追溯，不编造使用次数。"""
    from app.core.database import async_db_session

    async def run():
        async with async_db_session() as db:
            auth = await _subject(db)
            payload = await call_tool(auth, "perf_metric_recommend", {"keyword": "效率", "limit": 5})
            return payload, auth

    payload, auth = asyncio.run(run())
    assert payload["status"] == "ok", payload.get("error")
    for item in payload["data"]["items"]:
        assert item["id"] and item["name"]
        assert item["reason"]
        assert item["historical_usage"] >= 0
    if "module_perf:index:query" not in auth.permissions:
        assert payload["data"]["items"] == []


def test_metric_quality_scores_with_fixed_rules():
    """健康度评分必须由固定权重规则算出：100 − 15×未通过 − 5×提示。"""
    from app.core.database import async_db_session

    async def run():
        async with async_db_session() as db:
            auth = await _subject(db)
            index_id, name, _code = await _sample_index(db)
            payload = await call_tool(auth, "perf_metric_quality", {"index_id": index_id})
            return payload, name

    payload, name = asyncio.run(run())
    assert payload["status"] == "ok", payload.get("error")
    data = payload["data"]
    failed = sum(1 for item in data["issues"] if item["status"] == "fail")
    warned = sum(1 for item in data["issues"] if item["status"] == "warn")
    assert data["score"] == max(0, min(100, 100 - failed * 15 - warned * 5))
    assert all(item["code"] != "dimension" for item in data["issues"]), "已有指标不诊断衡量维度"
    assert data["name"] == name


def test_metric_impact_reports_only_real_relations():
    """影响分析只报真实关联；合约关联来自名称匹配并显式提示人工复核。"""
    from app.core.database import async_db_session

    async def run():
        async with async_db_session() as db:
            auth = await _subject(db)
            index_id, name, _code = await _sample_index(db)
            payload = await call_tool(auth, "perf_metric_impact", {"index_id": index_id})
            version_count = await db.scalar(
                text("select count(*) from biz_index_library_version where index_id = :iid"),
                {"iid": index_id},
            )
            return payload, version_count

    payload, version_count = asyncio.run(run())
    assert payload["status"] == "ok", payload.get("error")
    data = payload["data"]
    assert data["version_count"] == int(version_count or 0)
    for group in data["confirmed"]:
        assert group["type"] in {"战略", "经营合约", "数据需求", "在途审批"}
        assert group["count"] == len(group["items"]) or group["count"] >= len(group["items"])
    assert any("人工复核" in warning for warning in payload["warnings"])


def test_metric_tools_do_not_write_library():
    """五个只读工具执行前后，指标库行数与更新时间不变。"""
    from app.core.database import async_db_session

    async def snapshot(db):
        row = (
            await db.execute(
                text("select count(*) as total, max(updated_time) as latest from biz_index_library where is_deleted = false")
            )
        ).first()
        return int(row[0]), str(row[1])

    async def run():
        async with async_db_session() as db:
            auth = await _subject(db)
            index_id, name, _code = await _sample_index(db)
            before = await snapshot(db)
            await call_tool(auth, "perf_metric_search", {"query": "效率", "limit": 3})
            await call_tool(auth, "perf_metric_duplicates", {"name": name})
            await call_tool(auth, "perf_metric_recommend", {"keyword": "效率", "limit": 3})
            await call_tool(auth, "perf_metric_quality", {"index_id": index_id})
            await call_tool(auth, "perf_metric_impact", {"index_id": index_id})
            after = await snapshot(db)
            return before, after

    before, after = asyncio.run(run())
    assert before == after
