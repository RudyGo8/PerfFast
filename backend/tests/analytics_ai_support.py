"""P9 智析/智数测试数据：三个考核周期、四个部门、指标与数据需求。

数值是手工核算过的固定样本，断言可以直接按公式复算：
- 研发部 26H1：自评加权 94、初审加权 89、最终 89；最终系数 1.0500；
- 市场部 26H1：自评 70、最终 72；最终系数 1.0200；
- 财务部：待评价；人力部：未发起评价；两者都不进正式统计。
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.base_model import MappedBase
from app.core.base_schema import AuthSchema, CoreUserSchema
from app.modules.perf.contract.model import ContractModel, ContractTargetModel
from app.modules.perf.demand.model import DataDemandModel
from app.modules.perf.index.model import IndexLibraryModel
from app.modules.perf.org.model import DeptProfileModel
from app.modules.perf.period.model import PeriodModel
from app.modules.perf.review.model import PerfSummaryModel, ScoreReviewModel, SelfEvalModel
from app.modules.system.dept.model import DeptModel
from app.modules.system.user.model import UserModel


def auth(user_id: int = 1, role_code: str = "president_office_ops") -> AuthSchema:
    """管理员内部身份：identity=None 时按账号资格放行，便于直接跑服务。"""
    return AuthSchema(
        user=CoreUserSchema(id=user_id, name="测试运营", is_superuser=True),
        is_admin=True,
        identity=None,
        permissions=["module_perf:review:query", "module_perf:index:query", "module_perf:demand:query", "module_perf:data_quality:query", "module_perf:dashboard:query"],
    )


def _target(contract_id: int, seq: int, uuid: str, name: str, weight: str, target_id: int, index_type: str = "业务指标") -> ContractTargetModel:
    return ContractTargetModel(
        id=target_id,
        contract_id=contract_id,
        seq=seq,
        source="library",
        index_name=name,
        index_type=index_type,
        annual_target="100",
        weight=Decimal(weight),
        cap_score=Decimal("120"),
        index_library_uuid=uuid,
    )


async def seed(db) -> dict[str, int]:
    db.add_all(
        [
            PeriodModel(id=1, period_code="25H1", name="2025年上半年", start_date=date(2025, 1, 1), end_date=date(2025, 6, 30)),
            PeriodModel(id=2, period_code="25H2", name="2025年下半年", start_date=date(2025, 7, 1), end_date=date(2025, 12, 31)),
            PeriodModel(id=3, period_code="26H1", name="2026年上半年", start_date=date(2026, 1, 1), end_date=date(2026, 6, 30), is_current=True),
        ]
    )
    db.add_all(
        [
            UserModel(id=2, username="head_dev", name="研发负责人", password="unused", status=0),
            UserModel(id=3, username="head_mkt", name="市场负责人", password="unused", status=0),
            UserModel(id=4, username="head_fin", name="财务负责人", password="unused", status=0),
            UserModel(id=5, username="head_hr", name="人力负责人", password="unused", status=0),
        ]
    )
    db.add_all(
        [
            DeptModel(id=11, name="研发部", code="D901", status=0),
            DeptModel(id=12, name="市场部", code="D902", status=0),
            DeptModel(id=13, name="财务部", code="D903", status=0),
            DeptModel(id=14, name="人力部", code="D904", status=0),
        ]
    )
    db.add_all(
        [
            DeptProfileModel(dept_id=11, dept_type="经营体", head_id=2, head_name="研发负责人"),
            DeptProfileModel(dept_id=12, dept_type="经营体", head_id=3, head_name="市场负责人"),
            DeptProfileModel(dept_id=13, dept_type="职能", head_id=4, head_name="财务负责人"),
            DeptProfileModel(dept_id=14, dept_type="职能", head_id=5, head_name="人力负责人"),
        ]
    )
    # 合约：26H1 三个部门签约；25H1/25H2 研发部用于趋势与权重变化
    contracts = {
        (3, 11): 101,
        (3, 12): 102,
        (3, 13): 103,
        (2, 11): 201,
        (1, 11): 301,
    }
    for (period_id, dept_id), contract_id in contracts.items():
        dept_name = {11: "研发部", 12: "市场部", 13: "财务部"}[dept_id]
        db.add(
            ContractModel(
                id=contract_id,
                period_id=period_id,
                dept_id=dept_id,
                dept_name=dept_name,
                dept_type="经营体",
                owner_name=f"{dept_name}负责人",
                approval_status="ceo_approved",
                sign_status="both_signed",
                version_no=1,
                party_b_id=2,
                party_b_name=f"{dept_name}负责人",
            )
        )
    targets = [
        _target(101, 1, "idx-a", "研发交付率", "60.00", 9001),
        _target(101, 2, "idx-b", "客户满意度", "40.00", 9002),
        _target(102, 1, "idx-c", "市场占有率", "100.00", 9003),
        _target(103, 1, "idx-d", "预算执行率", "100.00", 9004),
        _target(201, 1, "idx-a", "研发交付率", "50.00", 9101),
        _target(201, 2, "idx-b", "客户满意度", "50.00", 9102),
        _target(301, 1, "idx-a", "研发交付率", "50.00", 9201),
        _target(301, 2, "idx-b", "客户满意度", "50.00", 9202),
    ]
    db.add_all(targets)
    db.add_all(
        [
            IndexLibraryModel(id=1, uuid="idx-a", name="研发交付率", code="B001", index_type="业务指标", category="交付", definition="实际交付数/计划交付数×100%", source_dept_id=12, status=0, version=2),
            IndexLibraryModel(id=2, uuid="idx-b", name="客户满意度", code="B002", index_type="业务指标", attribute="红黑榜", category="客户", definition="满意度调查得分", source_dept_id=12, status=0, version=1),
            IndexLibraryModel(id=3, uuid="idx-c", name="市场占有率", code="B003", index_type="业务指标", category="市场", definition="销售额/市场总额×100%", source_dept_id=12, status=0, version=1),
            IndexLibraryModel(id=4, uuid="idx-d", name="预算执行率", code="F001", index_type="财务指标", category="财务", definition="实际支出/预算×100%", source_dept_id=None, status=0, version=1),
        ]
    )
    # 自评行：研发部/市场部/财务部
    self_rows = [
        (3, 11, 9001, "idx-a", "研发交付率", "60.00", "90", "90", "approved"),
        (3, 11, 9002, "idx-b", "客户满意度", "40.00", "110", "100", "approved"),
        (3, 12, 9003, "idx-c", "市场占有率", "100.00", "70", "70", "approved"),
        (3, 13, 9004, "idx-d", "预算执行率", "100.00", "95", "95", "submitted"),
        (2, 11, 9101, "idx-a", "研发交付率", "50.00", "80", "80", "approved"),
        (2, 11, 9102, "idx-b", "客户满意度", "50.00", "90", "90", "approved"),
        (1, 11, 9201, "idx-a", "研发交付率", "50.00", "75", "75", "approved"),
        (1, 11, 9202, "idx-b", "客户满意度", "50.00", "85", "85", "approved"),
    ]
    now = datetime(2026, 6, 30, tzinfo=UTC)
    for period_id, dept_id, target_id, uuid, name, weight, actual, score, status in self_rows:
        db.add(
            SelfEvalModel(
                period_id=period_id,
                dept_id=dept_id,
                dept_name={11: "研发部", 12: "市场部", 13: "财务部"}[dept_id],
                contract_target_id=target_id,
                index_library_uuid=uuid,
                index_name=name,
                index_category="业务指标",
                annual_target="100",
                weight=Decimal(weight),
                cap_score=Decimal("120"),
                actual_value=actual,
                progress_grade="completed",
                self_score=Decimal(score),
                completion_description=f"实际完成 {actual}",
                status=status,
                submitted_at=now,
            )
        )
    db.add_all(
        [
            ScoreReviewModel(
                period_id=3,
                dept_id=11,
                dept_name="研发部",
                status="finalized",
                review_stage="finalized",
                total_score=Decimal("89"),
                no_team_score=Decimal("89"),
                final_score=Decimal("89"),
                indicator_details=[
                    {"target_id": 9001, "name": "研发交付率", "type": "业务指标", "weight": "60.00", "cap_score": "120", "base_score": "85", "adjust_score": "0", "adjust_reason": "", "initial_comment": "完成"},
                    {"target_id": 9002, "name": "客户满意度", "type": "业务指标", "weight": "40.00", "cap_score": "120", "base_score": "95", "adjust_score": "0", "adjust_reason": "", "initial_comment": "完成"},
                ],
            ),
            ScoreReviewModel(
                period_id=3,
                dept_id=12,
                dept_name="市场部",
                status="finalized",
                review_stage="finalized",
                total_score=Decimal("72"),
                no_team_score=Decimal("72"),
                final_score=Decimal("72"),
                indicator_details=[
                    {"target_id": 9003, "name": "市场占有率", "type": "业务指标", "weight": "100.00", "cap_score": "120", "base_score": "72", "adjust_score": "0", "adjust_reason": "", "initial_comment": "偏低"},
                ],
            ),
            ScoreReviewModel(
                period_id=3,
                dept_id=13,
                dept_name="财务部",
                status="reviewing",
                review_stage="emt",
                total_score=Decimal("90"),
                no_team_score=Decimal("90"),
                final_score=Decimal("90"),
                indicator_details=[
                    {"target_id": 9004, "name": "预算执行率", "type": "业务指标", "weight": "100.00", "cap_score": "120", "base_score": "90", "adjust_score": "0", "adjust_reason": "", "initial_comment": "在审"},
                ],
            ),
            ScoreReviewModel(
                period_id=2,
                dept_id=11,
                dept_name="研发部",
                status="finalized",
                review_stage="finalized",
                total_score=Decimal("84"),
                no_team_score=Decimal("84"),
                final_score=Decimal("84"),
                indicator_details=[
                    {"target_id": 9101, "name": "研发交付率", "type": "业务指标", "weight": "50.00", "cap_score": "120", "base_score": "82", "adjust_score": "0", "adjust_reason": "", "initial_comment": "完成"},
                    {"target_id": 9102, "name": "客户满意度", "type": "业务指标", "weight": "50.00", "cap_score": "120", "base_score": "86", "adjust_score": "0", "adjust_reason": "", "initial_comment": "完成"},
                ],
            ),
        ]
    )
    db.add_all(
        [
            PerfSummaryModel(period_id=1, dept_id=11, dept_name="研发部", org_type="经营体", org_score_range="0.8-1.3", status="calibrated", comprehensive_score=Decimal("80"), final_score=Decimal("0.9800"), pbc_grade="B", rank=1),
            PerfSummaryModel(period_id=2, dept_id=11, dept_name="研发部", org_type="经营体", org_score_range="0.8-1.3", status="calibrated", comprehensive_score=Decimal("85"), final_score=Decimal("1.0000"), pbc_grade="B+", rank=1),
            PerfSummaryModel(period_id=2, dept_id=12, dept_name="市场部", org_type="经营体", org_score_range="0.8-1.3", status="calibrated", comprehensive_score=Decimal("84"), final_score=Decimal("0.9800"), pbc_grade="B", rank=2),
            PerfSummaryModel(period_id=3, dept_id=11, dept_name="研发部", org_type="经营体", org_score_range="0.8-1.3", status="calculating", comprehensive_score=Decimal("88.50"), final_score=Decimal("1.0500"), pbc_grade="A", rank=1),
            PerfSummaryModel(period_id=3, dept_id=12, dept_name="市场部", org_type="经营体", org_score_range="0.8-1.3", status="calculating", comprehensive_score=Decimal("82.00"), final_score=Decimal("1.0200"), pbc_grade="B+", rank=2),
            PerfSummaryModel(period_id=3, dept_id=13, dept_name="财务部", org_type="职能", status="pending_evaluation"),
            PerfSummaryModel(period_id=3, dept_id=14, dept_name="人力部", org_type="职能", status="not_evaluated"),
        ]
    )
    db.add_all(
        [
            DataDemandModel(
                id=1,
                period_id=3,
                demand_content="研发交付率月度数据",
                data_source="Jira 交付台账",
                supporting_indexes=[{"index_uuid": "idx-a", "index_name": "研发交付率"}],
                provider_dept_id=11,
                provider_dept_name="研发部",
                owner_id=2,
                owner_name="研发负责人",
                deadline=datetime(2026, 5, 31, tzinfo=UTC),
                submitted_at=datetime(2026, 5, 20, tzinfo=UTC),
                status="completed",
                update_note="已提交月度明细",
            ),
            DataDemandModel(
                id=2,
                period_id=3,
                demand_content="市场占有率季度数据",
                supporting_indexes=[{"index_uuid": "idx-c", "index_name": "市场占有率"}],
                provider_dept_id=12,
                provider_dept_name="市场部",
                deadline=datetime(2020, 1, 1, tzinfo=UTC),
                status="updating",
            ),
            DataDemandModel(
                id=3,
                period_id=3,
                demand_content="预算执行情况",
                provider_dept_id=12,
                provider_dept_name="市场部",
                status="pending_takeover",
            ),
            DataDemandModel(
                id=4,
                period_id=3,
                demand_content="客户满意度调研数据",
                supporting_indexes=[{"index_uuid": "idx-b", "index_name": "客户满意度"}],
                provider_dept_id=11,
                provider_dept_name="研发部",
                status="completed",
            ),
        ]
    )
    await db.flush()
    return {"period_id": 3, "period_code": "26H1", "dept_id": 11}


def new_engine():
    return create_async_engine("sqlite+aiosqlite://")


def new_session(engine):
    return async_sessionmaker(engine, expire_on_commit=False)()


async def create_schema(engine) -> None:
    async with engine.begin() as conn:
        await conn.run_sync(MappedBase.metadata.create_all)


__all__ = ["auth", "create_schema", "new_engine", "new_session", "seed"]
