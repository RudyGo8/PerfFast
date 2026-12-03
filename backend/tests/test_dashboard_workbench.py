"""Tests for the schedule and contract data used by the workbench."""

from datetime import date
from types import SimpleNamespace

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.api.v1.routers  # noqa: F401  SQLAlchemy relationship registration
from app.core.base_model import MappedBase
from app.core.base_schema import AuthSchema, CoreUserSchema
from app.modules.perf.approval.model import ApprovalInstanceModel, ApprovalNodeModel
from app.modules.perf.contract.contract_service import SIGN_BOTH, SIGN_UNSIGNED, STATUS_CEO_APPROVED
from app.modules.perf.contract.model import ContractModel
from app.modules.perf.dashboard.dashboard_service import BUSINESS_TODO_TYPES, DashboardService
from app.modules.perf.inbox.constants import KIND_TODO
from app.modules.perf.inbox.service import InboxService
from app.modules.perf.period.model import PeriodModel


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


async def test_contract_count_includes_drafts(db, super_auth):
    # 工作台「本周期经营合约数」与合约总表同口径：含草稿，不再排除 draft。
    db.add(PeriodModel(id=1, period_code="26H1", name="26H1", is_current=True))
    db.add_all(
        [
            ContractModel(period_id=1, dept_id=2, approval_status="draft"),
            ContractModel(period_id=1, dept_id=3, approval_status=STATUS_CEO_APPROVED),
        ]
    )
    await db.flush()

    count, pending = await DashboardService(super_auth, db)._load_counts(db, 1)

    assert count == 2
    assert pending == 0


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

    page = await InboxService(super_auth, db, role_codes=set()).page(KIND_TODO, page_no=1, page_size=5)

    assert page.total == 1
    assert [item.biz_type for item in page.items] == ["custom_flow"]
