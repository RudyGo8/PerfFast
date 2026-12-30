"""P8 组织绩效汇总：稳定关联、详情、校验、并行核定与冻结快照。

覆盖需求 M08：
- 重算时固化合约/评价结果稳定关联，后续上游变化不改写已核定结果；
- 详情返回合约、指标级评价结果、校验异常与历史版本；
- 校验能发现权重合计、评价完成度、赋分区间、调整原因、归档快照等问题；
- COO/CEO 核定可并行，归档要求双方完成，并生成不可变版本快照。
"""

from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.api.v1.routers  # noqa: F401  SQLAlchemy relationship registration
from app.core.base_model import MappedBase
from app.core.base_schema import AuthSchema, CoreUserSchema
from app.modules.perf.contract.model import ContractModel, ContractTargetModel, ContractVersionModel
from app.modules.perf.contract.workflow import STATUS_CEO_APPROVED
from app.modules.perf.org.model import DeptProfileModel
from app.modules.perf.performance.service import (
    ANOMALY_ADJUST_REASON_MISSING,
    ANOMALY_ARCHIVE_WITHOUT_SNAPSHOT,
    ANOMALY_WEIGHT_SUM_INVALID,
    PerformanceService,
)
from app.modules.perf.period.model import PeriodModel
from app.modules.perf.review.model import (
    CrossReviewConfigModel,
    CrossReviewModel,
    PerfSummaryModel,
    PerfSummaryRuleModel,
    PresentationScoreModel,
    ScoreReviewModel,
    SelfEvalModel,
)
from app.modules.perf.review.schema import SummaryCalibrateSchema, SummaryCeoReviewSchema, SummaryQueryParam
from app.modules.perf.review.service import SummaryService
from app.modules.system.dept.model import DeptModel
from app.modules.system.role.model import RoleModel
from app.modules.system.user.model import UserModel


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
def super_auth():
    return AuthSchema(user=CoreUserSchema(id=1, is_superuser=True))


async def _seed(db) -> None:
    db.add(PeriodModel(id=1, period_code="26H1", name="26H1", is_current=True, status=0))
    for dept_id, code in [(11, "D001"), (12, "D002")]:
        db.add(DeptModel(id=dept_id, name=f"部门{code}", code=code, status=0))
        db.add(DeptProfileModel(dept_id=dept_id, dept_type="一级部门"))
    contract = ContractModel(
        id=1,
        period_id=1,
        dept_id=11,
        dept_name="部门D001",
        owner_name="负责人",
        approval_status=STATUS_CEO_APPROVED,
        sign_status="both_signed",
        version_no=1,
    )
    db.add(contract)
    await db.flush()
    target_a = ContractTargetModel(id=1, contract_id=1, seq=1, index_name="指标A", index_type="业务指标", weight=Decimal("60"), source="library", index_library_uuid="lib-a")
    target_b = ContractTargetModel(id=2, contract_id=1, seq=2, index_name="指标B", index_type="团队管理指标", weight=Decimal("40"), source="manual")
    db.add_all([target_a, target_b])
    db.add(
        ContractVersionModel(
            contract_id=1,
            version_no=1,
            version_type="signed",
            snapshot_origin="signing",
            snapshot={"targets": []},
            operator_name="负责人",
        )
    )
    score = ScoreReviewModel(
        id=1,
        period_id=1,
        dept_id=11,
        dept_name="部门D001",
        status="finalized",
        review_stage="finalized",
        total_score=Decimal("90"),
        no_team_score=Decimal("95"),
        final_score=Decimal("90"),
        indicator_details=[
            {"target_id": 1, "name": "指标A", "type": "业务指标", "weight": "60", "base_score": "90", "adjust_score": "0"},
            {"target_id": 2, "name": "指标B", "type": "团队管理指标", "weight": "40", "base_score": "85", "adjust_score": "0"},
        ],
    )
    presentation = PresentationScoreModel(
        id=1,
        period_id=1,
        dept_id=11,
        dept_name="部门D001",
        status="submitted",
        goal_trimmed_score=Decimal("80"),
        team_trimmed_score=Decimal("85"),
        ai_trimmed_score=Decimal("75"),
        final_score=Decimal("80"),
    )
    score_b = ScoreReviewModel(
        id=2,
        period_id=1,
        dept_id=12,
        dept_name="部门D002",
        status="finalized",
        review_stage="finalized",
        total_score=Decimal("70"),
        no_team_score=Decimal("70"),
        final_score=Decimal("70"),
    )
    presentation_b = PresentationScoreModel(
        id=2,
        period_id=1,
        dept_id=12,
        dept_name="部门D002",
        status="submitted",
        goal_trimmed_score=Decimal("70"),
        team_trimmed_score=Decimal("70"),
        ai_trimmed_score=Decimal("70"),
        final_score=Decimal("70"),
    )
    # P7 `contract-evaluation/v1` 以自评行为入口组装部门评价结果；P8 汇总只消费契约
    db.add_all(
        [
            SelfEvalModel(
                id=1,
                period_id=1,
                dept_id=11,
                dept_name="部门D001",
                contract_target_id=1,
                index_name="指标A",
                index_category="业务指标",
                weight=Decimal("60"),
                sort_order=1,
                self_score=Decimal("90"),
                status="submitted",
            ),
            SelfEvalModel(
                id=2,
                period_id=1,
                dept_id=11,
                dept_name="部门D001",
                contract_target_id=2,
                index_name="指标B",
                index_category="团队管理指标",
                weight=Decimal("40"),
                sort_order=2,
                self_score=Decimal("85"),
                status="submitted",
            ),
            SelfEvalModel(
                id=3,
                period_id=1,
                dept_id=12,
                dept_name="部门D002",
                index_name="指标C",
                index_category="业务指标",
                weight=Decimal("100"),
                sort_order=1,
                self_score=Decimal("70"),
                status="submitted",
            ),
        ]
    )
    db.add_all([score, presentation, score_b, presentation_b])
    db.add(
        PerfSummaryRuleModel(
            period_id=1,
            contract_weight=Decimal("60"),
            goal_weight=Decimal("20"),
            team_weight=Decimal("10"),
            ai_weight=Decimal("10"),
            leveling_mode="group_average_ratio",
            acceleration_json={"一级部门": "1.02"},
            cap_json={"一级部门": "1.3"},
            pbc_json=[{"grade": "A", "ratio": "1"}],
            coo_final_mode="delta_from_contract",
        )
    )
    await db.flush()


def _role_user(db, *, user_id: int, role_code: str, duty_code: str) -> UserModel:
    role = RoleModel(id=user_id, name=role_code.upper(), code=role_code, duty_code=duty_code, status=0)
    user = UserModel(id=user_id, username=role_code, password="x", name=role_code.upper(), status=0, roles=[role])
    db.add(user)
    return user


async def test_recalculate_persists_contract_and_evaluation_links(db, super_auth):
    """重算把本次使用的合约、评审、述职和指标明细固化为稳定关联。"""
    await _seed(db)
    await db.flush()

    await SummaryService(super_auth, db).recalculate("26H1")

    row = (await db.execute(select(PerfSummaryModel).where(PerfSummaryModel.dept_id == 11))).scalars().one()
    assert row.contract_id == 1
    assert row.contract_uuid is not None
    assert row.score_review_id == 1
    assert row.presentation_score_id == 1
    snapshot = row.evaluation_snapshot or {}
    assert snapshot["contract_version"] == "contract-evaluation/v1"
    assert snapshot["contract"]["contract_id"] == 1
    assert [item["contract_target_id"] for item in snapshot["items"]] == [1, 2]


async def test_detail_returns_contract_indicators_and_anomalies(db, super_auth):
    """部门绩效详情：合约、指标级评价、校验异常一次性返回。"""
    await _seed(db)
    await db.flush()
    await SummaryService(super_auth, db).recalculate("26H1")
    row = (await db.execute(select(PerfSummaryModel).where(PerfSummaryModel.dept_id == 11))).scalars().one()
    # 人工调整了分值但没有原因 → 详情必须提示
    row.emt_adjust = Decimal("0.01")
    row.adjustment_records = {"emtAdjust": {"value": "0.01", "reason": ""}}
    await db.flush()

    detail = await PerformanceService(super_auth, db).detail(row.id)

    assert detail.contract is not None and detail.contract.id == 1
    assert detail.contract.target_count == 2
    assert detail.contract.total_weight == Decimal("100.00")
    assert detail.evaluation is not None
    assert [item.contract_target_id for item in detail.evaluation.items] == [1, 2]
    assert any(item.code == ANOMALY_ADJUST_REASON_MISSING for item in detail.anomalies)
    assert detail.versions == []


async def test_validation_flags_weight_and_archive_gaps(db, super_auth):
    """校验报告：权重合计不等于 100%、归档无快照均要报出。"""
    await _seed(db)
    await db.flush()
    await SummaryService(super_auth, db).recalculate("26H1")
    # 制造问题：规则权重变成 90%，另有部门被标为已归档但没有快照/核定
    rule = (await db.execute(select(PerfSummaryRuleModel))).scalars().one()
    rule.contract_weight = Decimal("50")
    archived = (await db.execute(select(PerfSummaryModel).where(PerfSummaryModel.dept_id == 12))).scalars().one()
    archived.status = "archived"
    await db.flush()

    report = await PerformanceService(super_auth, db).validation("26H1")

    codes = {item.code for item in report.items}
    assert ANOMALY_WEIGHT_SUM_INVALID in codes
    assert ANOMALY_ARCHIVE_WITHOUT_SNAPSHOT in codes
    assert report.error_count > 0


async def test_parallel_confirmation_archive_and_history(db):
    """CEO 可先于 COO 核定；归档要求双方完成，并生成按版本可回看的快照。"""
    await _seed(db)
    coo_user = _role_user(db, user_id=10, role_code="coo", duty_code="coo")
    ceo_user = _role_user(db, user_id=11, role_code="ceo", duty_code="ceo")
    await db.flush()
    await SummaryService(AuthSchema(user=CoreUserSchema(id=1, is_superuser=True)), db).recalculate("26H1")

    coo_auth = AuthSchema(user=CoreUserSchema(id=coo_user.id, name="COO"))
    ceo_auth = AuthSchema(user=CoreUserSchema(id=ceo_user.id, name="CEO"))

    ceo_result = await PerformanceService(ceo_auth, db).ceo_review(
        SummaryCeoReviewSchema(period_code="26H1", remark="CEO 先核定")
    )
    row = (await db.execute(select(PerfSummaryModel).where(PerfSummaryModel.dept_id == 11))).scalars().one()
    assert ceo_result.version == 1
    assert row.ceo_reviewed_at is not None
    assert row.coo_reviewed_at is None

    coo_result = await PerformanceService(coo_auth, db).coo_review("26H1", remark="COO 后核定")
    # 双方签批完成即自动归档并生成 V3 快照（1210 文档口径）
    assert coo_result.version == 3
    assert row.coo_reviewed_at is not None
    assert row.status == "archived"
    assert row.archived_at is not None
    assert row.snapshot_version == 3

    archive_result = await PerformanceService(ceo_auth, db).archive("26H1")
    assert archive_result.version is None
    assert archive_result.count == 0

    history = await PerformanceService(ceo_auth, db).history("26H1")
    assert [item.version for item in history.versions] == [3, 2, 1]
    assert {item.kind for item in history.versions} == {"archived", "coo_reviewed", "ceo_reviewed"}

    dept_history = await PerformanceService(ceo_auth, db).history("26H1", dept_id=11)
    assert [item.version for item in dept_history.versions] == [3, 2, 1]
    snapshot_id = dept_history.versions[0].id
    frozen = await PerformanceService(ceo_auth, db).snapshot_detail(snapshot_id)
    assert frozen.summary["dept_id"] == 11
    assert frozen.summary["status"] == "archived"
    # 冻结内容里的版本号必须与快照版本一致，否则按版本回看会对不上
    assert frozen.summary["snapshot_version"] == 3
    assert frozen.evaluation["score_review"]["final_score"] == "90.00"

    # 归档后不可再校准/重算：重新计算不会改写已归档行
    await SummaryService(AuthSchema(user=CoreUserSchema(id=1, is_superuser=True)), db).recalculate("26H1")
    assert row.status == "archived"
    assert row.final_score is not None


async def test_score_chain_matches_rule_and_calibration(db):
    """评分链口径：综合得分 → 拉平 → 加速 → 加减分 → 封顶 → 最终得分，与规则逐项对齐。"""
    await _seed(db)
    admin_auth = AuthSchema(
        user=CoreUserSchema(id=20, name="管理员", is_superuser=True),
        is_admin=True,
    )
    await SummaryService(AuthSchema(user=CoreUserSchema(id=1, is_superuser=True)), db).recalculate("26H1")

    row = (await db.execute(select(PerfSummaryModel).where(PerfSummaryModel.dept_id == 11))).scalars().one()
    # 综合 = 90*60% + 80*20% + 85*10% + 75*10% = 86；组均值 = (86+70)/2 = 78
    assert row.comprehensive_score == Decimal("86.00")
    assert row.performance_leveling == Decimal("1.1026")  # 86/78 四舍五入到 4 位
    assert row.accelerated_score == Decimal("1.1247")  # 1.1026*1.02
    assert row.coo_total_score == Decimal("1.1247")
    assert row.final_score == Decimal("1.1247")  # 无加减分、未封顶
    assert row.coo_final_score == Decimal("90.00")  # delta_from_contract：合约分不变

    # 校准：EMT 加 0.05 必须带原因，重算后 final 同步
    calibrated = await SummaryService(admin_auth, db).calibrate(
        row.id,
        SummaryCalibrateSchema(emt_adjust=Decimal("0.05"), emt_adjust_reason="验收校准", special_note="口径验收"),
    )
    assert calibrated.final_score == Decimal("1.1747")
    # 结果变化后原核定失效：COO/CEO 必须重新确认
    assert calibrated.coo_confirmed is False and calibrated.ceo_confirmed is False


async def test_recalculate_includes_cross_review_weight(db, super_auth):
    """互评开启后，互评综合得分按权重计入综合得分；没有互评结果的部门按其余权重还原到 100%。"""
    await _seed(db)
    rule = (await db.execute(select(PerfSummaryRuleModel))).scalars().one()
    rule.contract_weight = Decimal("50")  # 60 → 50，与互评 10% 合计 100
    dimensions = [
        {"code": "delivery_timeliness", "name": "需求响应时效", "weight": 25},
        {"code": "delivery_quality", "name": "交付成果质量", "weight": 35},
        {"code": "collaboration_smoothness", "name": "跨部门协作主动性", "weight": 20},
        {"code": "cooperation", "name": "流程规范与透明度", "weight": 20},
    ]
    db.add(
        CrossReviewConfigModel(
            period_id=1,
            enabled=True,
            peer_weight=10,
            anonymous=True,
            trim_extremes=True,
            dimensions=dimensions,
            matrix=[{"rater_id": 12, "target_ids": [11]}],
        )
    )
    db.add(
        CrossReviewModel(
            period_id=1,
            dept_id=11,
            dept_name="部门D001",
            rater_dept_id=12,
            rater_dept_name="部门D002",
            reviewer_id=1,
            reviewer_name="负责人",
            dimension_scores=[{**item, "score": 100} for item in dimensions],
        )
    )
    await db.flush()

    await SummaryService(super_auth, db).recalculate("26H1")

    row11 = (await db.execute(select(PerfSummaryModel).where(PerfSummaryModel.dept_id == 11))).scalars().one()
    row12 = (await db.execute(select(PerfSummaryModel).where(PerfSummaryModel.dept_id == 12))).scalars().one()
    # 90*50% + 80*20% + 85*10% + 75*10% + 互评 100*10% = 87
    assert row11.comprehensive_score == Decimal("87.00")
    # 部门 12 没有互评结果：分母扣掉互评权重，70*90%/90% = 70
    assert row12.comprehensive_score == Decimal("70.00")


async def test_period_overview_lists_progress_and_versions(db):
    """历史周期查询：一次返回汇总进度与最近冻结版本。"""
    await _seed(db)
    db.add(PeriodModel(id=2, period_code="26H2", name="26H2", is_current=False, status=0))
    await db.flush()
    await SummaryService(AuthSchema(user=CoreUserSchema(id=1, is_superuser=True)), db).recalculate("26H1")
    ceo_user = _role_user(db, user_id=11, role_code="ceo", duty_code="ceo")
    await db.flush()
    ceo_auth = AuthSchema(user=CoreUserSchema(id=ceo_user.id, name="CEO"))
    await PerformanceService(ceo_auth, db).ceo_review(SummaryCeoReviewSchema(period_code="26H1"))

    periods = await PerformanceService(ceo_auth, db).periods()

    by_code = {item.period_code: item for item in periods}
    assert by_code["26H1"].total_count == 2
    assert by_code["26H1"].latest_version == 1
    assert by_code["26H2"].total_count == 0
    assert by_code["26H2"].latest_version is None


@pytest.mark.parametrize("delta", [0, 2])
async def test_live_summary_updates_and_scoped_archive(db, super_auth, delta):
    """单部门完成评价，未签约占位行不影响双签；归档快照应为最新版本。"""
    from app.core.exceptions import CustomException
    from app.modules.perf.org.model import FieldPermissionModel
    from app.modules.perf.review.schema import CalibrationUpdateSchema, PresentationSaveSchema
    from app.modules.perf.review.service import ReviewService

    await _seed(db)
    for uid, role in [(10, "coo"), (11, "ceo")]:
        _role_user(db, user_id=uid, role_code=role, duty_code=role)
        db.add(FieldPermissionModel(
            object_code="perf_summary", field_code="finalScore", target_type="role",
            target_value=role, permission_level="read",
        ))
    await db.flush()
    score = await db.get(ScoreReviewModel, 1)
    score.audit_status = "submitted_calibration"
    (await db.get(ScoreReviewModel, 2)).is_deleted = True
    review = ReviewService(super_auth, db)
    await review.update_calibration(1, CalibrationUpdateSchema(calibration_delta=delta, calibration_note="调分"))
    await review.submit_calibration(1)
    row = await db.scalar(select(PerfSummaryModel).where(PerfSummaryModel.dept_id == 11))
    assert row.contract_final_score == Decimal("90") + delta
    assert row.accelerated_score == Decimal("1.02")
    assert row.emt_calibrated_score == 0
    assert row.coo_total_score == row.final_score == Decimal("1.02")
    assert row.coo_final_score == Decimal("90") + delta
    await review.save_presentation_score(PresentationSaveSchema(
        period_code="26H1", dept_id=11, goal_trimmed_score=90, team_trimmed_score=80, ai_trimmed_score=85,
    ))
    assert row.overall_avg_score == Decimal("85")
    coo = SummaryService(AuthSchema(user=CoreUserSchema(id=10, name="COO")), db)
    ceo = SummaryService(AuthSchema(user=CoreUserSchema(id=11, name="CEO")), db)
    query = SummaryQueryParam(period_code="26H1", only_evaluated=True)
    coo_item = (await coo.page(1, 10, query)).items[0]
    ceo_item = (await ceo.page(1, 10, query)).items[0]
    assert coo_item.can_edit_coo and not coo_item.can_edit_ceo
    assert ceo_item.can_edit_ceo and not ceo_item.can_edit_coo
    await coo.calibrate(row.id, SummaryCalibrateSchema(team_adjust=0, ai_adjust=0, pbc_proposed="B+"))
    assert row.coo_final_score == Decimal("90") + delta
    assert row.final_score == row.coo_total_score == Decimal("1.02")
    with pytest.raises(CustomException):
        await ceo.calibrate(row.id, SummaryCalibrateSchema(pbc_proposed="C"))
    with pytest.raises(CustomException):
        await coo.calibrate(row.id, SummaryCalibrateSchema(pbc_adjust="S"))
    await ceo.calibrate(row.id, SummaryCalibrateSchema(pbc_adjust="A"))
    await coo.coo_review("26H1")
    await ceo.ceo_review(SummaryCeoReviewSchema(period_code="26H1"))
    assert row.status == "archived" and row.snapshot_version == 3
    assert row.pbc_proposed == "B+" and row.pbc_adjust == row.pbc_grade == "A"
    assert not (await ceo.page(1, 10, query)).items[0].can_edit_ceo
    assert (await db.scalar(select(PerfSummaryModel).where(PerfSummaryModel.dept_id == 12))).status == "not_evaluated"
    history = await PerformanceService(super_auth, db).history("26H1")
    assert [v.kind for v in history.versions] == ["archived", "ceo_reviewed", "coo_reviewed"]


async def test_signed_department_without_evaluation_blocks_archive(db, super_auth):
    from app.core.exceptions import CustomException

    await _seed(db)
    await db.flush()
    (await db.get(ScoreReviewModel, 1)).is_deleted = True
    await SummaryService(super_auth, db).recalculate("26H1")
    with pytest.raises(CustomException, match="部门D001"):
        await PerformanceService(super_auth, db).archive("26H1")


async def test_summary_export_writes_period_audit(db, super_auth):
    from io import BytesIO

    from openpyxl import load_workbook

    from app.modules.perf.audit.model import AuditLogModel
    from app.modules.perf.review.schema import SummaryQueryParam

    await _seed(db)
    service = SummaryService(super_auth, db)
    await service.recalculate("26H1")
    content = await service.export_summary(SummaryQueryParam(period_code="26H1"))
    sheet = load_workbook(BytesIO(content)).active
    assert sheet.max_column == 25
    assert sheet.max_row == 3
    audit = await db.scalar(select(AuditLogModel).where(AuditLogModel.target_name == "26H1 绩效汇总导出"))
    assert audit.target_type == "period" and audit.target_id == "1"


async def test_summary_missing_factor_blocks_both_signatures_until_recalculation(db, super_auth):
    from app.core.exceptions import CustomException

    await _seed(db)
    for uid, code in [(10, "coo"), (11, "ceo")]:
        _role_user(db, user_id=uid, role_code=code, duty_code=code)
    rule = await db.scalar(select(PerfSummaryRuleModel))
    rule.acceleration_json = {}
    await db.flush()
    service = SummaryService(super_auth, db)
    await service.recalculate("26H1")
    coo = SummaryService(AuthSchema(user=CoreUserSchema(id=10)), db)
    ceo = SummaryService(AuthSchema(user=CoreUserSchema(id=11)), db)
    query = SummaryQueryParam(period_code="26H1", only_evaluated=True)
    item = (await coo.page(1, 10, query)).items[0]
    assert item.calculation_issues == ["acceleration"]
    assert item.emt_calibrated_score == 0 and item.coo_total_score is None and not item.can_edit_coo
    with pytest.raises(CustomException, match="加速系数"):
        await coo.coo_review("26H1")
    with pytest.raises(CustomException, match="加速系数"):
        await ceo.ceo_review(SummaryCeoReviewSchema(period_code="26H1"))
    rule.acceleration_json = {"一级部门": "1"}
    await db.flush()
    await service.recalculate("26H1")
    assert (await coo.page(1, 10, query)).items[0].can_edit_coo


def test_summary_rule_matches_historical_org_type_before_fallback():
    mapping = {"有战略指标-非经营体": "1.02", "其他": "1.1"}
    assert SummaryService._by_org_rule(mapping, "非经营体-有战略指标") == Decimal("1.02")
    assert SummaryService._by_org_rule({"*": "0"}, "经营体") == 0
