"""P7.6 合约生命周期：季度监控、归属人变更、一键归档。

SQLite 事务夹具，覆盖：
- 季度监控按指标快照列出、保存追加 revisions、季度结束锁定、部门授权隔离；
- 归属人变更仅管理员、写审计、归档后拒绝；
- 一键归档只处理「已签约 + 得分评审 finalized」的合约，归档后写操作被拒绝。
"""

from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.base_model import MappedBase
from app.core.base_schema import AuthSchema, CoreUserSchema
from app.core.exceptions import CustomException
from app.modules.perf.audit.model import AuditLogModel
from app.modules.perf.contract.contract_schema import (
    ContractArchiveSchema,
    ContractTrackingSaveSchema,
    ContractTransferSchema,
)
from app.modules.perf.contract.contract_service import ContractService
from app.modules.perf.contract.contract_tracking_service import ContractTrackingService
from app.modules.perf.contract.model import (
    ContractModel,
    ContractTargetModel,
    ContractTrackingModel,
    ContractVersionModel,
)
from app.modules.perf.period.model import PeriodModel
from app.modules.perf.review.model import PerfSummaryModel, ScoreReviewModel
from app.modules.system.dept.model import DeptModel
from app.modules.system.role.model import RoleModel
from app.modules.system.user.model import UserModel, UserRolesModel


@pytest.fixture
async def db():
    engine = create_async_engine("sqlite+aiosqlite://")
    try:
        async with engine.begin() as conn:
            await conn.run_sync(MappedBase.metadata.create_all)
        async with async_sessionmaker(
            engine, expire_on_commit=False
        )() as session, session.begin():
            yield session
    finally:
        await engine.dispose()


async def _seed(db) -> None:
    db.add(
        PeriodModel(
            id=1,
            period_code="TEST-H2",
            name="2026年下半年",
            start_date=date(2026, 7, 1),
            end_date=date(2026, 12, 31),
        )
    )
    db.add(DeptModel(id=11, name="室内BU", code="D001", status=0))
    db.add_all(
        [
            UserModel(
                id=1,
                username="admin",
                name="管理员",
                password="unused",
                status=0,
                is_superuser=True,
            ),
            UserModel(id=2, username="ops", name="运营", password="unused", status=0),
            UserModel(
                id=3, username="editor", name="编辑者", password="unused", status=0
            ),
            UserModel(
                id=4, username="newhead", name="新负责人", password="unused", status=0
            ),
        ]
    )
    db.add_all(
        [
            RoleModel(
                id=1,
                name="总裁办运营",
                code="president_office_ops",
                duty_code="president_office_ops",
            ),
            RoleModel(id=2, name="辅助编辑者", code="editor", duty_code="editor"),
        ]
    )
    db.add_all(
        [UserRolesModel(user_id=2, role_id=1), UserRolesModel(user_id=3, role_id=2)]
    )
    db.add(
        ContractModel(
            id=1,
            period_id=1,
            dept_id=11,
            dept_name="室内BU",
            dept_type="经营体",
            owner_name="编辑者",
            approval_status="ceo_approved",
            sign_status="both_signed",
            version_no=1,
            party_b_id=3,
            party_b_name="编辑者",
        )
    )
    db.add_all(
        [
            ContractTargetModel(
                id=101,
                contract_id=1,
                seq=1,
                source="library",
                index_name="项目综合评价",
                index_type="业务指标",
                annual_target="完成 3 个项目",
                weight=Decimal("60.00"),
            ),
            ContractTargetModel(
                id=102,
                contract_id=1,
                seq=2,
                source="library",
                index_name="团队建设",
                index_type="团队管理指标",
                annual_target="完成 2 次培训",
                weight=Decimal("40.00"),
            ),
        ]
    )
    db.add(
        ContractVersionModel(
            contract_id=1,
            version_no=1,
            version_type="signed",
            snapshot_origin="signing",
            operator_name="编辑者",
            snapshot={
                "targets": [
                    {
                        "id": 101,
                        "index_name": "项目综合评价",
                        "index_type": "业务指标",
                        "annual_target": "完成 3 个项目",
                        "weight": "60.00",
                    },
                    {
                        "id": 102,
                        "index_name": "团队建设",
                        "index_type": "团队管理指标",
                        "annual_target": "完成 2 次培训",
                        "weight": "40.00",
                    },
                ]
            },
        )
    )
    await db.flush()


def _auth(user_id: int, name: str) -> AuthSchema:
    return AuthSchema(
        user=CoreUserSchema(id=user_id, name=name, is_superuser=user_id == 1)
    )


async def test_tracking_appends_revisions_and_locks_ended_quarter(db) -> None:
    await _seed(db)
    ops = ContractTrackingService(_auth(2, "运营"), db)

    listing = await ops.list(period_code="TEST-H2", dept_id=11)
    assert listing.quarter_options == ["2026Q3", "2026Q4"]
    assert listing.quarter == "2026Q4" and listing.locked is False
    assert [(item.contract_target_id, item.status) for item in listing.items] == [
        (101, "empty"),
        (102, "empty"),
    ]

    saved = await ops.save(
        data=ContractTrackingSaveSchema(
            period_code="TEST-H2",
            dept_id=11,
            quarter="2026Q4",
            submit=True,
            items=[
                {
                    "contract_target_id": 101,
                    "plan_content": "完成 Q4 交付",
                    "actual_progress": "已完成 2 个",
                    "completion_rate": Decimal("66.67"),
                }
            ],
        )
    )
    item = next(row for row in saved.items if row.contract_target_id == 101)
    assert (item.plan_content, item.actual_progress, item.completion_rate) == (
        "完成 Q4 交付",
        "已完成 2 个",
        Decimal("66.67"),
    )
    assert item.status == "submitted" and item.revision_count == 1

    await ops.save(
        data=ContractTrackingSaveSchema(
            period_code="TEST-H2",
            dept_id=11,
            quarter="2026Q4",
            items=[
                {
                    "contract_target_id": 101,
                    "plan_content": "完成 Q4 交付",
                    "actual_progress": "已完成 3 个",
                    "completion_rate": Decimal("100"),
                }
            ],
        )
    )
    row = (
        (
            await db.execute(
                select(ContractTrackingModel).where(
                    ContractTrackingModel.contract_target_id == 101
                )
            )
        )
        .scalars()
        .one()
    )
    assert len(row.revisions) == 2
    assert row.revisions[-1]["actual_progress"] == "已完成 3 个"

    with pytest.raises(CustomException) as locked:
        await ops.save(
            data=ContractTrackingSaveSchema(
                period_code="TEST-H2",
                dept_id=11,
                quarter="2026Q3",
                items=[{"contract_target_id": 101, "plan_content": "补填"}],
            )
        )
    assert "季度已结束" in locked.value.msg

    with pytest.raises(CustomException):
        await ContractTrackingService(_auth(3, "编辑者"), db).save(
            data=ContractTrackingSaveSchema(
                period_code="TEST-H2",
                dept_id=11,
                quarter="2026Q4",
                items=[{"contract_target_id": 101, "plan_content": "越权"}],
            )
        )
    audit = (
        (
            await db.execute(
                select(AuditLogModel).where(
                    AuditLogModel.target_type == "contract_tracking"
                )
            )
        )
        .scalars()
        .first()
    )
    assert audit.after_data["quarter"] == "2026Q4"


async def test_transfer_requires_admin_and_blocks_archived(db) -> None:
    await _seed(db)
    payload = ContractTransferSchema(
        contract_id=1, new_party_b_id=4, reason="原负责人调岗"
    )
    with pytest.raises(CustomException) as denied:
        await ContractService(_auth(2, "运营"), db).transfer(data=payload)
    assert "系统管理员" in denied.value.msg

    detail = await ContractService(_auth(1, "管理员"), db).transfer(data=payload)
    assert (
        detail.party_b_id == 4
        and detail.party_b_name == "新负责人"
        and detail.owner_name == "新负责人"
    )
    audit = (
        (
            await db.execute(
                select(AuditLogModel).where(AuditLogModel.target_type == "contract")
            )
        )
        .scalars()
        .first()
    )
    assert audit.before_data["party_b_name"] == "编辑者"
    # 历史签约快照不被归属人变更改写（快照只追加）。
    version = (
        (
            await db.execute(
                select(ContractVersionModel).where(
                    ContractVersionModel.contract_id == 1
                )
            )
        )
        .scalars()
        .one()
    )
    assert version.snapshot["targets"][0]["index_name"] == "项目综合评价"

    contract = await db.get(ContractModel, 1)
    contract.approval_status = "pending_coo"
    await db.flush()
    with pytest.raises(CustomException) as in_flight:
        await ContractService(_auth(1, "管理员"), db).transfer(
            data=ContractTransferSchema(
                contract_id=1, new_party_b_id=3, reason="审批中换人"
            )
        )
    assert "审批或签约进行中" in in_flight.value.msg
    contract.approval_status = "ceo_approved"
    await db.flush()

    contract.archived_at = contract.created_time
    await db.flush()
    with pytest.raises(CustomException) as archived:
        await ContractService(_auth(1, "管理员"), db).transfer(
            data=ContractTransferSchema(
                contract_id=1, new_party_b_id=4, reason="再次变更"
            )
        )
    assert "已归档" in archived.value.msg


async def test_archive_only_finalized_and_blocks_writes(db) -> None:
    await _seed(db)
    admin = ContractService(_auth(1, "管理员"), db)
    result = await admin.archive(
        data=ContractArchiveSchema(period_code="TEST-H2", reason="年度归档")
    )
    assert (result.archived_count, result.skipped_count) == (0, 1)

    db.add(
        ScoreReviewModel(
            period_id=1,
            dept_id=11,
            dept_name="室内BU",
            status="finalized",
            review_stage="finalized",
            final_score=Decimal("90"),
        )
    )
    await db.flush()
    # 仅评价定稿、P8 未核定：不能提前归档。
    result = await admin.archive(
        data=ContractArchiveSchema(period_code="TEST-H2", reason="年度归档")
    )
    assert (result.archived_count, result.skipped_count) == (0, 1)

    db.add(
        PerfSummaryModel(
            period_id=1, dept_id=11, dept_name="室内BU", status="ceo_reviewed"
        )
    )
    await db.flush()
    result = await admin.archive(
        data=ContractArchiveSchema(period_code="TEST-H2", reason="年度归档")
    )
    assert result.archived_count == 1 and result.dept_names == ["室内BU"]
    contract = await db.get(ContractModel, 1)
    assert contract.archived_at is not None and contract.archive_reason == "年度归档"

    again = await admin.archive(data=ContractArchiveSchema(period_code="TEST-H2"))
    assert again.archived_count == 0
    with pytest.raises(CustomException) as blocked:
        await ContractService(_auth(1, "管理员"), db).transfer(
            data=ContractTransferSchema(
                contract_id=1, new_party_b_id=4, reason="归档后变更"
            )
        )
    assert "已归档" in blocked.value.msg
