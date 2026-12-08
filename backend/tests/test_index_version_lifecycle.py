"""P3.2 指标版本与生命周期治理。

覆盖：
- 正式指标首次生效写 V1（完整字段/部门/取数源/操作人）；
- 变更与废弃落地追加不可变版本，记录 before_snapshot、差异与变更原因；
- 基准版本并发校验、重复落地幂等、同名指标不自动合并；
- 驳回不影响正式指标，废弃逻辑失效，历史合约快照保留。
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.api.v1.routers  # noqa: F401  SQLAlchemy relationship registration
from app.common.enums import RET
from app.core.base_model import MappedBase
from app.core.base_schema import AuthSchema
from app.core.exceptions import CustomException
from app.modules.perf.contract.contract_service import ContractService
from app.modules.perf.contract.model import ContractModel, ContractTargetModel
from app.modules.perf.index.change_service import IndexChangeService
from app.modules.perf.index.library_service import IndexLibraryService
from app.modules.perf.index.model import IndexChangeModel, IndexLibraryModel, IndexLibraryVersionModel
from app.modules.perf.index.schema import IndexCreateSchema, IndexUpdateSchema
from app.modules.perf.org.model import DeptProfileModel
from app.modules.perf.period.model import PeriodModel
from app.modules.system.dept.model import DeptModel
from app.modules.system.role.model import RoleModel
from app.modules.system.user.model import UserModel, UserRolesModel
from tests.index_workflow_support import business_auth, install_index_workflows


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
def auth() -> AuthSchema:
    return business_auth(1, "指标管理员", dept_id=1)


async def _seed(db) -> None:
    db.add_all(
        [
            DeptModel(id=1, name="一级部门", code="D001", status=0, order=0),
            DeptModel(id=2, name="二级部门", code="D002", status=0, order=0, parent_id=1),
            DeptModel(id=3, name="取数源部门", code="D003", status=0, order=0),
            DeptProfileModel(dept_id=1, dept_type="经营体"),
            DeptProfileModel(dept_id=2, dept_type="经营体"),
            DeptProfileModel(dept_id=3, dept_type="经营体"),
            UserModel(id=1, username="index_admin", name="指标管理员", password="unused"),
            RoleModel(id=1, name="总裁办运营", code="president_office_ops", duty_code="president_office_ops"),
            RoleModel(id=2, name="分管EMT", code="emt", duty_code="emt"),
            RoleModel(id=3, name="COO", code="coo", duty_code="coo"),
            UserRolesModel(user_id=1, role_id=1),
            UserRolesModel(user_id=1, role_id=2),
            UserRolesModel(user_id=1, role_id=3),
        ]
    )
    await db.flush()
    await install_index_workflows(db)


def _create_payload(**overrides) -> IndexCreateSchema:
    payload = {
        "name": "版本指标",
        "index_type": "业务指标",
        "definition": "初始定义",
        "source_dept_id": 3,
        "dept_ids": [1],
        "change_reason": "首次入库",
    }
    payload.update(overrides)
    return IndexCreateSchema(**payload)


async def _approve_all(service: IndexChangeService, change_id: int, rounds: int = 3) -> None:
    for _ in range(rounds):
        await service.approve(change_id, None)


async def _create_index(db, auth, **overrides) -> IndexLibraryModel:
    change = await IndexLibraryService(auth, db).create_application(_create_payload(**overrides))
    await _approve_all(IndexChangeService(auth, db), int(change.id))
    row = await db.scalar(select(IndexChangeModel).where(IndexChangeModel.id == change.id))
    assert row is not None and row.index_id is not None
    index = await db.scalar(select(IndexLibraryModel).where(IndexLibraryModel.id == row.index_id))
    assert index is not None
    return index


async def _versions(db, index_id: int) -> list[IndexLibraryVersionModel]:
    rows = await db.scalars(
        select(IndexLibraryVersionModel)
        .where(IndexLibraryVersionModel.index_id == index_id)
        .order_by(IndexLibraryVersionModel.version)
    )
    return list(rows)


# --------------------------------------------------------------------------- #
# 版本生成与快照完整性
# --------------------------------------------------------------------------- #
async def test_first_effective_index_writes_full_v1_snapshot(db, auth) -> None:
    await _seed(db)
    index = await _create_index(db, auth)

    rows = await _versions(db, int(index.id))
    assert [row.version for row in rows] == [1]
    v1 = rows[0]
    assert v1.change_type == "create"
    assert v1.change_id is not None
    assert v1.before_snapshot is None and v1.diff is None
    assert v1.change_reason == "首次入库"
    assert (v1.operator_id, v1.operator_name) == (1, "指标管理员")
    assert v1.effective_from is not None

    snapshot = v1.snapshot
    assert snapshot["name"] == "版本指标"
    assert snapshot["code"] == index.code
    assert snapshot["indexType"] == "业务指标"
    assert snapshot["definition"] == "初始定义"
    assert snapshot["deptIds"] == [1]
    assert snapshot["deptNames"] == ["一级部门"]
    assert snapshot["dataSourceId"] == 3
    assert snapshot["dataSourceName"] == "取数源部门"
    assert snapshot["status"] == 0
    assert snapshot["version"] == 1
    assert snapshot["effectiveAt"]
    assert snapshot["creatorName"] == "指标管理员"

    # 版本历史接口同样返回操作人与原因
    listed = await IndexLibraryService(auth, db).versions(int(index.id))
    assert listed[0].operator_name == "指标管理员"
    assert listed[0].change_reason == "首次入库"


async def test_update_appends_immutable_v2_with_diff(db, auth) -> None:
    await _seed(db)
    index = await _create_index(db, auth)
    v1 = (await _versions(db, int(index.id)))[0]
    v1_snapshot = v1.snapshot
    v1_before = v1.before_snapshot

    change = await IndexLibraryService(auth, db).update_application(
        int(index.id),
        IndexUpdateSchema(definition="调整后的定义", dept_ids=[], change_reason="口径调整"),
    )
    assert change.base_version == 1
    await _approve_all(IndexChangeService(auth, db), int(change.id))

    rows = await _versions(db, int(index.id))
    assert [row.version for row in rows] == [1, 2]
    v2 = rows[1]
    assert v2.change_type == "update"
    assert v2.change_reason == "口径调整"
    assert v2.before_snapshot == v1_snapshot
    assert v2.snapshot["definition"] == "调整后的定义"
    assert v2.snapshot["deptIds"] == [] and v2.snapshot["depts"] is None
    assert v2.diff is not None
    updated = {item["name"]: item for item in v2.diff["fieldsUpdated"]}
    assert updated["definition"]["oldValue"] == "初始定义"
    assert updated["definition"]["newValue"] == "调整后的定义"
    assert updated["deptIds"]["newValue"] == []
    assert v2.diff["previousVersion"] == 1

    # 历史版本不可修改
    await db.refresh(v1)
    assert v1.snapshot == v1_snapshot and v1.before_snapshot == v1_before
    await db.refresh(index)
    assert index.version == 2


async def test_delete_writes_new_version_and_keeps_history(db, auth) -> None:
    await _seed(db)
    index = await _create_index(db, auth)
    change_nos = await IndexLibraryService(auth, db).delete_applications([int(index.id)], reason="业务不再适用")
    assert len(change_nos) == 1
    change = await db.scalar(
        select(IndexChangeModel).where(IndexChangeModel.index_id == index.id, IndexChangeModel.change_type == "delete")
    )
    assert change is not None
    # 废弃原因落到审批单快照与操作历史（1207 评审：原因必填）
    assert (change.after_data or {}).get("changeReason") == "业务不再适用"
    assert any(entry.get("reason") == "指标废弃：业务不再适用" for entry in change.approval_history or [])
    await _approve_all(IndexChangeService(auth, db), int(change.id))

    rows = await _versions(db, int(index.id))
    assert [row.version for row in rows] == [1, 2]
    v2 = rows[1]
    assert v2.change_type == "delete"
    assert v2.change_reason == "业务不再适用"
    assert v2.snapshot["status"] == 1 and v2.snapshot["expiredAt"]
    assert v2.before_snapshot == rows[0].snapshot
    updated = {item["name"] for item in v2.diff["fieldsUpdated"]}
    assert {"status", "expiredAt", "version"} <= updated
    await db.refresh(index)
    assert index.status == 1 and index.expired_at is not None


async def test_reject_does_not_touch_index_or_versions(db, auth) -> None:
    await _seed(db)
    index = await _create_index(db, auth)
    change = await IndexLibraryService(auth, db).update_application(int(index.id), IndexUpdateSchema(change_reason="测试变更原因", definition="不会生效"))
    # 审批期间原指标与版本保持有效
    await db.refresh(index)
    assert index.version == 1 and index.definition == "初始定义"
    await IndexChangeService(auth, db).reject(int(change.id), None, "不符合要求")

    await db.refresh(index)
    assert index.version == 1 and index.definition == "初始定义"
    assert [row.version for row in await _versions(db, int(index.id))] == [1]


async def test_repeated_approve_is_idempotent(db, auth) -> None:
    await _seed(db)
    index = await _create_index(db, auth)
    create_change = await db.scalar(
        select(IndexLibraryVersionModel.change_id).where(IndexLibraryVersionModel.index_id == index.id)
    )

    again = await IndexChangeService(auth, db).approve(int(create_change), None)
    assert again.status == "approved"
    assert [row.version for row in await _versions(db, int(index.id))] == [1]
    assert len((await db.scalars(select(IndexLibraryModel).where(IndexLibraryModel.name == "版本指标"))).all()) == 1


# --------------------------------------------------------------------------- #
# 并发基准版本与同名指标
# --------------------------------------------------------------------------- #
async def test_stale_base_version_cannot_overwrite_newer_version(db, auth) -> None:
    await _seed(db)
    index = await _create_index(db, auth)
    library = IndexLibraryService(auth, db)
    changes = IndexChangeService(auth, db)

    stale = await library.update_application(int(index.id), IndexUpdateSchema(change_reason="测试变更原因", definition="旧申请定义"))
    # 把旧申请推进到 COO 轮，模拟审批期间另一份变更先落地
    await changes.approve(int(stale.id), None)
    await changes.approve(int(stale.id), None)

    winner = await library.update_application(int(index.id), IndexUpdateSchema(change_reason="测试变更原因", definition="新申请定义"))
    await _approve_all(changes, int(winner.id))
    await db.refresh(index)
    assert index.version == 2 and index.definition == "新申请定义"

    with pytest.raises(CustomException) as exc:
        # 用保存点模拟请求事务回滚，避免把失败的 status 写入测试事务
        async with db.begin_nested():
            await changes.approve(int(stale.id), None)
    assert exc.value.code == RET.CONFLICT.code
    assert "V1" in exc.value.msg and "V2" in exc.value.msg

    db.expire_all()
    still = await db.scalar(select(IndexChangeModel).where(IndexChangeModel.id == stale.id))
    assert still is not None and still.status == "pending_workflow"
    await db.refresh(index)
    assert index.version == 2 and index.definition == "新申请定义"
    assert [row.version for row in await _versions(db, int(index.id))] == [1, 2]


async def test_same_name_create_is_rejected_until_deprecated(db, auth) -> None:
    """生效库内不允许重名；指标废弃后同名新增不再受阻。"""
    await _seed(db)
    first = await _create_index(db, auth, name="同名指标")

    with pytest.raises(CustomException) as exc:
        await IndexLibraryService(auth, db).create_application(_create_payload(name="同名指标"))
    assert exc.value.code == RET.CONFLICT.code
    assert exc.value.data and exc.value.data["matches"][0]["id"] == int(first.id)

    # 已废弃指标不阻断同名新增
    first.status = 1
    await db.flush()
    second = await _create_index(db, auth, name="同名指标")
    assert int(second.id) != int(first.id)
    assert second.code != first.code
    assert [version.version for version in await _versions(db, int(second.id))] == [1]


async def test_legacy_index_without_versions_falls_back_to_application_snapshot(db, auth) -> None:
    await _seed(db)
    legacy = IndexLibraryModel(
        name="存量指标",
        code="B900",
        index_type="业务指标",
        category="通用业务",
        definition="存量定义",
        source_dept_id=3,
        status=0,
        version=1,
        effective_at=datetime.now(UTC),
    )
    db.add(legacy)
    await db.flush()

    change = await IndexLibraryService(auth, db).update_application(int(legacy.id), IndexUpdateSchema(change_reason="测试变更原因", definition="存量更新"))
    assert change.base_version == 1
    await _approve_all(IndexChangeService(auth, db), int(change.id))

    rows = await _versions(db, int(legacy.id))
    assert [row.version for row in rows] == [2]
    assert rows[0].before_snapshot is not None
    assert rows[0].before_snapshot["definition"] == "存量定义"
    assert rows[0].diff is not None


# --------------------------------------------------------------------------- #
# 废弃保护与历史引用
# --------------------------------------------------------------------------- #
async def test_historical_contract_snapshot_survives_deprecation(db, auth) -> None:
    await _seed(db)
    index = await _create_index(db, auth)
    db.add(PeriodModel(id=1, period_code="P-TEST", name="测试周期", is_current=True))
    snapshot = {
        "library_id": index.id,
        "library_uuid": index.uuid,
        "version": 1,
        "name": index.name,
        "definition": index.definition,
    }
    db.add(ContractModel(id=1, period_id=1, dept_id=3, dept_name="取数源部门", sign_status="both_signed"))
    db.add(
        ContractTargetModel(
            contract_id=1,
            seq=1,
            source="library",
            index_name=index.name,
            index_library_id=str(index.id),
            index_library_uuid=index.uuid,
            index_snapshot=snapshot,
        )
    )
    await db.flush()

    await IndexLibraryService(auth, db).delete_applications([int(index.id)], reason="业务不再适用")
    change = await db.scalar(
        select(IndexChangeModel).where(IndexChangeModel.index_id == index.id, IndexChangeModel.change_type == "delete")
    )
    assert change is not None
    # 废弃原因落到审批单快照与操作历史（1207 评审：原因必填）
    assert (change.after_data or {}).get("changeReason") == "业务不再适用"
    assert any(entry.get("reason") == "指标废弃：业务不再适用" for entry in change.approval_history or [])
    await _approve_all(IndexChangeService(auth, db), int(change.id))

    target = await db.scalar(select(ContractTargetModel).where(ContractTargetModel.contract_id == 1))
    assert target is not None
    assert target.index_library_uuid == index.uuid
    assert target.index_snapshot == snapshot

    with pytest.raises(CustomException):
        ContractService(auth, db)._load_library_source(libraries={int(index.id): index}, raw_id=str(index.id))
