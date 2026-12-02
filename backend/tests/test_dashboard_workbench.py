"""Tests for the workbench aggregation and its data sources."""

from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.api.v1.routers  # noqa: F401  SQLAlchemy relationship registration
from app.config.setting import settings
from app.core.base_model import MappedBase
from app.core.base_schema import AuthSchema, CoreUserSchema
from app.modules.perf.approval.model import ApprovalInstanceModel, ApprovalNodeModel
from app.modules.perf.contract.contract_service import SIGN_BOTH, SIGN_UNSIGNED, STATUS_CEO_APPROVED
from app.modules.perf.contract.model import ContractModel, ContractTargetModel
from app.modules.perf.dashboard.dashboard_service import BUSINESS_TODO_TYPES, DashboardService
from app.modules.perf.org.model import DeptProfileModel
from app.modules.perf.period.model import PeriodModel, ScheduleModel
from app.modules.perf.review.model import PerfSummaryModel, ScoreReviewModel
from app.modules.system.dept.model import DeptModel


def test_cycle_uses_contract_approval_and_waits_for_all_eligible_signatures():
    contracts = [
        SimpleNamespace(approval_status=STATUS_CEO_APPROVED, sign_status=SIGN_BOTH),
        SimpleNamespace(approval_status=STATUS_CEO_APPROVED, sign_status=SIGN_UNSIGNED),
    ]

    stages = {stage.code: stage for stage in DashboardService._workbench_cycle([], contracts)}

    assert stages["contract_approval"].status == "done"
    assert stages["contract_signing"].status == "current"


def test_approval_subtask_is_separate_from_target_setting_deadline():
    schedule = [
        SimpleNamespace(phase="一、目标制定", task_name="目标制定与提交", status="completed", end_date=date(2026, 1, 22)),
        SimpleNamespace(phase="一、目标制定", task_name="分管EMT审批", status="in_progress", end_date=date(2026, 2, 3)),
    ]

    stages = {stage.code: stage for stage in DashboardService._workbench_cycle(schedule, [])}

    assert stages["target_setting"].status == "done"
    assert stages["target_setting"].deadline == date(2026, 1, 22)
    assert stages["contract_approval"].deadline == date(2026, 2, 3)
    assert stages["contract_approval"].status == "current"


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


def test_business_todo_types_match_business_paths():
    # 引擎排除的类型必须与业务待办路径一一对应，两条路径才能按类型互斥、不重复计数。
    assert BUSINESS_TODO_TYPES == frozenset({"contract", "index_change", "review"})


async def test_admin_dashboard_aggregates_real_statistics(db, super_auth):
    today = datetime.now(ZoneInfo(settings.TIMEZONE)).date()
    db.add(PeriodModel(id=1, period_code="26H2", name="2026年下半年", is_current=True))
    db.add_all(
        [
            DeptModel(id=1, name="销售一部", code="D1"),
            DeptModel(id=2, name="研发中心", code="D2"),
            DeptProfileModel(dept_id=1, dept_type="经营体", system_name="营销体系"),
            DeptProfileModel(dept_id=2, dept_type="一级部门", system_name="产研体系"),
        ]
    )
    db.add_all(
        [
            ContractModel(
                id=1,
                period_id=1,
                dept_id=1,
                dept_name="销售一部",
                approval_status=STATUS_CEO_APPROVED,
                sign_status=SIGN_BOTH,
                signed_time=datetime(2026, 7, 2, tzinfo=UTC),
            ),
            ContractModel(id=2, period_id=1, dept_id=2, dept_name="研发中心", approval_status="draft", sign_status=SIGN_UNSIGNED),
        ]
    )
    db.add_all(
        [
            ContractTargetModel(contract_id=1, seq=1, index_type="财务指标"),
            ContractTargetModel(contract_id=1, seq=2, index_type="业务指标"),
            ContractTargetModel(contract_id=2, seq=1, index_type="业务指标"),
        ]
    )
    db.add_all(
        [
            PerfSummaryModel(period_id=1, dept_id=1, status="calibrated"),
            PerfSummaryModel(period_id=1, dept_id=2, status="calculating"),
            ScoreReviewModel(period_id=1, dept_id=1, status="rejected"),
            ScheduleModel(id=1, period_id=1, phase="一、目标制定", task_name="目标制定", status="completed", end_date=today - timedelta(days=8)),
            ScheduleModel(id=2, period_id=1, phase="二、签约", task_name="双方签署", status="not_started", end_date=today + timedelta(days=2)),
            ScheduleModel(id=3, period_id=1, phase="三、过程跟踪", task_name="季度跟踪", status="in_progress", end_date=today - timedelta(days=1)),
        ]
    )
    await db.flush()

    dashboard = await DashboardService(super_auth, db).get_dashboard()

    assert dashboard.workbench.audience == "admin"
    admin = dashboard.workbench.admin
    assert admin is not None and admin.summary is not None
    assert admin.summary.assessment_departments == 2
    assert admin.summary.contracts == 2
    assert admin.summary.signed_contracts == 1
    assert admin.summary.contract_targets == 3
    assert admin.summary.completed_assessments == 1
    assert {row.name: row.value for row in admin.dept_types or []} == {"经营体": 1, "一级部门": 1}
    assert {row.name: row.value for row in admin.dept_systems or []} == {"营销体系": 1, "产研体系": 1}
    assert {row.name: row.value for row in admin.target_types or []} == {"业务指标": 2, "财务指标": 1}
    assert admin.pending_contract_approvals == 0
    assert admin.overdue_schedule == 1
    assert admin.rejected_reviews == 1
    assert [item.task_name for item in admin.upcoming_schedule or []] == ["季度跟踪", "双方签署"]


async def test_business_todos_count_total_before_limit(db, super_auth):
    db.add_all(
        [
            PeriodModel(id=1, period_code="26H2", name="2026年下半年", is_current=True),
            ContractModel(id=1, period_id=1, dept_id=1, dept_name="销售一部", approval_status="pending_review"),
            ContractModel(id=2, period_id=1, dept_id=2, dept_name="研发中心", approval_status="pending_review"),
        ]
    )
    await db.flush()

    total, items = await DashboardService(super_auth, db)._load_business_todos(limit=1, role_codes={"president_office_ops"}, user_id=1)

    assert total == 2
    assert len(items) == 1


async def test_engine_todos_exclude_business_owned_types(db, super_auth):
    # 合约等待办由业务表聚合；引擎即使存在同类型实例也不得重复计入。
    db.add_all(
        [
            ApprovalInstanceModel(id=1, biz_type="contract", biz_id=10, status="pending", current_seq=1),
            ApprovalInstanceModel(id=2, biz_type="custom_flow", biz_id=20, status="pending", current_seq=1),
            ApprovalNodeModel(instance_id=1, seq=1, node_code="review", assignee_id=1, status="pending"),
            ApprovalNodeModel(instance_id=2, seq=1, node_code="review", assignee_id=1, status="pending"),
        ]
    )
    await db.flush()

    total, items = await DashboardService(super_auth, db)._load_engine_todos(limit=5, role_codes=set())

    assert total == 1
    assert [item.type for item in items] == ["custom_flow"]


def test_upcoming_schedule_filters_by_role_and_sorts_by_deadline():
    rows = [
        SimpleNamespace(id=1, phase="", task_name="EMT 审批", status="not_started", start_date=None, end_date=date(2026, 3, 1), owner_role="emt"),
        SimpleNamespace(id=2, phase="", task_name="部门自评", status="not_started", start_date=None, end_date=date(2026, 2, 1), owner_role="dept_head"),
        SimpleNamespace(id=3, phase="", task_name="全员任务", status="not_started", start_date=None, end_date=None, owner_role=None),
        SimpleNamespace(id=4, phase="", task_name="已完成", status="completed", start_date=None, end_date=date(2026, 1, 1), owner_role="dept_head"),
    ]

    items = DashboardService._upcoming_schedule(rows, {"dept_head"})

    assert [item.task_name for item in items] == ["部门自评", "全员任务"]
    # 角色与排期责任角色不相交时回落为全部未完成任务，不把公司排期误判为无权限。
    assert len(DashboardService._upcoming_schedule(rows, {"hrbp"})) == 3
