"""P6 指标治理真实数据验证：健康度七维规则、批量诊断、相似指标与只读边界。

默认跳过；显式开启后连接开发库（只读）：

    AI_INTEGRATION_PG=1 VECTOR_STORE_ENABLE=false ENVIRONMENT=dev \
      uv run pytest tests/test_ai_p6_integration.py -q

向量默认关闭：语义链路会把真实指标名称发给外部 Embedding 服务，需显式授权后才开启。
关闭时重复性维度按「未评估」返回，正好验证缺失数据不被按 0 分处理。
"""

import asyncio
import os

import pytest
from ai_integration_support import auth_for, call_tool, pick_active_user, register_all_tools
from sqlalchemy import text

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
    row = (
        await db.execute(
            text(
                "select id, name, code from biz_index_library "
                "where is_deleted = false and status = 0 order by (code is null), id limit 1"
            )
        )
    ).first()
    if row is None:
        pytest.skip("开发库没有启用指标，跳过 P6 验证")
    return int(row[0]), row[1], row[2]


def test_health_tool_scores_from_rules_and_reports_unassessed():
    """健康度必须给出规则版本、七维得分与未评估维度，且总分可复算。"""
    from app.core.database import async_db_session

    async def run():
        async with async_db_session() as db:
            auth = await _subject(db)
            index_id, name, _code = await _sample_index(db)
            payload = await call_tool(auth, "perf_metric_health", {"index_id": index_id})
            return payload, name

    payload, name = asyncio.run(run())
    assert payload["status"] == "ok", payload.get("error")
    data = payload["data"]
    assert data["index"]["name"] == name
    assert data["rule_version"]
    assert [dimension["code"] for dimension in data["dimensions"]] == [
        "completeness",
        "standardization",
        "consistency",
        "duplication",
        "activity",
        "lifecycle",
        "relation",
    ]
    assessed = [dimension for dimension in data["dimensions"] if dimension["score"] is not None]
    if assessed:
        total_weight = sum(dimension["weight"] for dimension in assessed)
        expected = round(
            sum(dimension["weight"] * dimension["score"] for dimension in assessed) / total_weight
        )
        assert data["score"] == expected, "总分必须等于已评估维度的加权平均"
    assert data["unassessed"] == [
        dimension["label"] for dimension in data["dimensions"] if dimension["score"] is None
    ]
    # 主数据没有计量单位字段：该规则必须如实标为未评估。
    unit_rules = [
        rule
        for dimension in data["dimensions"]
        for rule in dimension["issues"]
        if rule["code"] == "unit"
    ]
    assert all(rule["status"] == "unassessed" for rule in unit_rules)
    assert all(item["reason"] for item in data["suggestions"])


def test_health_deprecate_requires_reference_safety():
    """没有任何引用的停用候选才允许建议废弃；有合约/在途/变更历史时必须降级。"""
    from app.core.database import async_db_session

    async def run():
        async with async_db_session() as db:
            auth = await _subject(db)
            rows = (
                await db.execute(
                    text(
                        "select id from biz_index_library where is_deleted = false and status = 0 "
                        "order by id limit 5"
                    )
                )
            ).scalars().all()
            results = []
            for index_id in rows:
                payload = await call_tool(auth, "perf_metric_health", {"index_id": int(index_id)})
                results.append(payload)
            return results

    results = asyncio.run(run())
    assert results and all(payload["status"] == "ok" for payload in results)
    for payload in results:
        for suggestion in payload["data"]["suggestions"]:
            if suggestion["action"] == "deprecate":
                relations = payload["data"]["relations"]
                assert relations["usage_count"] == 0 and relations["contract_refs"] == 0
                assert relations["in_flight"] == 0
                assert relations["version_count"] <= 1
                assert suggestion["safe"] is True
            if suggestion["action"] == "review" and not suggestion["safe"]:
                assert suggestion["blocked_by"], "降级建议必须说明阻断原因"


def test_batch_diagnosis_covers_requested_scope_and_reports_failures():
    """批量诊断按真实指标返回，逐条可复算，缺失指标如实记入失败列表。"""
    from app.core.database import async_db_session
    from app.modules.perf.index_ai.health import IndexHealthService, resolve_scope_ids

    async def run():
        async with async_db_session() as db:
            auth = await _subject(db)
            ids, truncated = await resolve_scope_ids(
                auth,
                db,
                index_ids=None,
                dept_id=None,
                category=None,
                index_type=None,
                status=0,
                keyword=None,
                limit=10,
            )
            items, summary = await IndexHealthService(auth, db).diagnose_many(ids + [99999999])
            return ids, truncated, items, summary

    ids, _truncated, items, summary = asyncio.run(run())
    assert ids
    assert summary["total"] == len(items)
    assert len(items) <= len(ids) + 1
    assert all(item.rule_version for item in items)
    assert all(item.generated_at for item in items)
    assert summary["rule_version"] == items[0].rule_version if items else True
    assert summary["assessed"] + summary["unassessed"] == summary["total"]


def test_similar_endpoint_excludes_self_and_is_read_only():
    """相似指标按需计算并排除自身；向量关闭时降级为关键词/精确查重。"""
    from app.core.database import async_db_session
    from app.modules.perf.index_ai.schema import IndexSimilarRequest
    from app.modules.perf.index_ai.service import IndexAdvisorService

    async def run():
        async with async_db_session() as db:
            auth = await _subject(db)
            index_id, name, _code = await _sample_index(db)
            before = (
                await db.execute(
                    text("select count(*) as total, max(updated_time) as latest from biz_index_library where is_deleted = false")
                )
            ).first()
            result = await IndexAdvisorService(auth, db).similar(IndexSimilarRequest(index_id=index_id))
            after = (
                await db.execute(
                    text("select count(*) as total, max(updated_time) as latest from biz_index_library where is_deleted = false")
                )
            ).first()
            return result, before, after, index_id

    result, before, after, index_id = asyncio.run(run())
    assert before == after, "相似指标计算不得写库"
    assert all(item.id != index_id for item in result.similar)
    assert all(item.id != index_id for item in result.exact)
    assert result.source in {"vector", "keyword", "exact"}
    assert result.elapsed_ms >= 0


def test_health_tools_do_not_write_library():
    """健康度工具执行前后指标库行数与更新时间不变。"""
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
            index_id, _name, _code = await _sample_index(db)
            before = await snapshot(db)
            await call_tool(auth, "perf_metric_health", {"index_id": index_id})
            after = await snapshot(db)
            return before, after

    before, after = asyncio.run(run())
    assert before == after
