"""P7.6 跨部门互评：真实配置、互评任务、提交、结果计分与汇总权重。"""

from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.base_model import MappedBase
from app.core.base_schema import AuthSchema, CoreUserSchema
from app.core.exceptions import CustomException
from app.modules.perf.org.model import DeptProfileModel
from app.modules.perf.review.model import PerfSummaryRuleModel
from app.modules.perf.review.schema import (
    CrossDimensionScoreSchema,
    CrossReviewConfigUpdateSchema,
    CrossReviewDimensionSchema,
    CrossReviewMatrixRowSchema,
    CrossReviewSubmitSchema,
    SummaryRuleConfigSchema,
)
from app.modules.perf.review.service import (
    CROSS_REVIEW_DIMENSIONS,
    ReviewService,
    SummaryService,
    _cross_aggregate,
    _cross_scores,
)
from app.modules.system.dept.model import DeptModel
from app.modules.system.user.model import UserModel, UserRolesModel
from tests.test_review_self_eval_p72 import _auth, _seed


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


def _admin_auth() -> AuthSchema:
    return AuthSchema(user=CoreUserSchema(id=99, name="管理员"), is_admin=True)


def _dimensions() -> list[CrossReviewDimensionSchema]:
    return [
        CrossReviewDimensionSchema(code=item.code, name=item.name, description=item.description, weight=item.weight)
        for item in CROSS_REVIEW_DIMENSIONS
    ]


def _scores(value: float) -> list[CrossDimensionScoreSchema]:
    return [CrossDimensionScoreSchema(code=item.code, score=value) for item in CROSS_REVIEW_DIMENSIONS]


async def _seed_depts(db) -> None:
    """在 P7.2 夹具的部门 11 之外补两个部门，并给部门 12 配一个负责人。"""
    await _seed(db)
    db.add_all(
        [
            DeptModel(id=12, name="室外BU", code="D002", status=0),
            DeptModel(id=13, name="研发中心", code="D003", status=0),
        ]
    )
    db.add_all(
        [
            DeptProfileModel(dept_id=12, dept_type="经营体", head_id=20, head_name="室外负责人"),
            DeptProfileModel(dept_id=13, dept_type="非经营体-有战略指标", head_name="研发负责人"),
        ]
    )
    db.add(UserModel(id=20, username="head12", name="室外负责人", password="unused", status=0))
    db.add(UserRolesModel(user_id=20, role_id=2))
    await db.flush()


async def _seed_rule(db, contract: str = "50") -> None:
    """汇总规则：合约与述职权重合计 90%，与互评 10% 合计 100%。"""
    if await db.scalar(select(PerfSummaryRuleModel.id).where(PerfSummaryRuleModel.period_id == 1)) is not None:
        return
    db.add(
        PerfSummaryRuleModel(
            period_id=1,
            contract_weight=Decimal(contract),
            goal_weight=Decimal("20"),
            team_weight=Decimal("10"),
            ai_weight=Decimal("10"),
        )
    )
    await db.flush()


async def _enable(db, matrix: list[CrossReviewMatrixRowSchema], **overrides) -> None:
    await _seed_rule(db)
    payload = CrossReviewConfigUpdateSchema(
        period_code="TEST-H2",
        enabled=True,
        peer_weight=10,
        anonymous=True,
        trim_extremes=True,
        dimensions=_dimensions(),
        matrix=matrix,
    )
    for key, value in overrides.items():
        setattr(payload, key, value)
    await ReviewService(_admin_auth(), db).save_cross_review_config(payload)


async def test_cross_config_defaults_to_disabled_without_relations(db) -> None:
    await _seed_depts(db)
    service = ReviewService(_admin_auth(), db)

    config = await service.get_cross_review_config()
    assert config.period_code == "TEST-H2"
    assert config.configured is False
    assert config.enabled is False
    assert config.peer_weight == 0
    assert [dept.name for dept in config.depts] == ["室内BU", "室外BU", "研发中心"]
    assert sum(item.weight for item in config.dimensions) == 100
    assert all(not row.target_ids for row in config.matrix)

    # 未配置汇总权重时不能开启；关闭状态下保存的权重固定为 0
    with pytest.raises(CustomException):
        await service.save_cross_review_config(
            CrossReviewConfigUpdateSchema(
                period_code="TEST-H2",
                enabled=True,
                peer_weight=10,
                dimensions=_dimensions(),
                matrix=[CrossReviewMatrixRowSchema(rater_id=11, target_ids=[12])],
            )
        )
    await _seed_rule(db)
    with pytest.raises(CustomException):
        await service.save_cross_review_config(
            CrossReviewConfigUpdateSchema(
                period_code="TEST-H2",
                enabled=True,
                peer_weight=20,
                dimensions=_dimensions(),
                matrix=[CrossReviewMatrixRowSchema(rater_id=11, target_ids=[12])],
            )
        )
    disabled = await service.save_cross_review_config(
        CrossReviewConfigUpdateSchema(
            period_code="TEST-H2",
            enabled=False,
            peer_weight=10,
            dimensions=_dimensions(),
            matrix=[CrossReviewMatrixRowSchema(rater_id=11, target_ids=[12])],
        )
    )
    assert disabled.peer_weight == 0

    saved = await service.save_cross_review_config(
        CrossReviewConfigUpdateSchema(
            period_code="TEST-H2",
            enabled=True,
            peer_weight=10,
            anonymous=False,
            trim_extremes=False,
            dimensions=_dimensions(),
            matrix=[
                CrossReviewMatrixRowSchema(rater_id=11, target_ids=[12, 13, 11]),
                CrossReviewMatrixRowSchema(rater_id=12, target_ids=[11]),
                CrossReviewMatrixRowSchema(rater_id=13, target_ids=[999]),
            ],
        )
    )
    assert saved.configured is True
    assert saved.enabled is True
    assert saved.peer_weight == 10
    assert saved.anonymous is False
    assert saved.trim_extremes is False
    # 自评与不存在的部门都被剔除，未配置的评价部门补空行
    assert [row.target_ids for row in saved.matrix] == [[12, 13], [11], []]

    reloaded = await ReviewService(_admin_auth(), db).get_cross_review_config("TEST-H2")
    assert reloaded.enabled is True
    assert reloaded.peer_weight == 10
    assert [row.target_ids for row in reloaded.matrix] == [[12, 13], [11], []]


async def test_cross_config_rejects_invalid_payloads(db) -> None:
    await _seed_depts(db)
    with pytest.raises(CustomException):
        await ReviewService(AuthSchema(user=CoreUserSchema(id=1, name="运营")), db).get_cross_review_config()

    service = ReviewService(_admin_auth(), db)
    # 开启但没有任何互评关系
    with pytest.raises(CustomException):
        await service.save_cross_review_config(
            CrossReviewConfigUpdateSchema(
                period_code="TEST-H2",
                enabled=True,
                dimensions=_dimensions(),
                matrix=[],
            )
        )
    # 维度编码重复
    with pytest.raises(CustomException):
        await service.save_cross_review_config(
            CrossReviewConfigUpdateSchema(
                period_code="TEST-H2",
                enabled=True,
                dimensions=[CrossReviewDimensionSchema(code="x", name="x", weight=50)] * 2,
                matrix=[CrossReviewMatrixRowSchema(rater_id=11, target_ids=[12])],
            )
        )
    with pytest.raises(CustomException):
        await service.save_cross_review_config(
            CrossReviewConfigUpdateSchema(
                period_code="TEST-H2",
                enabled=True,
                dimensions=[CrossReviewDimensionSchema(code="x", name="x", weight=90)],
                matrix=[CrossReviewMatrixRowSchema(rater_id=11, target_ids=[12])],
            )
        )


async def test_workspace_tasks_submit_and_results(db) -> None:
    await _seed_depts(db)
    head = ReviewService(_auth(2, "被考核人", "dept_head", kind="dept", dept_id=11), db)

    disabled = await head.get_cross_review_workspace("TEST-H2")
    assert disabled.enabled is False
    assert disabled.tasks == []
    assert disabled.can_configure is False

    await _enable(
        db,
        [CrossReviewMatrixRowSchema(rater_id=11, target_ids=[12, 13]), CrossReviewMatrixRowSchema(rater_id=12, target_ids=[11])],
    )
    workspace = await head.get_cross_review_workspace("TEST-H2")
    assert workspace.enabled is True
    assert workspace.peer_weight == 10
    assert workspace.stats.relations == 2
    assert workspace.stats.expected == 2
    assert workspace.stats.submitted == 0
    assert [task.rater_name for task in workspace.tasks] == ["室内BU"]
    assert [(target.dept_id, target.submitted) for target in workspace.tasks[0].targets] == [(12, False), (13, False)]
    # 被考核人只看得到本部门作为被评方的结果
    assert [result.dept_id for result in workspace.results] == [11]
    assert workspace.results[0].expected_count == 1

    result = await head.submit_cross_review(
        CrossReviewSubmitSchema(period_code="TEST-H2", rater_id=11, dept_id=12, dimension_scores=_scores(80), remark="响应及时")
    )
    assert result["success"] is True
    assert result["score"] == 80

    after = await head.get_cross_review_workspace("TEST-H2")
    target = after.tasks[0].targets[0]
    assert target.submitted is True
    assert target.score == 80
    assert target.remark == "响应及时"
    assert after.stats.submitted == 1

    # 同一被评部门不可重复提交；不在关系内、缺维度、越权提交都被拒绝
    with pytest.raises(CustomException):
        await head.submit_cross_review(
            CrossReviewSubmitSchema(period_code="TEST-H2", rater_id=11, dept_id=12, dimension_scores=_scores(90))
        )
    with pytest.raises(CustomException):
        await head.submit_cross_review(
            CrossReviewSubmitSchema(period_code="TEST-H2", rater_id=11, dept_id=11, dimension_scores=_scores(90))
        )
    with pytest.raises(CustomException):
        await head.submit_cross_review(
            CrossReviewSubmitSchema(
                period_code="TEST-H2",
                rater_id=11,
                dept_id=13,
                dimension_scores=[CrossDimensionScoreSchema(code=CROSS_REVIEW_DIMENSIONS[0].code, score=90)],
            )
        )
    with pytest.raises(CustomException):
        await head.submit_cross_review(
            CrossReviewSubmitSchema(period_code="TEST-H2", rater_id=12, dept_id=11, dimension_scores=_scores(90))
        )

    admin_view = await ReviewService(_admin_auth(), db).get_cross_review_workspace("TEST-H2")
    assert admin_view.can_configure is True
    assert [item.dept_id for item in admin_view.results] == [11, 12, 13]
    outdoor = next(item for item in admin_view.results if item.dept_id == 12)
    assert outdoor.submitted_count == 1
    assert outdoor.score == 80
    assert outdoor.details is not None
    assert outdoor.details[0].rater_dept_name == "室内BU"
    assert outdoor.details[0].reviewer_name == "被考核人"


async def test_results_anonymity_and_role_scope(db) -> None:
    await _seed_depts(db)
    await _enable(
        db,
        [CrossReviewMatrixRowSchema(rater_id=11, target_ids=[12]), CrossReviewMatrixRowSchema(rater_id=12, target_ids=[11])],
    )
    await ReviewService(_auth(2, "被考核人", "dept_head", kind="dept", dept_id=11), db).submit_cross_review(
        CrossReviewSubmitSchema(period_code="TEST-H2", rater_id=11, dept_id=12, dimension_scores=_scores(70))
    )
    outdoor_head = ReviewService(_auth(20, "室外负责人", "dept_head", kind="dept", dept_id=12), db)

    anonymous = await outdoor_head.get_cross_review_workspace("TEST-H2")
    assert [item.dept_id for item in anonymous.results] == [12]
    assert anonymous.results[0].score == 70
    assert anonymous.results[0].details is None
    # 被评部门负责人没有评价任务（12 没有出向关系目标之外的任务）但有本部门结果
    assert [task.rater_id for task in anonymous.tasks] == [12]

    await _enable(
        db,
        [CrossReviewMatrixRowSchema(rater_id=11, target_ids=[12]), CrossReviewMatrixRowSchema(rater_id=12, target_ids=[11])],
        anonymous=False,
    )
    named = await outdoor_head.get_cross_review_workspace("TEST-H2")
    assert named.results[0].details is not None
    assert named.results[0].details[0].reviewer_name == "被考核人"

    with pytest.raises(CustomException):
        await ReviewService(_auth(1, "运营", "president_office_ops"), db).get_cross_review_workspace("TEST-H2")


async def test_dimensions_locked_after_submission(db) -> None:
    await _seed_depts(db)
    await _enable(db, [CrossReviewMatrixRowSchema(rater_id=11, target_ids=[12])])
    await ReviewService(_auth(2, "被考核人", "dept_head", kind="dept", dept_id=11), db).submit_cross_review(
        CrossReviewSubmitSchema(period_code="TEST-H2", rater_id=11, dept_id=12, dimension_scores=_scores(60))
    )
    service = ReviewService(_admin_auth(), db)
    # 权重可调，维度不能增删
    reweighted = _dimensions()
    reweighted[0].weight += 1
    reweighted[1].weight -= 1
    saved = await service.save_cross_review_config(
        CrossReviewConfigUpdateSchema(
            period_code="TEST-H2",
            enabled=True,
            peer_weight=10,
            dimensions=reweighted,
            matrix=[CrossReviewMatrixRowSchema(rater_id=11, target_ids=[12])],
        )
    )
    assert saved.dimensions[0].weight == reweighted[0].weight
    with pytest.raises(CustomException):
        await service.save_cross_review_config(
            CrossReviewConfigUpdateSchema(
                period_code="TEST-H2",
                enabled=True,
                peer_weight=10,
                dimensions=_dimensions()[:3] + [CrossReviewDimensionSchema(code="extra", name="新增维度", weight=20)],
                matrix=[CrossReviewMatrixRowSchema(rater_id=11, target_ids=[12])],
            )
        )


async def test_summary_rule_must_total_100_with_cross_weight(db) -> None:
    await _seed_depts(db)
    await _enable(db, [CrossReviewMatrixRowSchema(rater_id=11, target_ids=[12])])
    service = SummaryService(_admin_auth(), db)
    with pytest.raises(CustomException):
        await service.save_rule(
            SummaryRuleConfigSchema(
                period_id=1,
                contract_weight=Decimal("60"),
                goal_weight=Decimal("20"),
                team_weight=Decimal("10"),
                ai_weight=Decimal("10"),
            )
        )
    saved = await service.save_rule(
        SummaryRuleConfigSchema(
            period_id=1,
            contract_weight=Decimal("50"),
            goal_weight=Decimal("20"),
            team_weight=Decimal("10"),
            ai_weight=Decimal("10"),
        )
    )
    assert saved.contract_weight == Decimal("50")


async def test_global_summary_rule_respects_cross_weight(db) -> None:
    """没有本周期规则时，全局默认规则与互评权重同样合计 100%。"""
    await _seed_depts(db)
    summary = SummaryService(_admin_auth(), db)
    await summary.save_rule(
        SummaryRuleConfigSchema(
            contract_weight=Decimal("50"),
            goal_weight=Decimal("20"),
            team_weight=Decimal("10"),
            ai_weight=Decimal("10"),
        )
    )
    await ReviewService(_admin_auth(), db).save_cross_review_config(
        CrossReviewConfigUpdateSchema(
            period_code="TEST-H2",
            enabled=True,
            peer_weight=10,
            dimensions=_dimensions(),
            matrix=[CrossReviewMatrixRowSchema(rater_id=11, target_ids=[12])],
        )
    )
    with pytest.raises(CustomException):
        await summary.save_rule(
            SummaryRuleConfigSchema(
                contract_weight=Decimal("60"),
                goal_weight=Decimal("20"),
                team_weight=Decimal("10"),
                ai_weight=Decimal("10"),
            )
        )


def test_cross_aggregate_trims_extremes_with_five_reviewers() -> None:
    dimensions = _dimensions()
    scores = [{item.code: value for item in dimensions} for value in (60, 70, 80, 90, 100)]
    total, averages, trimmed = _cross_aggregate(scores, dimensions, trim_extremes=True)
    assert trimmed is True
    assert total == 80
    assert averages[dimensions[0].code] == 80

    total, _averages, trimmed = _cross_aggregate(scores[:4], dimensions, trim_extremes=True)
    assert trimmed is False
    assert total == 75

    # 历史等级记录没有百分制得分，不计入
    assert _cross_scores([{"dimensionId": "delivery_quality", "grade": "good"}]) == {}
    assert _cross_aggregate([{}], dimensions, trim_extremes=True) == (None, {}, False)


async def test_presentation_import_accepts_csv(db) -> None:
    await _seed_depts(db)
    service = ReviewService(_admin_auth(), db)
    contents = (
        "述职人,部门,签约组织,目标达成分,目标达成分(去极值),组织与团队建设分,"
        "组织与团队建设分(去极值),AI建设分,AI建设分(去极值),备注\n"
        "室内负责人,室内BU,室内BU,90,91,80,81,70,71,CSV 导入\n"
    ).encode()
    result = await service.import_presentation_scores(contents, period_code="TEST-H2")
    assert result.created == 1
    assert result.updated == 0
    assert not result.skipped
