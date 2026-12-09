"""P7.3–P7.5：初审完整性、得分校正约束与历史、述职打分约束。

复用 P7.2 用例的 SQLite 事务夹具（签约快照 + 三个指标），只补充 EMT/COO 身份与
部门授权；字段权限走默认职责基线（score_review: emt/coo/ops 可写）。
"""

from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.base_model import MappedBase
from app.core.base_schema import AuthSchema
from app.core.exceptions import CustomException
from app.modules.perf.audit.model import AuditLogModel
from app.modules.perf.inbox.constants import KIND_TODO
from app.modules.perf.inbox.service import InboxService
from app.modules.perf.org.model import UserRoleDeptModel
from app.modules.perf.review.model import ScoreReviewModel, SelfEvalModel
from app.modules.perf.review.schema import (
    InitialReviewApproveSchema,
    PresentationSaveSchema,
    ScoreAdjustPairSchema,
    ScoreIndicatorDetailSchema,
    ScoreReviewUpdateSchema,
    SelfEvalBatchSaveSchema,
)
from app.modules.perf.review.service import ReviewService, _parse_indicator_details
from app.modules.system.role.model import RoleModel
from app.modules.system.user.model import UserModel, UserRolesModel
from tests.test_review_self_eval_p72 import _auth, _item, _seed


@pytest.fixture
async def db():
    engine = create_async_engine("sqlite+aiosqlite://")
    try:
        async with engine.begin() as conn:
            await conn.run_sync(MappedBase.metadata.create_all)
        async with async_sessionmaker(engine, expire_on_commit=False)() as session, session.begin():
            yield session
    finally:
        await engine.dispose()


@pytest.fixture
def auths() -> dict[str, AuthSchema]:
    return {
        "ops": _auth(1, "运营", "president_office_ops"),
        "head": _auth(2, "被考核人", "dept_head", kind="dept", dept_id=11),
        "finance": _auth(3, "财务", "finance"),
        "hrbp": _auth(4, "人力BP", "hrbp"),
        "editor": _auth(5, "编辑者", "editor", kind="dept", dept_id=11),
    }

SCORES = [
    {"contract_target_id": 101, "review_score": Decimal("90"), "review_note": "完成质量高"},
    {"contract_target_id": 102, "review_score": Decimal("80"), "review_note": ""},
    {"contract_target_id": 103, "review_score": Decimal("100"), "review_note": "费用控制达标"},
]
ITEMS = [
    _item(101, actual_value="3 个项目", progress_grade="completed"),
    _item(102, actual_value="2 次培训", progress_grade="steady_progress"),
    _item(103, actual_value="98%", progress_grade="completed"),
]


async def _seed_reviewers(db) -> dict[str, int]:
    """补 EMT / COO / 无授权 EMT 三个真实角色用户。"""
    db.add_all(
        [
            UserModel(id=6, username="emt", name="分管EMT", password="unused", status=0),
            UserModel(id=7, username="coo", name="COO", password="unused", status=0),
            UserModel(id=8, username="emt2", name="其他EMT", password="unused", status=0),
        ]
    )
    db.add_all(
        [
            RoleModel(id=6, name="分管EMT", code="emt", duty_code="emt"),
            RoleModel(id=7, name="COO", code="coo", duty_code="coo"),
        ]
    )
    db.add_all(
        [
            UserRolesModel(user_id=6, role_id=6),
            UserRolesModel(user_id=7, role_id=7),
            UserRolesModel(user_id=8, role_id=6),
            UserRoleDeptModel(user_id=6, role_id=6, dept_id=11),
        ]
    )
    await db.flush()
    from tests.review_workflow_support import install_review_workflow
    await install_review_workflow(db, include_emt=True)
    return {"emt": 6, "coo": 7, "emt2": 8}


async def _submitted(db, auths) -> dict[str, int]:
    ids = await _seed(db)
    await _seed_reviewers(db)
    head = ReviewService(auths["head"], db)
    payload = SelfEvalBatchSaveSchema(period_code="TEST-H2", dept_id=ids["dept_id"], items=ITEMS)
    await head.save_self_eval(data=payload)
    await head.submit_self_eval(data=payload)
    return ids


async def _initial_approved(db, auths) -> ScoreReviewModel:
    ids = await _submitted(db, auths)
    await ReviewService(auths["ops"], db).approve_initial_review(
        data=InitialReviewApproveSchema(period_code="TEST-H2", dept_id=ids["dept_id"], scores=SCORES)
    )
    return (await db.execute(select(ScoreReviewModel))).scalars().one()


def _indicators(row: ScoreReviewModel, adjust: dict[int, tuple[Decimal, str]] | None = None) -> list[ScoreIndicatorDetailSchema]:
    """按已生成的初审明细构造入参；`adjust` 以指标 ID 指定 (adjust_score, adjust_reason)。"""
    values = adjust or {}
    return [
        ScoreIndicatorDetailSchema(
            target_id=item.target_id,
            name=item.name,
            type=item.type,
            weight=item.weight,
            cap_score=item.cap_score,
            base_score=item.base_score,
            adjust_score=values.get(item.target_id, (Decimal("0"), ""))[0],
            adjust_reason=values.get(item.target_id, (Decimal("0"), ""))[1],
        )
        for item in _parse_indicator_details(row.indicator_details)
    ]


def _update(row: ScoreReviewModel, indicators=None, **overrides) -> ScoreReviewUpdateSchema:
    return ScoreReviewUpdateSchema(
        indicator_details=_indicators(row) if indicators is None else indicators,
        emt_adjust=overrides.get("emt", ScoreAdjustPairSchema()),
        team_adjust=overrides.get("team", ScoreAdjustPairSchema()),
        ai_adjust=overrides.get("ai", ScoreAdjustPairSchema()),
        ceo_adjust=overrides.get("ceo", ScoreAdjustPairSchema()),
    )


async def test_initial_review_requires_every_indicator_and_known_targets(db, auths) -> None:
    ids = await _submitted(db, auths)
    ops = ReviewService(auths["ops"], db)
    with pytest.raises(CustomException) as missing:
        await ops.approve_initial_review(
            data=InitialReviewApproveSchema(period_code="TEST-H2", dept_id=ids["dept_id"], scores=SCORES[:2])
        )
    assert "请为全部指标填写初审得分" in missing.value.msg
    with pytest.raises(CustomException) as unknown:
        await ops.approve_initial_review(
            data=InitialReviewApproveSchema(
                period_code="TEST-H2",
                dept_id=ids["dept_id"],
                scores=[*SCORES, {"contract_target_id": 999, "review_score": Decimal("1"), "review_note": ""}],
            )
        )
    assert "不属于该部门" in unknown.value.msg

    await ops.approve_initial_review(
        data=InitialReviewApproveSchema(period_code="TEST-H2", dept_id=ids["dept_id"], scores=SCORES)
    )
    audit = (
        await db.execute(
            select(AuditLogModel).where(
                AuditLogModel.target_type == "self_eval", AuditLogModel.operation_type == "approve"
            )
        )
    ).scalars().one()
    assert [entry["name"] for entry in audit.after_data["scores"]] == ["项目综合评价", "团队建设", "费用控制率"]


async def test_score_review_guards_initial_scores_and_requires_reasons(db, auths) -> None:
    row = await _initial_approved(db, auths)
    emt = ReviewService(_auth(6, "分管EMT", "emt"), db)

    tampered = _indicators(row)
    tampered[0].base_score = Decimal("120")
    with pytest.raises(CustomException) as base_changed:
        await emt.update_score_review(row.id, _update(row, tampered))
    assert "初审得分与权重不可在得分评审阶段修改" in base_changed.value.msg

    with pytest.raises(CustomException) as no_item_reason:
        await emt.update_score_review(
            row.id, _update(row, _indicators(row, {101: (Decimal("2"), "")}))
        )
    assert "必须填写调整原因" in no_item_reason.value.msg

    with pytest.raises(CustomException) as no_total_reason:
        await emt.update_score_review(
            row.id, _update(row, emt=ScoreAdjustPairSchema(value=Decimal("1"), reason=""))
        )
    assert "总体调整分数后必须填写调整原因" in no_total_reason.value.msg

    # 只提交一个指标的校正：其余指标保留原值，不被清空。
    saved = await emt.update_score_review(
        row.id, _update(row, _indicators(row, {101: (Decimal("2"), "重点交付提前完成")}))
    )
    assert saved.indicator_details[0].adjust_score == Decimal("2.00")
    assert saved.indicator_details[1].adjust_score == Decimal("0.00")
    assert saved.final_score == Decimal("90.80")  # 90 + 2×40%

    audit = (
        await db.execute(
            select(AuditLogModel).where(
                AuditLogModel.target_type == "score_review", AuditLogModel.operation_type == "update"
            )
        )
    ).scalars().first()
    assert audit.before_data["final_score"] == "90.00"
    assert audit.after_data["indicators"][0]["adjust_reason"] == "重点交付提前完成"
    history = await ReviewService(auths["ops"], db).score_review_history(row.id)
    assert [entry.action for entry in history] == ["adjust"]
    assert history[0].operator_name == "分管EMT"


async def test_score_review_stage_owner_and_finalized_lock(db, auths) -> None:
    row = await _initial_approved(db, auths)
    emt = ReviewService(_auth(6, "分管EMT", "emt"), db)
    coo = ReviewService(_auth(7, "COO", "coo"), db)

    with pytest.raises(CustomException):
        await coo.update_score_review(row.id, _update(row))
    with pytest.raises(CustomException):
        await ReviewService(_auth(8, "其他EMT", "emt"), db).update_score_review(row.id, _update(row))

    await emt.approve_score_review(row.id)
    with pytest.raises(CustomException):
        await emt.update_score_review(row.id, _update(row))
    # 方案 §4.7.2：COO 轮同样可以逐项校正，不只是 CEO 加减分。
    saved = await coo.update_score_review(
        row.id, _update(row, _indicators(row, {102: (Decimal("-1"), "培训证据不足")}))
    )
    assert saved.review_stage == "coo"
    await coo.approve_score_review(row.id)
    with pytest.raises(CustomException) as locked:
        await coo.update_score_review(row.id, _update(row))
    assert "分数不可回退" in locked.value.msg


async def test_score_review_reject_restores_self_eval_and_traces_reason(db, auths) -> None:
    row = await _initial_approved(db, auths)
    emt = ReviewService(_auth(6, "分管EMT", "emt"), db)
    with pytest.raises(CustomException):
        await emt.reject_score_review(row.id, "")

    await emt.reject_score_review(row.id, "完成情况说明需补充验收材料")
    evals = (await db.execute(select(SelfEvalModel))).scalars().all()
    assert {item.status for item in evals} == {"rejected"}
    assert {item.reject_reason for item in evals} == {"完成情况说明需补充验收材料"}
    history = await ReviewService(auths["ops"], db).score_review_history(row.id)
    reject = next(entry for entry in history if entry.action == "reject")
    assert reject.reason == "完成情况说明需补充验收材料"


async def test_presentation_judges_are_unique_and_dept_scoped(db, auths) -> None:
    ids = await _seed(db)
    await _seed_reviewers(db)
    emt = ReviewService(_auth(6, "分管EMT", "emt"), db)
    judges = [
        {"judge_name": "评委甲", "score1": Decimal("90"), "score2": Decimal("80"), "score3": Decimal("70")},
        {"judge_name": "评委甲", "score1": Decimal("80"), "score2": Decimal("80"), "score3": Decimal("80")},
    ]
    with pytest.raises(CustomException) as duplicated:
        await emt.save_presentation_score(
            data=PresentationSaveSchema(period_code="TEST-H2", dept_id=ids["dept_id"], judge_scores=judges)
        )
    assert "评委不能重复" in duplicated.value.msg

    saved = await emt.save_presentation_score(
        data=PresentationSaveSchema(
            period_code="TEST-H2",
            dept_id=ids["dept_id"],
            judge_scores=[judges[0], {**judges[1], "judge_name": "评委乙"}],
            overall_comment="整体达成",
        )
    )
    assert saved.final_score == Decimal("80.00")  # (85 + 80 + 75) / 3
    with pytest.raises(CustomException):
        await ReviewService(_auth(8, "其他EMT", "emt"), db).save_presentation_score(
            data=PresentationSaveSchema(period_code="TEST-H2", dept_id=ids["dept_id"], judge_scores=[judges[0]])
        )
    await emt.save_presentation_score(
        data=PresentationSaveSchema(period_code="TEST-H2", dept_id=ids["dept_id"], judge_scores=[{"judge_name": "评委丙", "score1": Decimal("90"), "score2": Decimal("90"), "score3": Decimal("90")}])
    )
    audits = (
        await db.execute(
            select(AuditLogModel).where(AuditLogModel.target_type == "presentation_score")
        )
    ).scalars().all()
    assert audits[-1].before_data["final_score"] == "80.00"
    assert audits[-1].after_data["final_score"] == "90.00"


async def test_inbox_projects_initial_review_todo_for_ops(db, auths) -> None:
    """P7.3：自评提交后运营的待办由自评状态投影，不再依赖流程实例。"""
    ids = await _submitted(db, auths)
    ops = _auth(1, "运营", "president_office_ops")
    service = InboxService(ops, db, role_codes={"president_office_ops"})

    page = await service.page(KIND_TODO, page_no=1, page_size=20)
    assert {item.biz_type for item in page.items} == {"initial_review"}
    item = page.items[0]
    assert (item.dept_id, item.period_id) == (ids["dept_id"], ids["period_id"])
    assert item.title == "室内BU 指标自评初审"
    assert (await service.counts()).todo == page.total == 1

    detail = await service.detail("initial_review", 100011)
    assert detail.item.biz_type == "initial_review"
    summary = {field.label: field.value for field in detail.summary}
    assert summary["业务类型"] == "initial_review"
    assert summary["当前节点"] == "总裁办运营初审"
    assert summary["当前轮次"] == "第 1 轮"
