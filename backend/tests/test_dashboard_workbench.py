"""Tests for the schedule and contract data used by the workbench."""

from datetime import date
from types import SimpleNamespace

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.api.v1.routers  # noqa: F401  SQLAlchemy relationship registration
from app.core.base_model import MappedBase
from app.core.base_schema import AuthSchema, CoreUserSchema
from app.modules.perf.analytics_ai.context import load_summary_rows, status_counts
from app.modules.perf.approval.model import ApprovalInstanceModel, ApprovalNodeModel
from app.modules.perf.contract.contract_service import SIGN_BOTH, SIGN_UNSIGNED, STATUS_CEO_APPROVED
from app.modules.perf.dashboard.dashboard_schema import WorkbenchAdminSchema, WorkbenchSchema
from app.modules.perf.dashboard.dashboard_service import DashboardService
from app.modules.perf.inbox.constants import KIND_TODO
from app.modules.perf.inbox.service import InboxService
from app.modules.perf.period.model import PeriodModel
from app.modules.perf.review.model import PerfSummaryModel


def test_cycle_uses_contract_approval_and_waits_for_all_eligible_signatures():
    contracts = [
        SimpleNamespace(approval_status=STATUS_CEO_APPROVED, sign_status=SIGN_BOTH),
        SimpleNamespace(approval_status=STATUS_CEO_APPROVED, sign_status=SIGN_UNSIGNED),
    ]

    stages = {stage.code: stage for stage in DashboardService._workbench_cycle([], contracts)}

    assert stages["contract_approval"].status == "done"
    assert stages["contract_signing"].status == "current"
    assert stages["contract_approval"].completed_count == stages["contract_approval"].total_count == 2
    assert stages["contract_signing"].completed_count == 1
    assert stages["contract_signing"].total_count == 2
    assert stages["evaluation"].total_count == 0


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


def test_cycle_overdue_uses_each_unfinished_task_and_excludes_today():
    def task(phase, status, day):
        return SimpleNamespace(phase=phase, task_name=phase, status=status, end_date=date(2026, 1, day))

    schedule = [
        task("目标制定", "completed", 1),
        task("审批", "in_progress", 2),
        task("审批", "not_started", 5),
        task("签约", "not_started", 3),
    ]
    stages = DashboardService._workbench_cycle(schedule, [], today=date(2026, 1, 3))
    assert [stage.code for stage in stages if stage.overdue] == ["contract_approval"]
    assert stages[1].deadline == date(2026, 1, 5)
    assert stages[1].status == "current"
    assert (stages[1].completed_count, stages[1].total_count) == (0, 2)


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


async def test_engine_todos_include_registered_business_types(db, super_auth):
    db.add_all(
        [
            ApprovalInstanceModel(id=1, biz_type="contract", biz_id=10, status="pending", current_seq=1),
            ApprovalInstanceModel(id=2, biz_type="custom_flow", biz_id=20, status="pending", current_seq=1),
            ApprovalNodeModel(instance_id=1, seq=1, node_code="review", assignee_id=1, status="pending"),
            ApprovalNodeModel(instance_id=2, seq=1, node_code="review", assignee_id=1, status="pending"),
        ]
    )
    await db.flush()

    inbox = InboxService(super_auth, db, role_codes=set())
    page = await inbox.page(KIND_TODO, page_no=1, page_size=5)

    total, dashboard_items = await DashboardService(super_auth, db)._load_todos(inbox, limit=1)

    assert total == page.total == 2
    assert {(item.biz_type, item.instance_id) for item in page.items} == {("contract", 1), ("custom_flow", 2)}
    assert len(dashboard_items) == 1
    assert dashboard_items[0].biz_id == page.items[0].biz_id
    # 审批引擎来源的待办归入「待审批」，与待我审批数量同一口径。
    assert dashboard_items[0].category == "approval"
    # 待我审批只统计审批引擎来源，与待办总数分开取数。
    assert await inbox.count_approval_todo() == 2

    # 「全部待办」与工作台摘要走同一个加载器，分类口径一致。
    result = await DashboardService(super_auth, db).get_todos(limit=5)
    assert result.total == 2
    assert [item.category for item in result.items] == ["approval", "approval"]


async def test_evaluation_counts_follow_summary_statuses(db, super_auth):
    db.add_all(
        [
            PeriodModel(id=1, period_code="26H2", name="2026年下半年"),
            PerfSummaryModel(id=1, period_id=1, dept_id=1, status="archived"),
            PerfSummaryModel(id=2, period_id=1, dept_id=2, status="calibrated"),
            PerfSummaryModel(id=3, period_id=1, dept_id=3, status="pending_evaluation"),
            PerfSummaryModel(id=4, period_id=1, dept_id=4, status="not_evaluated"),
            PerfSummaryModel(id=5, period_id=2, dept_id=5, status="archived"),
        ]
    )
    await db.flush()

    counts = status_counts(await load_summary_rows(super_auth, db, period_id=1))

    assert (counts.total, counts.effective, counts.pending, counts.missing) == (4, 2, 1, 1)


def test_evaluation_rate_kpi_needs_a_denominator():
    admin = WorkbenchSchema(
        audience="admin",
        admin=WorkbenchAdminSchema(evaluation_total=34, evaluation_effective=2),
    )
    assert DashboardService._kpi_from_workbench(admin)[2] == 5.9

    empty = WorkbenchSchema(audience="admin", admin=WorkbenchAdminSchema())
    assert DashboardService._kpi_from_workbench(empty) == (None, None, None)
    assert DashboardService._kpi_from_workbench(WorkbenchSchema(audience="personal")) == (
        None,
        None,
        None,
    )
