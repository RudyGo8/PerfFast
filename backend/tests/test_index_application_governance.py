"""P3.3 指标申请与待确认指标库治理。

覆盖：
- 申请编号、发起身份、变更原因、基准版本与完整操作历史；
- 名称归一化查重、生效库重名硬拦截（含改名与落地兜底）、在途重复提交拦截、request_id 幂等；
- 审批期间正式数据与申请数据隔离、驳回后重新提交、终态不可修改；
- 历史申请缺少基准版本时拒绝落地、停用指标不可变更；
- 按申请ID幂等落地、终态幂等返回的数据访问校验；
- 待确认指标库的来源字段、权限、状态守卫、行锁与完整历史。
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.api.v1.routers  # noqa: F401  SQLAlchemy relationship registration
from app.common.enums import RET
from app.core.base_model import MappedBase
from app.core.base_schema import AuthSchema
from app.core.exceptions import CustomException
from app.modules.perf.index.change_service import IndexChangeService
from app.modules.perf.index.constants import normalize_index_name
from app.modules.perf.index.library_service import IndexLibraryService
from app.modules.perf.index.model import IndexChangeModel, IndexLibraryModel, IndexLibraryVersionModel
from app.modules.perf.index.pending_service import PendingIndexService
from app.modules.perf.index.schema import (
    IndexChangeQueryParam,
    IndexCreateSchema,
    IndexUpdateSchema,
    PendingIndexCreateSchema,
    PendingIndexQueryParam,
    PendingIndexSubmitSchema,
    PendingIndexUpdateSchema,
)
from app.modules.perf.org.model import DeptProfileModel
from app.modules.perf.period.model import PeriodModel
from app.modules.system.dept.model import DeptModel
from app.modules.system.role.model import RoleModel
from app.modules.system.user.model import UserModel, UserRolesModel
from tests.index_workflow_support import approval_document, business_auth, install_index_workflows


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


@pytest.fixture
def editor_auth() -> AuthSchema:
    return business_auth(2, "编制人", "editor", kind="dept", dept_id=2)


@pytest.fixture
def ops_auth() -> AuthSchema:
    return business_auth(3, "总裁办运营", dept_id=3)


async def _seed(db) -> None:
    db.add_all(
        [
            DeptModel(id=1, name="一级部门", code="D001", status=0, order=0),
            DeptModel(id=2, name="二级部门", code="D002", status=0, order=0, parent_id=1),
            DeptModel(id=3, name="取数源部门", code="D003", status=0, order=0),
            DeptProfileModel(dept_id=1, dept_type="经营体"),
            DeptProfileModel(dept_id=2, dept_type="经营体"),
            DeptProfileModel(dept_id=3, dept_type="经营体"),
            UserModel(id=1, username="index_admin", name="指标管理员", password="unused", dept_id=1),
            UserModel(id=2, username="index_editor", name="编制人", password="unused", dept_id=2),
            UserModel(id=3, username="index_ops", name="总裁办运营", password="unused", dept_id=3),
            RoleModel(id=1, name="总裁办运营", code="president_office_ops", duty_code="president_office_ops"),
            RoleModel(id=2, name="分管EMT", code="emt", duty_code="emt"),
            RoleModel(id=3, name="COO", code="coo", duty_code="coo"),
            RoleModel(id=4, name="编制人", code="editor", duty_code="editor"),
            UserRolesModel(user_id=1, role_id=1),
            UserRolesModel(user_id=1, role_id=2),
            UserRolesModel(user_id=1, role_id=3),
            UserRolesModel(user_id=2, role_id=4),
            UserRolesModel(user_id=3, role_id=1),
        ]
    )
    await db.flush()
    await install_index_workflows(db)


def _create_payload(**overrides) -> IndexCreateSchema:
    payload = {
        "name": "申请治理指标",
        "index_type": "业务指标",
        "definition": "定义与计算公式",
        "source_dept_id": 3,
        "dept_ids": [1],
        "change_reason": "首次入库",
    }
    payload.update(overrides)
    return IndexCreateSchema(**payload)


async def _approve_all(service: IndexChangeService, change_id: int, rounds: int = 3) -> None:
    for _ in range(rounds):
        await service.approve(change_id, None)


async def _create_index(db, auth, name: str = "申请治理指标", **overrides) -> IndexLibraryModel:
    change = await IndexLibraryService(auth, db).create_application(_create_payload(name=name, **overrides))
    await _approve_all(IndexChangeService(auth, db), int(change.id))
    row = await db.scalar(select(IndexChangeModel).where(IndexChangeModel.id == change.id))
    assert row is not None and row.index_id is not None
    index = await db.scalar(select(IndexLibraryModel).where(IndexLibraryModel.id == row.index_id))
    assert index is not None
    return index


def _candidate(**overrides) -> PendingIndexCreateSchema:
    payload = {
        "index_name": "候选来源指标",
        "index_type": "业务指标",
        "measurement_dimension": "%",
        "annual_target_value": "95",
        "source_type": "contract",
        "source_contract_id": 88,
        "source_contract_uuid": "contract-uuid-88",
        "source_contract_name": "2026年度经营合约",
        "source_dept_name": "来源部门",
        "owner_dept_name": "一级部门",
    }
    payload.update(overrides)
    return PendingIndexCreateSchema(**payload)


async def _count_changes(db) -> int:
    return int(await db.scalar(select(func.count()).select_from(IndexChangeModel)) or 0)


# --------------------------------------------------------------------------- #
# 申请治理：编号、身份、历史、隔离与重新提交
# --------------------------------------------------------------------------- #
async def test_application_records_number_identity_reason_and_history(db, auth) -> None:
    await _seed(db)
    library = IndexLibraryService(auth, db)
    changes = IndexChangeService(auth, db)

    created = await library.create_application(_create_payload(request_id="req-1"))
    assert created.change_no == "IC000001"
    assert created.submit_count == 1
    assert created.applicant_dept_name == "一级部门"
    assert set(created.applicant_role_names or []) == {"president_office_ops"}
    assert created.approval_history and created.approval_history[0]["action"] == "submit"
    assert created.approval_history[0]["reason"] == "首次入库"

    await _approve_all(changes, int(created.id))
    row = await db.scalar(select(IndexChangeModel).where(IndexChangeModel.id == created.id))
    assert row is not None and row.status == "approved"
    assert [entry["action"] for entry in row.approval_history or []] == ["submit", "approve", "approve", "approve"]
    assert [entry["status"] for entry in row.approval_history or []] == ["pending_workflow", "pending_workflow", "pending_workflow", "approved"]
    assert all(entry["operatorName"] for entry in row.approval_history or [])

    # 申请编号可检索，且与审批单一一对应
    page = await changes.page(search=IndexChangeQueryParam(change_no="IC000001"))
    assert [item.id for item in page.items] == [created.id]


async def test_approval_does_not_touch_library_and_rejection_allows_new_application(db, auth) -> None:
    await _seed(db)
    library = IndexLibraryService(auth, db)
    changes = IndexChangeService(auth, db)

    first = await library.create_application(_create_payload(name="隔离指标"))
    await changes.approve(int(first.id), None)
    await changes.approve(int(first.id), None)
    # 审批期间正式指标库没有任何写入
    assert await db.scalar(select(func.count()).select_from(IndexLibraryModel)) == 0
    await changes.reject(int(first.id), None, "定义不清晰")

    with pytest.raises(CustomException, match="不允许审批"):
        await changes.approve(int(first.id), None)

    # 驳回后按规则重新提交：新申请单，原申请保持已驳回且内容不变
    second = await library.create_application(_create_payload(name="隔离指标", change_reason="按意见修改"))
    assert second.id != first.id and second.change_no != first.change_no
    await _approve_all(changes, int(second.id))
    assert await db.scalar(select(func.count()).select_from(IndexLibraryModel)) == 1

    original = await db.scalar(select(IndexChangeModel).where(IndexChangeModel.id == first.id))
    assert original is not None and original.status == "rejected"
    assert original.after_data["definition"] == "定义与计算公式"
    assert [entry["action"] for entry in original.approval_history or []] == ["submit", "approve", "approve", "reject"]
    assert all(entry["status"] != "approved" for entry in original.approval_history or [])


# --------------------------------------------------------------------------- #
# 查重与幂等
# --------------------------------------------------------------------------- #
async def test_duplicate_check_normalizes_and_blocks_same_name(db, auth) -> None:
    """生效库内不允许重名：归一后同名的申请一律拒绝，不能靠确认参数强行新增。"""
    await _seed(db)
    library = IndexLibraryService(auth, db)
    index = await _create_index(db, auth, name="营收 增长率")

    checked = await library.check_duplicate("  营收（增长率） ")
    assert [match.id for match in checked.matches] == [int(index.id)]
    assert checked.normalized_name == "营收增长率"
    match = checked.matches[0]
    assert (match.code, match.index_type, match.definition, match.status) == (index.code, "业务指标", "定义与计算公式", 0)

    before = await _count_changes(db)
    for attempt in ("营收增长率", "  营收（增长率） "):
        with pytest.raises(CustomException) as exc:
            await library.create_application(_create_payload(name=attempt))
        assert exc.value.code == RET.CONFLICT.code
        assert exc.value.data and exc.value.data["matches"][0]["id"] == int(index.id)
    assert await _count_changes(db) == before

    # 同名在途新增申请：同样拒绝，禁止重复提交
    pending = await library.create_application(_create_payload(name="在途指标"))
    assert pending.status == "pending_workflow"
    with pytest.raises(CustomException) as exc:
        await library.create_application(_create_payload(name="在途指标"))
    assert exc.value.code == RET.CONFLICT.code
    assert exc.value.data and exc.value.data["applications"][0]["id"] == pending.id


async def test_landing_rejects_name_taken_after_submission(db, auth) -> None:
    """提交后、落地前被同名生效指标占位时，落地明确报冲突而不是产生重名。"""
    await _seed(db)
    change = await IndexLibraryService(auth, db).create_application(_create_payload(name="并发重名指标"))
    db.add(
        IndexLibraryModel(
            name="并发重名指标",
            name_norm=normalize_index_name("并发重名指标"),
            code="B999",
            index_type="业务指标",
            category="通用业务",
            definition="并发占位",
            source_dept_id=3,
            status=0,
        )
    )
    await db.flush()

    with pytest.raises(CustomException) as exc:
        async with db.begin_nested():
            await _approve_all(IndexChangeService(auth, db), int(change.id))
    assert exc.value.code == RET.CONFLICT.code
    assert "并发重名指标" in exc.value.msg


async def test_change_stats_and_my_scopes_follow_engine_state(db, auth) -> None:
    """统计卡与「待我审批/我已审批」视角：引擎待办与审批记录同口径。"""
    await _seed(db)
    library = IndexLibraryService(auth, db)
    service = IndexChangeService(auth, db)

    created = await library.create_application(_create_payload(name="统计指标"))
    stats = await service.stats()
    assert (stats.total, stats.in_review, stats.approved, stats.rejected) == (1, 1, 0, 0)
    assert (stats.todo, stats.done) == (1, 0)
    todo = await service.page(search=IndexChangeQueryParam(scope="todo"))
    assert [item.id for item in todo.items] == [created.id]
    assert (await service.page(search=IndexChangeQueryParam(scope="done"))).total == 0

    await _approve_all(service, int(created.id))
    stats = await service.stats()
    assert (stats.total, stats.in_review, stats.approved, stats.rejected) == (1, 0, 1, 0)
    assert (stats.todo, stats.done) == (0, 1)
    assert (await service.page(search=IndexChangeQueryParam(scope="done"))).total == 1
    assert (await service.page(search=IndexChangeQueryParam(scope="todo"))).total == 0
    assert (await service.page(search=IndexChangeQueryParam(status_group="approved"))).total == 1
    assert (await service.page(search=IndexChangeQueryParam(keyword=str(created.change_no)))).total == 1

    now = datetime.now(UTC)
    assert (
        await service.page(search=IndexChangeQueryParam(applied_from=now + timedelta(days=1)))
    ).total == 0
    assert (
        await service.page(
            search=IndexChangeQueryParam(
                applied_from=now - timedelta(days=1), applied_to=now + timedelta(days=1)
            )
        )
    ).total == 1


async def test_update_cannot_rename_to_another_active_name(db, auth) -> None:
    """改名同样受重名约束：不能改成其他生效指标的名称，改成自己的名称不影响。"""
    await _seed(db)
    library = IndexLibraryService(auth, db)
    first = await _create_index(db, auth, name="原名指标")
    second = await _create_index(db, auth, name="另一指标")

    with pytest.raises(CustomException) as exc:
        await library.update_application(int(second.id), IndexUpdateSchema(change_reason="测试变更原因", name=" 原名指标 "))
    assert exc.value.code == RET.CONFLICT.code
    assert exc.value.data and exc.value.data["matches"][0]["id"] == int(first.id)

    # 改回自身名称不算重名（归一后相同直接跳过校验）
    same = await library.update_application(int(second.id), IndexUpdateSchema(change_reason="测试变更原因", name="另一 指标"))
    assert same.after_data["name"] == "另一 指标"


async def test_request_id_makes_create_and_update_idempotent(db, auth) -> None:
    await _seed(db)
    library = IndexLibraryService(auth, db)

    first = await library.create_application(_create_payload(name="幂等申请", request_id="create-1"))
    again = await library.create_application(_create_payload(name="幂等申请", request_id="create-1"))
    assert again.id == first.id
    assert await db.scalar(
        select(func.count()).select_from(IndexChangeModel).where(IndexChangeModel.request_id == "create-1")
    ) == 1

    index = await _create_index(db, auth, name="幂等修改")
    update = await library.update_application(
        int(index.id), IndexUpdateSchema(change_reason="测试变更原因", definition="第一次定义", request_id="update-1")
    )
    repeat = await library.update_application(
        int(index.id), IndexUpdateSchema(change_reason="测试变更原因", definition="第一次定义", request_id="update-1")
    )
    assert repeat.id == update.id
    assert repeat.after_data["definition"] == "第一次定义"

    # 同一幂等键不能复用于不同内容，避免网络重试掩盖误操作。
    with pytest.raises(CustomException) as exc:
        await library.update_application(
            int(index.id), IndexUpdateSchema(change_reason="测试变更原因", definition="第二次定义", request_id="update-1")
        )
    assert exc.value.code == RET.CONFLICT.code


# --------------------------------------------------------------------------- #
# 基准版本 / 指标状态 / 按申请ID幂等
# --------------------------------------------------------------------------- #
async def test_legacy_application_without_base_version_cannot_land(db, auth) -> None:
    await _seed(db)
    index = await _create_index(db, auth, name="存量申请指标")

    legacy = IndexChangeModel(
        change_no="IC900001",
        change_type="update",
        index_id=index.id,
        index_name=index.name,
        base_version=None,
        before_data={},
        after_data={"definition": "旧申请定义"},
        status="pending_ops",
        current_round=1,
        total_rounds=1,
        applicant_id=1,
        applicant_name="指标管理员",
        approval_history=[],
    )
    db.add(legacy)
    await db.flush()

    with pytest.raises(CustomException, match="缺少基准版本"):
        # 保存点模拟请求事务回滚，避免失败落地时已写入的审批字段留在测试事务里
        async with db.begin_nested():
            await IndexChangeService(auth, db).approve(int(legacy.id), None)
    await db.refresh(index)
    assert index.version == 1 and index.definition == "定义与计算公式"

    # 历史申请仍可按 before_data.version 恢复基准版本
    recoverable = IndexChangeModel(
        change_no="IC900002",
        change_type="update",
        index_id=index.id,
        index_name=index.name,
        base_version=None,
        before_data={"version": 1, "definition": "定义与计算公式"},
        after_data={"definition": "历史申请定义"},
        status="pending_ops",
        current_round=1,
        total_rounds=1,
        applicant_id=1,
        applicant_name="指标管理员",
        approval_history=[],
    )
    db.add(recoverable)
    await db.flush()
    await IndexChangeService(auth, db).approve(int(recoverable.id), None)
    await db.refresh(index)
    assert index.version == 2 and index.definition == "历史申请定义"


async def test_disabled_index_rejects_update_and_delete_landing(db, auth) -> None:
    await _seed(db)
    index = await _create_index(db, auth, name="停用保护指标")
    index.status = 1
    await db.flush()

    with pytest.raises(CustomException, match="已停用"):
        await IndexLibraryService(auth, db).update_application(int(index.id), IndexUpdateSchema(change_reason="测试变更原因", definition="不能改"))
    assert await IndexLibraryService(auth, db).delete_applications([int(index.id)]) == []

    legacy_delete = IndexChangeModel(
        change_no="IC900003",
        change_type="delete",
        index_id=index.id,
        index_name=index.name,
        base_version=1,
        before_data={"version": 1},
        status="pending_ops",
        current_round=1,
        total_rounds=1,
        applicant_id=1,
        applicant_name="指标管理员",
        approval_history=[],
    )
    db.add(legacy_delete)
    await db.flush()
    with pytest.raises(CustomException, match="已停用"):
        async with db.begin_nested():
            await IndexChangeService(auth, db).approve(int(legacy_delete.id), None)


async def test_landing_is_idempotent_by_application_id(db, auth) -> None:
    await _seed(db)
    library = IndexLibraryService(auth, db)
    changes = IndexChangeService(auth, db)

    created = await library.create_application(_create_payload(name="申请幂等落地"))
    await _approve_all(changes, int(created.id))
    row = await db.scalar(select(IndexChangeModel).where(IndexChangeModel.id == created.id))
    assert row is not None and row.index_id is not None
    index = await db.scalar(select(IndexLibraryModel).where(IndexLibraryModel.id == row.index_id))
    assert index is not None and index.source_change_id == created.id

    version = await db.scalar(select(IndexLibraryVersionModel).where(IndexLibraryVersionModel.change_id == created.id))
    assert version is not None and version.index_id == index.id

    # 同一申请重复落地：走申请ID幂等返回，不再生成指标或版本
    again = await changes.approve(int(created.id), None)
    assert again.status == "approved"
    await changes._apply_create(row, auth.user)
    await db.flush()
    assert await db.scalar(select(func.count()).select_from(IndexLibraryModel)) == 1
    assert await db.scalar(
        select(func.count()).select_from(IndexLibraryVersionModel).where(IndexLibraryVersionModel.index_id == index.id)
    ) == 1


async def test_update_and_delete_landing_are_idempotent_by_application_id(db, auth) -> None:
    await _seed(db)
    index = await _create_index(db, auth, name="变更幂等落地")
    changes = IndexChangeService(auth, db)

    update = await IndexLibraryService(auth, db).update_application(
        int(index.id), IndexUpdateSchema( definition="幂等修改后的定义", change_reason="幂等修改")
    )
    await _approve_all(changes, int(update.id))
    update_row = await db.scalar(select(IndexChangeModel).where(IndexChangeModel.id == update.id))
    assert update_row is not None
    await db.refresh(index)
    assert index.version == 2
    await changes._apply_update(update_row, auth.user)
    await db.flush()
    await db.refresh(index)
    assert index.version == 2  # 同一申请二次落地不再推进版本

    await IndexLibraryService(auth, db).delete_applications([int(index.id)])
    delete_id = await db.scalar(
        select(IndexChangeModel.id).where(IndexChangeModel.index_id == index.id, IndexChangeModel.change_type == "delete")
    )
    assert delete_id is not None
    await _approve_all(changes, int(delete_id))
    delete_row = await db.scalar(select(IndexChangeModel).where(IndexChangeModel.id == delete_id))
    assert delete_row is not None
    await db.refresh(index)
    assert index.version == 3 and index.status == 1
    await changes._apply_delete(delete_row, auth.user)
    await db.flush()
    await db.refresh(index)
    assert index.version == 3 and index.status == 1


async def test_idempotent_approve_checks_current_operator_access(db, auth, editor_auth, ops_auth) -> None:
    await _seed(db)
    created = await IndexLibraryService(auth, db).create_application(_create_payload(name="访问校验指标"))
    await _approve_all(IndexChangeService(auth, db), int(created.id))

    with pytest.raises(CustomException) as exc:
        await IndexChangeService(editor_auth, db).approve(int(created.id), None)
    assert exc.value.code == RET.FORBIDDEN.code

    # 申请人或总裁办运营可重复获取已通过申请
    assert (await IndexChangeService(auth, db).approve(int(created.id), None)).status == "approved"
    assert (await IndexChangeService(ops_auth, db).approve(int(created.id), None)).status == "approved"


# --------------------------------------------------------------------------- #
# 待确认指标库：权限、状态、来源、历史与并发
# --------------------------------------------------------------------------- #
async def test_pending_library_permissions_and_state_guards(db, auth, editor_auth, ops_auth) -> None:
    await _seed(db)
    pending = PendingIndexService(auth, db)
    candidate = await pending.create(_candidate())

    for call in (
        lambda: PendingIndexService(editor_auth, db).update(int(candidate.id), PendingIndexUpdateSchema(change_reason="测试变更原因", weight="10")),
        lambda: PendingIndexService(editor_auth, db).delete([int(candidate.id)]),
        lambda: PendingIndexService(editor_auth, db).submit(
            PendingIndexSubmitSchema(id=int(candidate.id), definition="定义", source_dept_id=3)
        ),
    ):
        with pytest.raises(CustomException) as exc:
            await call()
        assert exc.value.code == RET.FORBIDDEN.code

    updated = await PendingIndexService(ops_auth, db).update(int(candidate.id), PendingIndexUpdateSchema(change_reason="测试变更原因", weight="10"))
    assert updated.id == candidate.id and updated.weight == "10"

    submitted = await PendingIndexService(ops_auth, db).submit(
        PendingIndexSubmitSchema(id=int(candidate.id), definition="收录定义", source_dept_id=3)
    )
    assert submitted.status == "in_approval"
    with pytest.raises(CustomException, match="不可编辑"):
        await pending.update(int(candidate.id), PendingIndexUpdateSchema(change_reason="测试变更原因", weight="20"))
    with pytest.raises(CustomException, match="不可删除"):
        await pending.delete([int(candidate.id)])
    with pytest.raises(CustomException, match="当前状态不可"):
        await pending.submit(PendingIndexSubmitSchema(id=int(candidate.id), definition="再次收录", source_dept_id=3))

    await IndexChangeService(auth, db).approve(int(candidate.id), None)
    assert (await pending.page(search=PendingIndexQueryParam(status="approved"))).total == 1
    with pytest.raises(CustomException, match="不可编辑"):
        await pending.update(int(candidate.id), PendingIndexUpdateSchema(change_reason="测试变更原因", weight="30"))
    with pytest.raises(CustomException, match="不可删除"):
        await pending.delete([int(candidate.id)])


async def test_index_collab_cannot_submit_inclusion(db, auth) -> None:
    """指标收录审批发起节点为总裁办运营，协同管理人员不能发起收录。"""
    await _seed(db)
    db.add(RoleModel(id=5, name="指标协同管理人员", code="index_collab", duty_code="index_collab"))
    db.add(UserModel(id=4, username="index_collab_user", name="指标协同人员", password="unused", dept_id=1))
    db.add(UserRolesModel(user_id=4, role_id=5))
    await db.flush()
    candidate = await PendingIndexService(auth, db).create(_candidate(index_name="协同发起收录"))
    with pytest.raises(CustomException) as exc:
        await PendingIndexService(business_auth(4, "指标协同人员", "index_collab"), db).submit(
            PendingIndexSubmitSchema(id=int(candidate.id), definition="收录定义", source_dept_id=3)
        )
    assert exc.value.code == RET.FORBIDDEN.code


async def test_pending_candidate_keeps_provenance_and_full_history(db, auth, ops_auth) -> None:
    await _seed(db)
    pending = PendingIndexService(auth, db)
    changes = IndexChangeService(auth, db)

    candidate = await pending.create(_candidate())
    assert candidate.change_no == "IC000001"
    assert candidate.source_type == "contract"
    assert (candidate.source_contract_id, candidate.source_contract_uuid) == (88, "contract-uuid-88")
    assert candidate.owner_dept_name == "一级部门"
    assert candidate.uuid is not None

    first_submit = await pending.submit(
        PendingIndexSubmitSchema(id=int(candidate.id), definition="第一次定义", source_dept_id=3)
    )
    code = first_submit.code
    assert code and code.startswith("B")
    await changes.reject(int(candidate.id), None, "补充来源说明")

    await PendingIndexService(ops_auth, db).update(
        int(candidate.id), PendingIndexUpdateSchema(change_reason="测试变更原因", owner_dept_name="一级部门", weight="15")
    )
    second_submit = await PendingIndexService(ops_auth, db).submit(
        PendingIndexSubmitSchema(id=int(candidate.id), definition="第二次定义", source_dept_id=3)
    )
    assert second_submit.code == code  # 同一候选重复提交复用预留编号
    assert second_submit.submit_count == 2

    await changes.approve(int(candidate.id), None)
    row = await db.scalar(select(IndexChangeModel).where(IndexChangeModel.id == candidate.id))
    assert row is not None and row.status == "approved" and row.index_id is not None
    assert row.uuid == candidate.uuid
    assert row.after_data["sourceType"] == "contract"
    assert row.after_data["sourceContractUuid"] == "contract-uuid-88"
    assert row.after_data["ownerDeptName"] == "一级部门"
    assert row.after_data["indexUuid"]
    actions = [entry["action"] for entry in row.approval_history or []]
    assert actions == ["create", "submit", "reject", "edit", "submit", "approve"]
    assert [entry["reason"] for entry in row.approval_history if entry["action"] == "reject"] == ["补充来源说明"]

    index = await db.scalar(select(IndexLibraryModel).where(IndexLibraryModel.id == row.index_id))
    assert index is not None
    assert index.source_change_id == candidate.id
    assert str(index.uuid) == row.after_data["indexUuid"]
    assert index.creator_id == 1 and index.creator_name == "指标管理员"

    version = await db.scalar(select(IndexLibraryVersionModel).where(IndexLibraryVersionModel.change_id == candidate.id))
    assert version is not None
    assert version.snapshot["code"] == code
    assert version.snapshot["definition"] == "第二次定义"
    assert version.change_reason == "待确认指标收录"

    for call in (
        lambda: pending.update(int(candidate.id), PendingIndexUpdateSchema(change_reason="测试变更原因", weight="20")),
        lambda: pending.delete([int(candidate.id)]),
        lambda: pending.submit(PendingIndexSubmitSchema(id=int(candidate.id), definition="再次收录", source_dept_id=3)),
    ):
        with pytest.raises(CustomException):
            await call()


async def test_pending_submission_reuses_validation_dedup_and_in_flight_guard(db, auth) -> None:
    await _seed(db)
    pending = PendingIndexService(auth, db)
    await _create_index(db, auth, name="重复候选指标")

    candidate = await pending.create(_candidate(index_name="重复候选指标"))
    with pytest.raises(CustomException) as exc:
        await pending.submit(PendingIndexSubmitSchema(id=int(candidate.id), definition="定义", source_dept_id=3))
    assert exc.value.code == RET.CONFLICT.code
    assert exc.value.data and exc.value.data["matches"]

    # 名称归一后相同，同样视为同名并拒绝
    another = await pending.create(_candidate(index_name="重复 候选指标"))
    with pytest.raises(CustomException) as exc:
        await pending.submit(PendingIndexSubmitSchema(id=int(another.id), definition="定义", source_dept_id=3))
    assert exc.value.code == RET.CONFLICT.code
    assert exc.value.data and exc.value.data["matches"]

    # 改成一个没被占用的名称才能发起收录
    renamed = await pending.create(_candidate(index_name="全新候选指标"))
    submitted = await pending.submit(
        PendingIndexSubmitSchema(id=int(renamed.id), definition="定义", source_dept_id=3)
    )
    assert submitted.status == "in_approval"
    # 同名收录已在途：同名新候选被在途守卫拦截
    in_flight = await pending.create(_candidate(index_name="全新候选指标"))
    with pytest.raises(CustomException) as exc:
        await pending.submit(PendingIndexSubmitSchema(id=int(in_flight.id), definition="定义", source_dept_id=3))
    assert exc.value.code == RET.CONFLICT.code
    assert exc.value.data and exc.value.data["applications"]

    nested = await pending.create(_candidate(index_name="二级取数源候选"))
    with pytest.raises(CustomException, match="一级部门"):
        await pending.submit(PendingIndexSubmitSchema(id=int(nested.id), definition="定义", source_dept_id=2))


async def test_duplicate_check_skips_deprecated_indexes(db, auth) -> None:
    await _seed(db)
    library = IndexLibraryService(auth, db)
    index = await _create_index(db, auth, name="停用查重指标")
    index.status = 1
    await db.flush()

    assert (await library.check_duplicate("停用查重指标")).matches == []
    created = await library.create_application(_create_payload(name="停用查重指标"))
    assert created.status == "pending_workflow"


async def _install_cc_tail(db, *, cc_user_id: int = 2) -> None:
    """在新增/变更流程末尾追加抄送节点，用于验证抄送轨迹（不影响其它用例）。"""
    from app.modules.perf.approval.model import WorkflowDefinitionModel, WorkflowVersionModel
    from app.modules.perf.approval.workflow_schema import WorkflowDefinitionDocument
    from app.modules.perf.approval.workflow_service import WorkflowDefinitionService

    for code in ("index_create", "index_update"):
        definition = await db.scalar(select(WorkflowDefinitionModel).where(WorkflowDefinitionModel.code == code))
        version = await db.scalar(
            select(WorkflowVersionModel).where(
                WorkflowVersionModel.definition_id == definition.id,
                WorkflowVersionModel.status == "published",
            )
        )
        document = approval_document(3)
        document["nodes"].insert(
            len(document["nodes"]) - 1,
            {
                "key": "cc_creator_test",
                "type": "CC",
                "name": "抄送指标创建人",
                "handler": {"mode": "USER", "user_ids": [cc_user_id]},
                "operations": ["cc"],
            },
        )
        document["edges"] = [edge for edge in document["edges"] if edge["key"] != "e_approve_3_end"]
        document["edges"].append({"key": "e_approve_3_cc", "source": "approve_3", "target": "cc_creator_test"})
        document["edges"].append({"key": "e_cc_end", "source": "cc_creator_test", "target": "end"})
        validated = WorkflowDefinitionDocument.model_validate(document).model_dump(mode="json")
        version.definition_json = validated
        version.checksum = WorkflowDefinitionService._checksum(validated)
    await db.flush()


async def test_change_detail_records_approve_comment_and_cc_trail(db, auth) -> None:
    await _seed(db)
    await _install_cc_tail(db)
    created = await IndexLibraryService(auth, db).create_application(_create_payload(name="抄送与意见指标"))

    changes = IndexChangeService(auth, db)
    first = await changes.approve(int(created.id), None, comment="口径清晰，同意")
    assert first.workflow_nodes[0].comment == "口径清晰，同意"
    await changes.approve(int(created.id), None)
    await changes.approve(int(created.id), None)

    detail = await changes.detail(int(created.id))
    assert [(record.node_name, record.recipient_name) for record in detail.cc_records] == [
        ("抄送指标创建人", "编制人")
    ]


async def test_change_list_shows_current_node_and_duplicate_count(db, auth) -> None:
    await _seed(db)
    library = IndexLibraryService(auth, db)
    duplicate = await library.create_application(_create_payload(name="同名清单指标"))
    plain = await library.create_application(_create_payload(name="普通清单指标"))
    # 提交后生效库出现同名指标（模拟并发占位）：列表应提示重名
    db.add(
        IndexLibraryModel(
            name="同名清单指标",
            name_norm=normalize_index_name("同名清单指标"),
            code="B998",
            index_type="业务指标",
            category="通用业务",
            definition="并发占位",
            source_dept_id=3,
            status=0,
        )
    )
    await db.flush()

    # 变更单的重名数排除指标自身
    index = await _create_index(db, auth, name="自身指标")
    own = await library.update_application(int(index.id), IndexUpdateSchema(definition="改定义", change_reason="口径补充"))

    service = IndexChangeService(auth, db)
    page = await service.page(search=IndexChangeQueryParam(keyword="清单指标"))
    items = {item.change_no: item for item in page.items}
    assert items[duplicate.change_no].duplicate_count == 1
    assert items[plain.change_no].duplicate_count == 0
    assert items[duplicate.change_no].current_node_name == "审批节点1"
    assert items[plain.change_no].current_node_name == "审批节点1"

    page = await service.page(search=IndexChangeQueryParam(keyword="自身指标"))
    own_item = next(item for item in page.items if item.change_no == own.change_no)
    assert own_item.duplicate_count == 0


async def test_pending_edit_persists_standard_fields(db, auth, ops_auth) -> None:
    await _seed(db)
    pending = PendingIndexService(ops_auth, db)
    candidate = await pending.create(_candidate(index_name="标准字段候选"))

    updated = await pending.update(
        int(candidate.id),
        PendingIndexUpdateSchema(change_reason="测试变更原因",
            definition="按合同交期准时到货订单数 ÷ 总订单数 × 100%",
            attribute="权重指标",
            owner_dept_id=3,
            source_dept_id=3,
        ),
    )
    assert updated.definition == "按合同交期准时到货订单数 ÷ 总订单数 × 100%"
    assert updated.attribute == "权重指标"
    assert (updated.owner_dept_id, updated.owner_dept_name) == (3, "取数源部门")
    assert (updated.data_source_id, updated.data_source_name) == (3, "取数源部门")

    # 二级部门不能作为推荐应用组织或取数源
    with pytest.raises(CustomException, match="一级部门"):
        await pending.update(int(candidate.id), PendingIndexUpdateSchema(change_reason="测试变更原因", source_dept_id=2))


async def test_pending_page_filters_hints_and_statistics(db, auth, ops_auth) -> None:
    await _seed(db)
    current = PeriodModel(period_code="26H2", name="2026年下半年", is_current=True, status=0)
    previous = PeriodModel(period_code="26H1", name="2026年上半年", status=0)
    db.add_all([current, previous])
    await db.flush()

    pending = PendingIndexService(ops_auth, db)
    duplicate_index = await _create_index(db, auth, name="交付一次验收通过率")
    duplicate = await pending.create(_candidate(index_name="交付一次验收通过率"))
    other = await pending.create(_candidate(index_name="研发布局指标", owner_dept_name="取数源部门"))
    row = await db.get(IndexChangeModel, other.id)
    assert row is not None and row.period_id == current.id
    row.period_id = previous.id
    await db.flush()

    page = await pending.page(search=PendingIndexQueryParam(keyword="验收"))
    assert page.total == 1
    item = page.items[0]
    assert item.id == duplicate.id
    assert item.source_period_code == "26H2"
    assert (item.duplicate_status, item.duplicate_code) == ("duplicate", duplicate_index.code)

    page = await pending.page(search=PendingIndexQueryParam(period_code="26H1"))
    assert [entry.id for entry in page.items] == [other.id]

    page = await pending.page(search=PendingIndexQueryParam(source_dept_id=3))
    assert [entry.id for entry in page.items] == [other.id]

    stats = await pending.statistics()
    assert (stats.pending, stats.in_approval, stats.approved, stats.ai_flagged) == (2, 0, 0, 1)

    submitted = await pending.submit(
        PendingIndexSubmitSchema(id=int(other.id), definition="研发定义", source_dept_id=3)
    )
    assert submitted.status == "in_approval"
    stats = await pending.statistics()
    assert (stats.pending, stats.in_approval) == (1, 1)


async def test_ops_initiator_with_aggregated_session_uses_inclusion_approver(db) -> None:
    """未显式切换身份（浏览器默认聚合会话）时，运营发起的收录进入高莉雯/孔令琨或签节点。"""
    from app.core.base_schema import CoreUserSchema
    from app.modules.perf.approval.model import (
        ApprovalInstanceModel,
        ApprovalNodeModel,
        WorkflowDefinitionModel,
        WorkflowTaskModel,
        WorkflowVersionModel,
    )
    from app.modules.perf.approval.workflow_service import WorkflowDefinitionService
    from app.modules.perf.index.constants import WORKFLOW_SCENE_INCLUSION
    from scripts.workflow_templates import build_index_documents

    await _seed(db)
    definition = await db.scalar(
        select(WorkflowDefinitionModel).where(WorkflowDefinitionModel.code == "index_inclusion")
    )
    version = await db.scalar(
        select(WorkflowVersionModel).where(
            WorkflowVersionModel.definition_id == definition.id,
            WorkflowVersionModel.status == "published",
        )
    )
    document = build_index_documents(approver_id=2, cc_id=3)[WORKFLOW_SCENE_INCLUSION]
    version.definition_json = document.model_dump(mode="json")
    version.checksum = WorkflowDefinitionService._checksum(version.definition_json)
    await db.flush()

    # 聚合会话：没有显式生效身份（依赖层只填聚合角色权限），角色快照只有总裁办运营
    aggregated_auth = AuthSchema(
        user=CoreUserSchema(id=3, name="总裁办运营", dept_id=3),
        role_permissions={"president_office_ops": frozenset({"module_perf:index:submit"})},
    )
    pending = PendingIndexService(aggregated_auth, db)
    candidate = await pending.create(_candidate(index_name="运营发起收录"))
    await pending.submit(
        PendingIndexSubmitSchema(id=int(candidate.id), definition="收录定义", source_dept_id=3)
    )

    row = await db.get(IndexChangeModel, candidate.id)
    assert row is not None and row.applicant_identity["roleCode"] is None
    instance = await db.scalar(
        select(ApprovalInstanceModel).where(
            ApprovalInstanceModel.biz_type == "index_change",
            ApprovalInstanceModel.biz_id == candidate.id,
        )
    )
    nodes = (
        await db.execute(
            select(ApprovalNodeModel).where(
                ApprovalNodeModel.instance_id == instance.id,
                ApprovalNodeModel.node_type == "APPROVAL",
            )
        )
    ).scalars().all()
    assert [(node.node_key, node.node_name) for node in nodes] == [("inclusion_review", "指标收录审批")]
    tasks = (
        await db.execute(select(WorkflowTaskModel).where(WorkflowTaskModel.instance_id == instance.id))
    ).scalars().all()
    # 发起人本人会被跳过，由另一位或签审批人处理
    assert [(task.assignee_id, task.status) for task in tasks] == [(2, "pending")]

    # 同时持有协同与运营角色时仍按运营发起，进入同一或签节点
    db.add(RoleModel(id=5, name="指标协同管理人员", code="index_collab", duty_code="index_collab"))
    db.add(UserRolesModel(user_id=3, role_id=5))
    await db.flush()
    another = await pending.create(_candidate(index_name="运营兼协同发起收录"))
    await pending.submit(
        PendingIndexSubmitSchema(id=int(another.id), definition="收录定义", source_dept_id=3)
    )
    another_instance = await db.scalar(
        select(ApprovalInstanceModel).where(
            ApprovalInstanceModel.biz_type == "index_change",
            ApprovalInstanceModel.biz_id == another.id,
        )
    )
    another_nodes = (
        await db.execute(
            select(ApprovalNodeModel).where(
                ApprovalNodeModel.instance_id == another_instance.id,
                ApprovalNodeModel.node_type == "APPROVAL",
            )
        )
    ).scalars().all()
    assert [node.node_key for node in another_nodes] == ["inclusion_review"]
