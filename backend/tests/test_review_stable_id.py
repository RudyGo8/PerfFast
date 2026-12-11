"""评价域：合约指标稳定 ID 贯通 + 初审计分口径。

业务约束：
- 自评/初审以 `biz_contract_target.id` 为定位键（同名指标不得串行）；
- 初审总分 = Σ(单项分×权重)/Σ权重（权重被去掉后同比还原回 100%）；
- 「不含团队管理指标得分」剔除团队类指标后按剩余权重同比还原；
- 初审单项分不得超过赋分上限。
"""

from datetime import UTC, datetime
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.api.v1.routers  # noqa: F401  SQLAlchemy relationship registration
from app.core.base_model import MappedBase
from app.core.base_schema import AuthSchema, CoreUserSchema
from app.core.exceptions import CustomException
from app.modules.perf.contract.model import ContractModel, ContractTargetModel
from app.modules.perf.org.model import DeptProfileModel
from app.modules.perf.period.model import PeriodModel
from app.modules.perf.review.model import SelfEvalModel, SelfEvalRecordModel
from app.modules.perf.review.schema import (
    InitialReviewApproveSchema,
    SelfEvalBatchSaveSchema,
)
from app.modules.perf.review.service import (
    ReviewService,
    calculate_no_team_total,
    calculate_normalized_total,
)
from app.modules.system.dept.model import DeptModel
from app.modules.system.role.model import RoleModel
from app.modules.system.user.model import UserModel, UserRolesModel
from tests.review_workflow_support import install_review_workflow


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
def ops_auth():
    """初审资格按业务角色校验，管理员不能绕过：用总裁办运营身份执行。"""
    return AuthSchema(
        user=CoreUserSchema(id=1),
        identity={"kind": "role", "role_code": "president_office_ops", "dept_id": None},
    )


@pytest.fixture
def head_auth():
    """提交自评由被考核人/乙方办理（1210 评审：运营/管理员只能保存草稿）。"""
    return AuthSchema(
        user=CoreUserSchema(id=2),
        identity={"kind": "dept", "role_code": "dept_head", "dept_id": 11},
    )


async def _mark_uploaded(db) -> None:
    record = (await db.execute(select(SelfEvalRecordModel))).scalars().first()
    assert record is not None
    record.finance_uploaded = True
    record.hrbp_uploaded = True
    await db.flush()


async def _seed(db) -> dict[str, int]:
    db.add(PeriodModel(id=1, period_code="TEST-H2", name="2026年下半年", is_current=True))
    db.add_all([
        UserModel(id=1, username="ops", name="运营", password="unused"),
        UserModel(id=2, username="head", name="被考核人", password="unused"),
    ])
    db.add_all([
        RoleModel(id=1, name="总裁办运营", code="president_office_ops", duty_code="president_office_ops"),
        RoleModel(id=2, name="被考核人", code="dept_head", duty_code="dept_head"),
    ])
    db.add_all([UserRolesModel(user_id=1, role_id=1), UserRolesModel(user_id=2, role_id=2)])
    db.add(DeptModel(id=11, name="室内BU", code="D001", status=0))
    db.add(DeptProfileModel(dept_id=11, dept_type="经营体", head_id=2))
    db.add(
        ContractModel(
            id=1,
            period_id=1,
            dept_id=11,
            dept_name="室内BU",
            approval_status="ceo_approved",
            sign_status="both_signed",
            evaluation_launched_at=datetime.now(UTC),
        )
    )
    # 同名指标两条（不同明细 ID），验证按名称定位会串行、按稳定 ID 不会
    targets = [
        ContractTargetModel(id=101, contract_id=1, seq=1, index_name="项目综合评价", index_type="战略指标", weight=Decimal("50"), cap_score=Decimal("120")),
        ContractTargetModel(id=102, contract_id=1, seq=2, index_name="项目综合评价", index_type="团队管理指标", weight=Decimal("10"), cap_score=Decimal("100")),
        ContractTargetModel(id=103, contract_id=1, seq=3, index_name="交付及时率", index_type="业务指标", weight=Decimal("40"), cap_score=Decimal("110")),
    ]
    db.add_all(targets)
    await db.flush()
    await install_review_workflow(db)
    return {"dept_id": 11, "target_a": 101, "target_b": 102, "target_c": 103}


def test_normalized_total_restores_removed_weight() -> None:
    # 权重合计 90（去掉了一条 10% 的无实际考核内容指标）→ 按 90 归一，等价还原到 100%
    assert calculate_normalized_total([(Decimal("90"), Decimal("50")), (Decimal("80"), Decimal("40"))]) == Decimal("85.55555555555555555555555556")


def test_no_team_total_excludes_team_indicators() -> None:
    pairs = [
        (Decimal("90"), Decimal("50"), "战略指标"),
        (Decimal("70"), Decimal("10"), "团队管理指标"),
        (Decimal("80"), Decimal("40"), "业务指标"),
    ]
    # (90×50 + 80×40) / 90 = 85.555…
    assert calculate_no_team_total(pairs).quantize(Decimal("0.01")) == Decimal("85.56")


async def test_self_eval_is_located_by_stable_target_id(db, ops_auth) -> None:
    ids = await _seed(db)
    service = ReviewService(ops_auth, db)

    listing = await service.list_self_eval(period_code="TEST-H2", dept_id=ids["dept_id"])
    targets_in_order = [item.contract_target_id for group in listing.groups for item in group.items]
    assert targets_in_order == [101, 102, 103]

    await service.save_self_eval(
        data=SelfEvalBatchSaveSchema(
            period_code="TEST-H2",
            dept_id=ids["dept_id"],
            items=[
                {"contract_target_id": 101, "progress_grade": "completed", "completion_description": "第一条同名指标"},
                {"contract_target_id": 102, "progress_grade": "planning", "completion_description": "第二条同名指标"},
            ],
        )
    )

    rows = (await db.execute(select(SelfEvalModel).order_by(SelfEvalModel.contract_target_id))).scalars().all()
    assert len(rows) == 2
    assert rows[0].contract_target_id == 101 and rows[0].completion_description == "第一条同名指标"
    assert rows[1].contract_target_id == 102 and rows[1].completion_description == "第二条同名指标"
    assert rows[0].cap_score == Decimal("120.00")


async def test_initial_review_computes_total_and_no_team_score(db, ops_auth, head_auth) -> None:
    ids = await _seed(db)
    service = ReviewService(ops_auth, db)
    head = ReviewService(head_auth, db)

    await head.save_self_eval(
        data=SelfEvalBatchSaveSchema(
            period_code="TEST-H2",
            dept_id=ids["dept_id"],
            items=[
                {"contract_target_id": 101, "actual_value": "完成", "progress_grade": "completed", "completion_description": "完成"},
                {"contract_target_id": 102, "actual_value": "完成", "progress_grade": "steady_progress", "completion_description": "完成"},
                {"contract_target_id": 103, "actual_value": "完成", "progress_grade": "final_stage", "completion_description": "完成"},
            ],
        )
    )
    await _mark_uploaded(db)
    await head.submit_self_eval(
        data=SelfEvalBatchSaveSchema(
            period_code="TEST-H2",
            dept_id=ids["dept_id"],
            items=[
                {"contract_target_id": 101, "actual_value": "完成", "progress_grade": "completed", "completion_description": "完成"},
                {"contract_target_id": 102, "actual_value": "完成", "progress_grade": "steady_progress", "completion_description": "完成"},
                {"contract_target_id": 103, "actual_value": "完成", "progress_grade": "final_stage", "completion_description": "完成"},
            ],
        )
    )

    group = (await service.list_initial_review(period_code="TEST-H2"))[0]
    assert group.total_weight == Decimal("100.00")

    await service.approve_initial_review(
        data=InitialReviewApproveSchema(
            period_code="TEST-H2",
            dept_id=ids["dept_id"],
            scores=[
                {"contract_target_id": 101, "review_score": Decimal("90"), "review_note": "优秀"},
                {"contract_target_id": 102, "review_score": Decimal("70"), "review_note": ""},
                {"contract_target_id": 103, "review_score": Decimal("80"), "review_note": ""},
            ],
        )
    )

    detail = await service.get_score_review(id=(await service.page_score_review(1, 10, _Search())).items[0].id)
    assert detail.total_score == Decimal("84.00")  # (90×50 + 70×10 + 80×40) / 100
    assert detail.no_team_score == Decimal("85.56")  # 剔除团队指标后按 90 权重还原
    assert detail.final_score == Decimal("84.00")
    assert [(item.target_id, item.cap_score) for item in detail.indicator_details] == [
        (101, Decimal("120.00")),
        (102, Decimal("100.00")),
        (103, Decimal("110.00")),
    ]


class _Search:
    period_code = "TEST-H2"
    dept_id = None
    stage = None
    keyword = None


async def test_initial_review_rejects_score_above_cap(db, ops_auth, head_auth) -> None:
    ids = await _seed(db)
    service = ReviewService(ops_auth, db)
    head = ReviewService(head_auth, db)
    await head.save_self_eval(
        data=SelfEvalBatchSaveSchema(
            period_code="TEST-H2",
            dept_id=ids["dept_id"],
            items=[{"contract_target_id": 102, "actual_value": "完成", "progress_grade": "completed", "completion_description": "完成"}],
        )
    )
    await _mark_uploaded(db)
    await head.submit_self_eval(
        data=SelfEvalBatchSaveSchema(
            period_code="TEST-H2",
            dept_id=ids["dept_id"],
            items=[{"contract_target_id": 102, "actual_value": "完成", "progress_grade": "completed", "completion_description": "完成"}],
        )
    )
    with pytest.raises(CustomException):
        await service.approve_initial_review(
            data=InitialReviewApproveSchema(
                period_code="TEST-H2",
                dept_id=ids["dept_id"],
                scores=[{"contract_target_id": 102, "review_score": Decimal("101"), "review_note": ""}],
            )
        )
