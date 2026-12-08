"""P7 合约 AI 真实数据验证：审查、简报、对比与上下文的只读边界。

默认跳过；显式开启后连接开发库（只读，persist=False，不写缓存）：
``AI_INTEGRATION_PG=1 ENVIRONMENT=dev uv run pytest tests/test_ai_p7_integration.py -q``
"""

import asyncio
import os

import pytest
from ai_integration_support import auth_for, pick_active_user, register_all_tools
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


async def _visible_contract(db, auth):
    from app.core.exceptions import CustomException
    from app.modules.perf.contract.contract_service import ContractService

    ids = (
        await db.execute(
            text("select id from biz_contract where is_deleted = false order by id desc limit 80")
        )
    ).scalars().all()
    service = ContractService(auth, db)
    for contract_id in ids:
        try:
            return await service.detail(int(contract_id))
        except CustomException:
            continue
    pytest.skip("当前身份看不到任何经营合约，跳过 P7 验证")


def test_review_is_deterministic_and_versioned():
    from app.core.database import async_db_session
    from app.modules.perf.contract_ai.rules import RULE_VERSION
    from app.modules.perf.contract_ai.schema import ContractAiReviewRequest
    from app.modules.perf.contract_ai.service import ContractAiService

    async def run():
        async with async_db_session() as db:
            auth = await _subject(db)
            detail = await _visible_contract(db, auth)
            service = ContractAiService(auth, db)
            first = await service.review(ContractAiReviewRequest(contract_id=detail.id), persist=False)
            second = await service.review(
                ContractAiReviewRequest(contract_id=detail.id, refresh=True), persist=False
            )
            return detail, first, second

    detail, first, second = asyncio.run(run())
    assert first.contract_id == detail.id
    assert first.rule_version == RULE_VERSION
    assert first.content_hash and len(first.content_hash) == 64
    assert first.summary["total"] == len(first.rules) >= 11
    assert all(rule.version == RULE_VERSION for rule in first.rules)
    # 确定性：同一内容重复计算，规则与阻断结果完全一致
    assert [rule.model_dump() for rule in first.rules] == [rule.model_dump() for rule in second.rules]
    # 强制阻断只能来自现有提交校验（blocking 规则必须集中在已知集合）
    blocking = {rule.code for rule in first.rules if rule.blocking and rule.status == "fail"}
    assert blocking.issubset(
        {"contract-targets", "contract-archived", "contract-parties", "target-required", "weight-format",
         "weight-range", "weight-total", "team-weight"}
    )
    assert first.cached is False


def test_brief_matches_real_contract_structure():
    from app.core.database import async_db_session
    from app.modules.perf.contract_ai.schema import ContractAiBriefRequest
    from app.modules.perf.contract_ai.service import ContractAiService

    async def run():
        async with async_db_session() as db:
            auth = await _subject(db)
            detail = await _visible_contract(db, auth)
            brief = await ContractAiService(auth, db).brief(
                ContractAiBriefRequest(contract_id=detail.id), persist=False
            )
            return detail, brief

    detail, brief = asyncio.run(run())
    assert brief.status == "completed"
    assert brief.basic_info["dept_name"] == detail.dept_name
    assert brief.structure["count"] == len(detail.targets)
    assert sum(item["count"] for item in brief.structure["by_type"]) == len(detail.targets)
    assert brief.weights["detail_total"] == (detail.weight_total or "")
    assert brief.review["rule_version"] == brief.rule_version
    assert brief.key_checks
    assert brief.version_no == (detail.version_no or 0)
    assert brief.history_compare.get("available") in {True, False}


def test_compare_explains_missing_history_instead_of_faking_it():
    from app.core.database import async_db_session
    from app.modules.perf.contract_ai.service import ContractAiService

    async def run():
        async with async_db_session() as db:
            auth = await _subject(db)
            detail = await _visible_contract(db, auth)
            return await ContractAiService(auth, db).compare(detail.id)

    payload = asyncio.run(run())
    history = payload["history_compare"]
    assert history.get("available") in {True, False}
    if not history.get("available"):
        assert history.get("reason")
    else:
        assert history.get("period_code")
        assert {"added", "removed", "changed"}.issubset(history)
    version_diff = payload["version_diff"]
    assert version_diff.get("available") in {True, False}


def test_context_targets_come_from_contract_service_scope():
    from app.core.database import async_db_session
    from app.modules.perf.contract_ai.schema import ContractAiDraftRequest
    from app.modules.perf.contract_ai.service import ContractAiService

    async def run():
        async with async_db_session() as db:
            auth = await _subject(db)
            detail = await _visible_contract(db, auth)
            context = await ContractAiService(auth, db).context(
                ContractAiDraftRequest(contract_id=detail.id)
            )
            return detail, context

    detail, context = asyncio.run(run())
    assert context.scope.contract_id == detail.id
    assert context.scope.dept_id == detail.dept_id
    assert len(context.current_targets) == len(detail.targets)
    assert any("职责" in warning for warning in context.warnings)
    assert all(target.index_name is not None for target in context.current_targets)
