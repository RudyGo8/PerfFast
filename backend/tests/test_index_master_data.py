"""P3.1 指标主数据治理：字段校验、编号并发、查询口径与历史兼容。

覆盖：
- 名称/定义/类型/取数源提交必填，分类与属性选填；
- 指标类型入库后锁定，旧类型名称读取归一、写入拒绝；
- 推荐应用组织只允许一级部门，空值=通用；
- 编号在提交时分配、审批复用、废弃不复用、并发不重复；
- 停用/失效指标不进入新的指标选用列表，历史引用不受影响。
"""

from __future__ import annotations

import asyncio
from datetime import UTC, date, datetime, timedelta
from importlib import import_module
from pathlib import Path

import pytest
from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext
from pydantic import ValidationError
from sqlalchemy import create_engine, select, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.api.v1.routers  # noqa: F401  SQLAlchemy relationship registration
from app.core.base_model import MappedBase
from app.core.base_schema import AuthSchema, CoreUserSchema
from app.core.dependencies import AuthPermission
from app.core.exceptions import CustomException
from app.modules.perf.audit.model import AuditLogModel
from app.modules.perf.constants import AUDIT_MODULE_INDEX, AUDIT_TYPE_EXPORT
from app.modules.perf.contract.contract_service import ContractService
from app.modules.perf.contract.model import ContractModel, ContractTargetModel
from app.modules.perf.index.change_service import IndexChangeService, allocate_index_code
from app.modules.perf.index.constants import INDEX_TYPES
from app.modules.perf.index.controller import PerfIndexRouter
from app.modules.perf.index.library_service import IndexLibraryService
from app.modules.perf.index.model import IndexLibraryDeptModel, IndexLibraryModel
from app.modules.perf.index.pending_service import PendingIndexService
from app.modules.perf.index.schema import (
    IndexCreateSchema,
    IndexDeleteSchema,
    IndexQueryParam,
    IndexUpdateSchema,
    PendingIndexCreateSchema,
    PendingIndexSubmitSchema,
    PendingIndexUpdateSchema,
)
from app.modules.perf.org.model import DeptProfileModel
from app.modules.perf.period.model import PeriodModel
from app.modules.system.dept.model import DeptModel
from app.modules.system.role.model import RoleModel
from app.modules.system.user.model import UserModel, UserRolesModel
from app.utils.excel_util import ExcelUtil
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
        "name": "新增指标",
        "index_type": "业务指标",
        "definition": "定义与计算公式",
        "source_dept_id": 3,
    }
    payload.update(overrides)
    return IndexCreateSchema(**payload)


async def _approve_all(service: IndexChangeService, change_id: int, rounds: int = 3) -> None:
    for _ in range(rounds):
        await service.approve(change_id, None)


# --------------------------------------------------------------------------- #
# 字段校验
# --------------------------------------------------------------------------- #
def test_submission_requires_name_definition_type_and_source() -> None:
    assert _create_payload().definition == "定义与计算公式"

    for field, value in (("definition", None), ("definition", "   "), ("source_dept_id", None), ("name", None), ("index_type", None)):
        with pytest.raises(ValidationError):
            _create_payload(**{field: value})

    # 分类与属性选填
    schema = _create_payload(category=None, attribute=None)
    assert schema.category is None and schema.attribute is None

    with pytest.raises(ValidationError):
        _create_payload(index_type="流程指标")


def test_change_and_deprecation_require_reason() -> None:
    """1207 评审：变更与废弃都必须说明原因，缺失或空白直接拒绝。"""
    for reason in (None, "", "   "):
        with pytest.raises(ValidationError):
            IndexUpdateSchema(definition="新定义", change_reason=reason)
        with pytest.raises(ValidationError):
            IndexDeleteSchema(ids=[1], reason=reason)

    assert IndexUpdateSchema(definition="新定义", change_reason="口径调整").change_reason == "口径调整"
    assert IndexDeleteSchema(ids=[1], reason="不再适用").reason == "不再适用"


def test_legacy_type_name_is_normalized_and_unknown_type_rejected() -> None:
    schema = _create_payload(index_type="团队管理与个人成长指标")
    assert schema.index_type == "团队管理指标"

    pending = PendingIndexCreateSchema(index_name="候选", index_type="团队管理与个人成长指标")
    assert pending.index_type == "团队管理指标"
    assert PendingIndexUpdateSchema(change_reason="测试变更原因", index_type="团队管理与个人成长指标").index_type == "团队管理指标"

    with pytest.raises(ValidationError):
        PendingIndexCreateSchema(index_name="候选", index_type="历史自定义类型")


# --------------------------------------------------------------------------- #
# 编号
# --------------------------------------------------------------------------- #
async def test_code_is_allocated_on_submission_and_reused_on_approval(db, auth) -> None:
    await _seed(db)
    library = IndexLibraryService(auth, db)
    changes = IndexChangeService(auth, db)

    first = await library.create_application(_create_payload(name="指标甲"))
    reserved = str(first.after_data["code"])
    assert reserved.startswith("B") and reserved[1:].isdigit()

    # 同名指标在途时不允许再次提交，避免重复分配编号
    with pytest.raises(CustomException, match="待审批的新增申请"):
        await library.create_application(_create_payload(name="指标甲"))

    # 审批前已分配编号，审批落地沿用同一个编号
    await _approve_all(changes, int(first.id))
    index = await db.scalar(select(IndexLibraryModel).where(IndexLibraryModel.name == "指标甲"))
    assert index is not None and index.code == reserved

    second = await library.create_application(_create_payload(name="指标乙"))
    assert second.after_data["code"] != reserved


async def test_rejected_application_code_is_not_reused(db, auth) -> None:
    await _seed(db)
    library = IndexLibraryService(auth, db)
    changes = IndexChangeService(auth, db)

    rejected = await library.create_application(_create_payload(name="被驳回指标"))
    rejected_code = str(rejected.after_data["code"])
    await changes.reject(int(rejected.id), None, "不符合要求")

    nxt = await library.create_application(_create_payload(name="重新提交指标"))
    assert nxt.after_data["code"] != rejected_code
    assert int(str(nxt.after_data["code"])[1:]) > int(rejected_code[1:])


async def test_pending_candidate_reuses_reserved_code_until_type_changes(db, auth) -> None:
    await _seed(db)
    pending = PendingIndexService(auth, db)
    changes = IndexChangeService(auth, db)

    candidate = await pending.create(PendingIndexCreateSchema(index_name="候选指标", index_type="财务指标"))
    submitted = await pending.submit(PendingIndexSubmitSchema(id=int(candidate.id), definition="定义", source_dept_id=3))
    code = str(submitted.code)
    assert code.startswith("F")

    await changes.reject(int(candidate.id), None, "补充定义")
    await pending.update(int(candidate.id), PendingIndexUpdateSchema(change_reason="测试变更原因", measurement_dimension="维度"))
    resubmitted = await pending.submit(PendingIndexSubmitSchema(id=int(candidate.id), definition="补充后的定义", source_dept_id=3))
    assert resubmitted.code == code

    # 类型在入库前仍可调整：重新提交换前缀，旧编号作废不复用
    await changes.reject(int(candidate.id), None, "换个类型")
    await pending.update(int(candidate.id), PendingIndexUpdateSchema(change_reason="测试变更原因", index_type="业务指标"))
    changed = await pending.submit(PendingIndexSubmitSchema(id=int(candidate.id), definition="补充后的定义", source_dept_id=3))
    assert str(changed.code).startswith("B")
    assert changed.code != code


async def test_code_allocation_is_atomic_under_concurrency(tmp_path: Path) -> None:
    path = tmp_path / "index_code.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{path}", connect_args={"timeout": 30})
    try:
        async with engine.begin() as conn:
            await conn.run_sync(MappedBase.metadata.create_all)

        async def worker() -> list[str]:
            async with async_sessionmaker(engine, expire_on_commit=False)() as session, session.begin():
                return [await allocate_index_code(session, "业务指标") for _ in range(5)]

        batches = await asyncio.gather(*(worker() for _ in range(4)))
        codes = sorted(code for batch in batches for code in batch)
        assert codes == [f"B{seq:03d}" for seq in range(1, 21)]
    finally:
        await engine.dispose()


# --------------------------------------------------------------------------- #
# 类型锁定 / 后端控制字段
# --------------------------------------------------------------------------- #
async def test_index_type_is_locked_after_entering_library(db, auth) -> None:
    await _seed(db)
    library = IndexLibraryService(auth, db)
    changes = IndexChangeService(auth, db)

    change = await library.create_application(_create_payload(name="类型锁定指标", index_type="业务指标"))
    await _approve_all(changes, int(change.id))
    index = await db.scalar(select(IndexLibraryModel).where(IndexLibraryModel.name == "类型锁定指标"))
    assert index is not None
    stable_uuid = index.uuid

    with pytest.raises(CustomException, match="指标类型入库后不可修改"):
        await library.update_application(int(index.id), IndexUpdateSchema(change_reason="测试变更原因", index_type="财务指标"))

    update = await library.update_application(int(index.id), IndexUpdateSchema(change_reason="测试变更原因", name="类型锁定指标-改名"))
    await _approve_all(changes, int(update.id))
    await db.refresh(index)
    assert index.name == "类型锁定指标-改名"
    assert index.index_type == "业务指标"
    assert index.status == 0
    assert index.version == 2
    assert index.uuid == stable_uuid  # 稳定指标 ID 不随版本变化


async def test_update_cannot_clear_required_fields(db, auth) -> None:
    await _seed(db)
    library = IndexLibraryService(auth, db)
    changes = IndexChangeService(auth, db)

    change = await library.create_application(_create_payload(name="必填校验指标"))
    await _approve_all(changes, int(change.id))
    index = await db.scalar(select(IndexLibraryModel).where(IndexLibraryModel.name == "必填校验指标"))
    assert index is not None

    with pytest.raises(CustomException, match="指标定义&计算公式"):
        await library.update_application(int(index.id), IndexUpdateSchema(change_reason="测试变更原因", definition="  "))
    with pytest.raises(CustomException, match="取数源"):
        await library.update_application(int(index.id), IndexUpdateSchema(change_reason="测试变更原因", source_dept_id=None))


# --------------------------------------------------------------------------- #
# 推荐应用组织 / 查询
# --------------------------------------------------------------------------- #
async def test_recommended_depts_are_top_level_and_empty_means_general(db, auth) -> None:
    await _seed(db)
    library = IndexLibraryService(auth, db)
    changes = IndexChangeService(auth, db)

    with pytest.raises(CustomException, match="一级部门"):
        await library.create_application(_create_payload(name="二级部门指标", dept_ids=[2]))

    general = await library.create_application(_create_payload(name="通用指标", dept_ids=[]))
    assert general.after_data["depts"] is None
    await _approve_all(changes, int(general.id))

    scoped = await library.create_application(_create_payload(name="一级部门指标", dept_ids=[1]))
    await _approve_all(changes, int(scoped.id))

    page = await library.page(search=IndexQueryParam(dept_id=1, usable=True))
    assert {item.name for item in page.items} >= {"通用指标", "一级部门指标"}
    only_dept_1 = await library.page(search=IndexQueryParam(dept_id=1))
    assert {item.name for item in only_dept_1.items} >= {"通用指标", "一级部门指标"}

    meta = await library.meta()
    assert {option.value for option in meta.depts} == {1, 3}


def test_contract_rejects_disabled_or_expired_library_reference(db, auth) -> None:
    now = datetime.now(UTC)
    service = ContractService(auth, db)
    for library in (
        IndexLibraryModel(id=1, name="停用", code="B901", index_type="业务指标", category="通用业务", status=1),
        IndexLibraryModel(
            id=2,
            name="失效",
            code="B902",
            index_type="业务指标",
            category="通用业务",
            status=0,
            effective_at=now - timedelta(days=10),
            expired_at=now - timedelta(days=1),
        ),
    ):
        with pytest.raises(CustomException, match="已失效"):
            service._load_library_source(libraries={int(library.id): library}, raw_id=str(library.id))


async def test_keyword_usable_and_legacy_type_query(db, auth) -> None:
    await _seed(db)
    now = datetime.now(UTC)
    rows = [
        IndexLibraryModel(
            name="营收增长率",
            code="B001",
            index_type="业务指标",
            category="通用业务",
            definition="营业收入同比增长率",
            source_dept_id=3,
            status=0,
            effective_at=now - timedelta(days=1),
        ),
        IndexLibraryModel(
            name="团队成长",
            code="T001",
            index_type="团队管理与个人成长指标",
            category="团队建设",
            definition="团队能力提升",
            source_dept_id=3,
            status=0,
            effective_at=now - timedelta(days=1),
        ),
        IndexLibraryModel(
            name="已失效指标",
            code="B002",
            index_type="业务指标",
            category="通用业务",
            definition="营收历史指标",
            source_dept_id=3,
            status=1,
            effective_at=now - timedelta(days=10),
            expired_at=now - timedelta(days=1),
        ),
    ]
    db.add_all(rows)
    await db.flush()
    db.add(IndexLibraryDeptModel(index_id=rows[0].id, dept_id=1))
    await db.flush()

    library = IndexLibraryService(auth, db)
    by_code = await library.page(search=IndexQueryParam(keyword="B001"))
    assert [item.name for item in by_code.items] == ["营收增长率"]
    by_definition = await library.page(search=IndexQueryParam(keyword="营业收入"))
    assert [item.name for item in by_definition.items] == ["营收增长率"]

    usable = await library.page(search=IndexQueryParam(usable=True))
    assert {item.name for item in usable.items} == {"营收增长率", "团队成长"}
    legacy = await db.scalar(select(IndexLibraryModel).where(IndexLibraryModel.code == "T001"))
    detail = await library.detail(int(legacy.id))
    assert detail.index_type == "团队管理指标"
    assert set(INDEX_TYPES) >= {detail.index_type}


async def test_attribute_unset_filter_hits_null_and_empty(db, auth) -> None:
    """「未设默认」筛选命中属性为空（NULL 或空串）的指标，设置过属性的不返回。"""
    db.add_all(
        [
            IndexLibraryModel(name="无属性指标", code="B201", index_type="业务指标", category="通用业务", status=0),
            IndexLibraryModel(name="空属性指标", code="B202", index_type="业务指标", category="通用业务", attribute="", status=0),
            IndexLibraryModel(name="权重指标", code="B203", index_type="业务指标", category="通用业务", attribute="权重指标", status=0),
        ]
    )
    await db.flush()

    page = await IndexLibraryService(auth, db).page(search=IndexQueryParam(attribute_unset=True))
    assert {item.code for item in page.items} == {"B201", "B202"}

    filtered = await IndexLibraryService(auth, db).page(search=IndexQueryParam(attribute="权重指标"))
    assert {item.code for item in filtered.items} == {"B203"}


async def test_usage_count_dedupes_finalized_contracts_by_reference_and_sign(db, auth) -> None:
    """历史使用频次：同一合约用 ID/UUID 各引一次只算一次，未签约合约不计。"""
    await _seed(db)
    db.add(PeriodModel(id=1, period_code="P-TEST", name="测试周期", is_current=True))
    db.add_all(
        [
            ContractModel(id=1, period_id=1, dept_id=1, dept_name="一级部门", sign_status="both_signed"),
            ContractModel(id=2, period_id=1, dept_id=2, dept_name="二级部门", sign_status="both_signed"),
            ContractModel(id=3, period_id=1, dept_id=3, dept_name="取数源部门", sign_status="unsigned"),
            IndexLibraryModel(
                name="使用频次指标",
                code="B100",
                index_type="业务指标",
                category="通用业务",
                definition="定义",
                source_dept_id=3,
                status=0,
            ),
        ]
    )
    await db.flush()
    index = await db.scalar(select(IndexLibraryModel).where(IndexLibraryModel.code == "B100"))
    assert index is not None
    db.add_all(
        [
            ContractTargetModel(contract_id=1, seq=1, index_library_id=str(index.id)),
            ContractTargetModel(contract_id=1, seq=2, index_library_id=index.uuid),
            ContractTargetModel(contract_id=2, seq=1, index_library_id=str(index.id)),
            ContractTargetModel(contract_id=3, seq=1, index_library_id=str(index.id)),
        ]
    )
    await db.flush()

    page = await IndexLibraryService(auth, db).page(search=IndexQueryParam(keyword="B100"))
    assert page.items[0].usage_count == 2


async def test_contract_refs_returns_only_recent_two_periods(db, auth) -> None:
    """近两期合约引用：只回最近两个周期的合约，ID/UUID 两种引用写法都计入。"""
    await _seed(db)
    db.add_all(
        [
            PeriodModel(id=1, period_code="25H2", name="2025年下半年", start_date=date(2025, 7, 1)),
            PeriodModel(id=2, period_code="26H1", name="2026年上半年", start_date=date(2026, 1, 1)),
            PeriodModel(id=3, period_code="26H2", name="2026年下半年", start_date=date(2026, 7, 1)),
            ContractModel(id=1, period_id=1, dept_id=1, dept_name="一级部门"),
            ContractModel(id=2, period_id=2, dept_id=1, dept_name="一级部门"),
            ContractModel(id=3, period_id=3, dept_id=1, dept_name="一级部门"),
            ContractModel(id=4, period_id=3, dept_id=2, dept_name="二级部门"),
            IndexLibraryModel(
                name="合约引用指标",
                code="B300",
                index_type="业务指标",
                category="通用业务",
                definition="定义",
                source_dept_id=3,
                status=0,
            ),
        ]
    )
    await db.flush()
    index = await db.scalar(select(IndexLibraryModel).where(IndexLibraryModel.code == "B300"))
    assert index is not None
    db.add_all(
        [
            ContractTargetModel(contract_id=1, seq=1, index_library_id=str(index.id)),
            ContractTargetModel(contract_id=2, seq=1, index_library_id=index.uuid),
            ContractTargetModel(contract_id=3, seq=1, index_library_id=str(index.id)),
            ContractTargetModel(contract_id=4, seq=1, index_library_id=str(index.id)),
        ]
    )
    await db.flush()

    refs = await IndexLibraryService(auth, db).contract_refs(int(index.id))
    assert {ref.period_code for ref in refs} == {"26H1", "26H2"}
    assert {ref.contract_id for ref in refs} == {2, 3, 4}

    # 未被任何合约引用的指标返回空列表，不报错
    db.add(
        IndexLibraryModel(
            name="无引用指标",
            code="B301",
            index_type="业务指标",
            category="通用业务",
            definition="定义",
            source_dept_id=3,
            status=0,
        )
    )
    await db.flush()
    idle = await db.scalar(select(IndexLibraryModel).where(IndexLibraryModel.code == "B301"))
    assert idle is not None
    assert await IndexLibraryService(auth, db).contract_refs(int(idle.id)) == []


async def test_export_follows_list_filters_and_lists_ledger_columns(db, auth) -> None:
    """导出台账与列表同一筛选口径：命中项按页面字段输出，无命中不产出空文件。"""
    await _seed(db)
    db.add_all(
        [
            IndexLibraryModel(
                name="营收增长率",
                code="B001",
                index_type="业务指标",
                category="通用业务",
                definition="营业收入同比增长率",
                source_dept_id=3,
                status=0,
            ),
            IndexLibraryModel(
                name="已停用指标",
                code="B002",
                index_type="业务指标",
                category="通用业务",
                definition="营收历史指标",
                source_dept_id=3,
                status=1,
            ),
        ]
    )
    await db.flush()

    library = IndexLibraryService(auth, db)
    rows = ExcelUtil.read_excel_to_dicts(await library.export_list(IndexQueryParam(keyword="B001")))
    assert [row["指标编号"] for row in rows] == ["B001"]
    assert rows[0]["指标名称"] == "营收增长率"
    assert rows[0]["取数源"] == "取数源部门"
    assert rows[0]["状态"] == "启用"
    assert rows[0]["版本"] == "v1"

    rows = ExcelUtil.read_excel_to_dicts(await library.export_list())
    assert {row["指标编号"]: row["状态"] for row in rows} == {"B001": "启用", "B002": "停用"}

    rows = ExcelUtil.read_excel_to_dicts(await library.export_list(IndexQueryParam(source_dept_id=3)))
    assert {row["指标编号"] for row in rows} == {"B001", "B002"}

    for search in (IndexQueryParam(keyword="不存在的指标"), IndexQueryParam(source_dept_id=1)):
        with pytest.raises(CustomException, match="没有可导出的指标"):
            await library.export_list(search)

    # 每次成功导出都留一条审计（无命中的失败导出不写）
    audit_rows = (
        await db.execute(
            select(AuditLogModel).where(AuditLogModel.operation_type == AUDIT_TYPE_EXPORT)
        )
    ).scalars().all()
    assert len(audit_rows) == 3
    assert {row.operation_module for row in audit_rows} == {AUDIT_MODULE_INDEX}


def test_index_routes_declare_expected_permissions() -> None:
    """路由声明的权限与权限矩阵一致：查询不放开任何写操作，导出只认独立权限。"""
    required: dict[str, set[str]] = {}
    for route in PerfIndexRouter.routes:
        for dependency in route.dependant.dependencies:
            if isinstance(dependency.call, AuthPermission):
                required[f"{next(iter(route.methods))} {route.path}"] = set(dependency.call.permissions)

    assert required["GET /index/list"] == {"module_perf:index:query"}
    assert required["GET /index/detail/{id}"] == {"module_perf:index:query"}
    assert required["GET /index/versions/{id}"] == {"module_perf:index:query"}
    assert required["POST /index/export"] == {"module_perf:index:export"}
    assert required["POST /index/create"] == {"module_perf:index:add"}
    assert required["PUT /index/update/{id}"] == {"module_perf:index:edit"}
    assert required["DELETE /index/delete"] == {"module_perf:index:delete"}


async def test_export_permission_only_passes_for_admin_identity() -> None:
    """导出只对管理员身份放行；管理员切到业务身份后按该身份收敛，直接调接口同样被拒。"""
    checker = AuthPermission(["module_perf:index:export"])
    admin = AuthSchema(
        user=CoreUserSchema(id=1, is_superuser=True),
        is_admin=True,
        identity={"kind": "admin", "role_code": "SUPER_ADMIN", "dept_id": None},
    )
    assert await checker(admin) is admin

    switched = AuthSchema(
        user=CoreUserSchema(id=1, is_superuser=True),
        is_admin=True,
        identity={"kind": "role", "role_code": "president_office_ops", "dept_id": None},
        permissions=["module_perf:index:add", "module_perf:index:query"],
    )
    with pytest.raises(CustomException):
        await checker(switched)

    # 权限是普通 RBAC 项：被显式授予的业务身份同样放行
    granted = AuthSchema(user=CoreUserSchema(id=2), permissions=["module_perf:index:export"])
    assert await checker(granted) is granted


# --------------------------------------------------------------------------- #
# 迁移回填
# --------------------------------------------------------------------------- #
def test_migration_seeds_sequences_from_existing_codes() -> None:
    engine = create_engine("sqlite://")
    try:
        with engine.begin() as connection:
            connection.execute(text("CREATE TABLE biz_index_library (id INTEGER PRIMARY KEY, code VARCHAR(50))"))
            connection.exec_driver_sql(
                "INSERT INTO biz_index_library (id, code) VALUES (1, 'B001'), (2, 'B021'), (3, 'T010'), (4, 'F003'), (5, NULL)"
            )
            migration = import_module("app.alembic.versions.2026_12_07_index_master_data")
            with Operations.context(MigrationContext.configure(connection)):
                migration.upgrade()
            rows = connection.execute(text("SELECT prefix, current_value FROM biz_index_code_seq ORDER BY prefix")).all()
            assert rows == [("B", 21), ("F", 3), ("S", 0), ("T", 10), ("X", 0)]
    finally:
        engine.dispose()
