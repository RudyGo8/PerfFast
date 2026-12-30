"""P7.2 合约自评：签约快照、实际完成值/附件、P6 证据、权限与结果契约。

覆盖：
- 自评只读 P5 签约版本快照（不读可变目标行），并保存指标库 UUID；
- 财务/人力BP 只能写本角色指标类型，辅助编辑者只能代填、不能提交；
- 自评页按 P6 `data-collection-evidence/v1` 附带证据；
- 初审/校准结果只读回显、驳回可重编、历史可追溯；
- `contract-evaluation/v1` 输出供 P8 汇总消费。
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
from app.modules.perf.contract.model import ContractModel, ContractVersionModel
from app.modules.perf.demand.model import DataDemandModel
from app.modules.perf.org.model import DeptProfileModel, EditorAuthModel, UserRoleDeptModel
from app.modules.perf.period.model import PeriodModel
from app.modules.perf.review.model import SelfEvalModel
from app.modules.perf.review.schema import (
    InitialReviewApproveSchema,
    InitialReviewRejectSchema,
    SelfEvalBatchSaveSchema,
    SelfEvalUploadSchema,
)
from app.modules.perf.review.service import ReviewService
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


def _auth(user_id: int, name: str, role_code: str, kind: str = "role", dept_id: int | None = None) -> AuthSchema:
    return AuthSchema(
        user=CoreUserSchema(id=user_id, name=name, dept_id=dept_id),
        identity={"kind": kind, "role_code": role_code, "dept_id": dept_id if kind == "dept" else None},
    )


@pytest.fixture
def auths() -> dict[str, AuthSchema]:
    return {
        "ops": _auth(1, "运营", "president_office_ops"),
        "head": _auth(2, "被考核人", "dept_head", kind="dept", dept_id=11),
        "finance": _auth(3, "财务", "finance"),
        "hrbp": _auth(4, "人力BP", "hrbp"),
        "editor": _auth(5, "编辑者", "editor", kind="dept", dept_id=11),
    }


async def _seed(db) -> dict[str, int]:
    db.add(PeriodModel(id=1, period_code="TEST-H2", name="2026年下半年", is_current=True))
    for user_id, username, name in (
        (1, "ops", "运营"),
        (2, "head", "被考核人"),
        (3, "finance", "财务"),
        (4, "hrbp", "人力BP"),
        (5, "editor", "编辑者"),
    ):
        db.add(UserModel(id=user_id, username=username, name=name, password="unused", status=0))
    roles = {
        "president_office_ops": RoleModel(id=1, name="总裁办运营", code="president_office_ops", duty_code="president_office_ops"),
        "dept_head": RoleModel(id=2, name="被考核人", code="dept_head", duty_code="dept_head"),
        "finance": RoleModel(id=3, name="财务角色", code="finance", duty_code="finance"),
        "hrbp": RoleModel(id=4, name="人力BP角色", code="hrbp", duty_code="hrbp"),
        "editor": RoleModel(id=5, name="辅助编辑者", code="editor", duty_code="editor"),
    }
    db.add_all(roles.values())
    for user_id, role_id in ((1, 1), (2, 2), (3, 3), (4, 4), (5, 5)):
        db.add(UserRolesModel(user_id=user_id, role_id=role_id))
    db.add(DeptModel(id=11, name="室内BU", code="D001", status=0))
    db.add(DeptProfileModel(dept_id=11, dept_type="经营体", head_id=2, head_name="被考核人"))
    # 人力BP 的部门作用域；辅助编辑者的自评代填授权（只能代填，不能提交）。
    db.add(UserRoleDeptModel(user_id=4, role_id=4, dept_id=11))
    db.add(EditorAuthModel(dept_id=11, user_id=5, module="self_evaluation", status=0))
    db.add(
        ContractModel(
            id=1,
            period_id=1,
            dept_id=11,
            dept_name="室内BU",
            dept_type="经营体",
            owner_name="被考核人",
            approval_status="ceo_approved",
            sign_status="both_signed",
            evaluation_launched_at=datetime.now(UTC),
            version_no=1,
            party_b_id=2,
            party_b_name="被考核人",
        )
    )
    # 只写签约版本快照、不写可变目标行：自评必须从快照读取指标/目标/权重/赋分上限。
    snapshot = {
        "targets": [
            {
                "id": 101, "uuid": "t-101", "seq": 1, "source": "manual",
                "index_name": "项目综合评价", "index_type": "业务指标", "annual_target": "完成 3 个项目",
                "weight": "40.00", "cap_score": "110.00", "index_library_uuid": "u-1",
            },
            {
                "id": 102, "uuid": "t-102", "seq": 2, "source": "library",
                "index_name": "团队建设", "index_type": "团队管理指标", "annual_target": "完成 2 次培训",
                "weight": "30.00", "cap_score": "100.00", "index_library_uuid": "u-2",
            },
            {
                "id": 103, "uuid": "t-103", "seq": 3, "source": "library",
                "index_name": "费用控制率", "index_type": "财务指标", "annual_target": "≤100%",
                "weight": "30.00", "cap_score": "120.00", "index_library_uuid": "u-3",
            },
        ]
    }
    db.add(
        ContractVersionModel(
            contract_id=1, version_no=1, version_type="signed", snapshot_origin="signing",
            operator_name="被考核人", snapshot=snapshot,
        )
    )
    db.add(
        DataDemandModel(
            period_id=1,
            demand_content="项目综合评价原始数据",
            provider_dept_id=11,
            provider_dept_name="室内BU",
            applied_depts=[{"dept_id": 11, "dept_name": "室内BU"}],
            supporting_indexes=[{"index_id": 1, "index_uuid": "u-1", "index_name": "项目综合评价"}],
            status="completed",
            attachments=[{"name": "项目数据.xlsx", "url": "/files/p71.xlsx", "size": 1024, "type": "xlsx"}],
            update_note="已按口径提供",
        )
    )
    await db.flush()
    await install_review_workflow(db)
    return {"dept_id": 11, "period_id": 1}


def _item(target_id: int, **overrides) -> dict:
    data = {"contract_target_id": target_id, "completion_description": "完成"}
    data.update(overrides)
    return data


async def test_self_eval_reads_signed_snapshot_and_saves_actual_fields(db, auths) -> None:
    ids = await _seed(db)
    service = ReviewService(auths["head"], db)

    listing = await service.list_self_eval(period_code="TEST-H2", dept_id=ids["dept_id"])
    items = [item for group in listing.groups for item in group.items]
    assert [item.contract_target_id for item in items] == [101, 102, 103]
    assert [item.weight for item in items] == [Decimal("40.00"), Decimal("30.00"), Decimal("30.00")]
    assert listing.can_submit is True

    await service.save_self_eval(
        data=SelfEvalBatchSaveSchema(
            period_code="TEST-H2",
            dept_id=ids["dept_id"],
            items=[
                _item(
                    101,
                    actual_value="已完成 3 个项目，进度 100%",
                    progress_grade="completed",
                    attachments=[{"name": "验收单.pdf", "url": "/files/p71.pdf", "size": 2048, "type": "pdf"}],
                )
            ],
        )
    )
    row = (await db.execute(select(SelfEvalModel).where(SelfEvalModel.contract_target_id == 101))).scalars().one()
    assert row.actual_value == "已完成 3 个项目，进度 100%"
    assert row.attachments == [{"name": "验收单.pdf", "url": "/files/p71.pdf", "size": 2048, "type": "pdf"}]
    assert row.index_library_uuid == "u-1"


async def test_self_eval_locked_until_evaluation_launched(db, auths) -> None:
    """发起考核前，完成情况录入整表只读；发起后恢复可写（1209 评审）。"""
    ids = await _seed(db)
    contract = await db.get(ContractModel, 1)
    contract.evaluation_launched_at = None
    await db.flush()

    service = ReviewService(auths["head"], db)
    listing = await service.list_self_eval(period_code="TEST-H2", dept_id=ids["dept_id"])
    assert listing.evaluation_launched is False
    assert listing.can_submit is False
    with pytest.raises(CustomException, match="尚未发起"):
        async with db.begin_nested():
            await service.save_self_eval(
                data=SelfEvalBatchSaveSchema(
                    period_code="TEST-H2",
                    dept_id=ids["dept_id"],
                    items=[_item(101, actual_value="未发起时不可录入")],
                )
            )

    contract.evaluation_launched_at = datetime.now(UTC)
    await db.flush()
    launched = await service.list_self_eval(period_code="TEST-H2", dept_id=ids["dept_id"])
    assert launched.evaluation_launched is True and launched.can_submit is True


async def test_self_eval_includes_p6_evidence(db, auths) -> None:
    ids = await _seed(db)
    listing = await ReviewService(auths["head"], db).list_self_eval(period_code="TEST-H2", dept_id=ids["dept_id"])
    item = [entry for group in listing.groups for entry in group.items if entry.contract_target_id == 101][0]
    assert listing.evidence_contract_version == "data-collection-evidence/v1"
    assert len(item.evidence) == 1
    assert item.evidence[0].demand_content == "项目综合评价原始数据"
    assert item.evidence[0].attachments[0].name == "项目数据.xlsx"
    assert item.evidence[0].relation == "both"


async def test_finance_hrbp_and_editor_permissions(db, auths) -> None:
    ids = await _seed(db)
    finance = ReviewService(auths["finance"], db)
    finance_list = await finance.list_self_eval(period_code="TEST-H2", dept_id=ids["dept_id"])
    assert finance_list.index_write_types == ["财务指标"]
    await finance.save_self_eval(
        data=SelfEvalBatchSaveSchema(
            period_code="TEST-H2", dept_id=ids["dept_id"],
            items=[_item(103, actual_value="费用率 98%")],
        )
    )
    with pytest.raises(CustomException):
        await finance.save_self_eval(
            data=SelfEvalBatchSaveSchema(
                period_code="TEST-H2", dept_id=ids["dept_id"],
                items=[_item(101, actual_value="越权修改业务指标")],
            )
        )

    hrbp = ReviewService(auths["hrbp"], db)
    await hrbp.save_self_eval(
        data=SelfEvalBatchSaveSchema(
            period_code="TEST-H2", dept_id=ids["dept_id"], items=[_item(102, actual_value="完成 2 次培训")],
        )
    )
    with pytest.raises(CustomException):
        await hrbp.save_self_eval(
            data=SelfEvalBatchSaveSchema(
                period_code="TEST-H2", dept_id=ids["dept_id"], items=[_item(103, actual_value="越权修改财务指标")],
            )
        )

    editor = ReviewService(auths["editor"], db)
    await editor.save_self_eval(
        data=SelfEvalBatchSaveSchema(
            period_code="TEST-H2", dept_id=ids["dept_id"], items=[_item(101, actual_value="编辑者代填")],
        )
    )
    editor_list = await editor.list_self_eval(period_code="TEST-H2", dept_id=ids["dept_id"])
    assert editor_list.can_submit is False
    with pytest.raises(CustomException):
        await editor.submit_self_eval(
            data=SelfEvalBatchSaveSchema(
                period_code="TEST-H2", dept_id=ids["dept_id"], items=[_item(101, completion_description="完成")],
            )
        )


async def test_review_scores_history_reject_and_result_contract(db, auths) -> None:
    ids = await _seed(db)
    head = ReviewService(auths["head"], db)
    payload = SelfEvalBatchSaveSchema(
        period_code="TEST-H2", dept_id=ids["dept_id"],
        items=[
            _item(101, actual_value="3 个项目", progress_grade="completed"),
            _item(102, actual_value="2 次培训", progress_grade="steady_progress"),
            _item(103, actual_value="98%", progress_grade="completed"),
        ],
    )
    await head.save_self_eval(data=payload)
    await ReviewService(auths["finance"], db).upload_self_eval(
        data=SelfEvalUploadSchema(
            period_code="TEST-H2", dept_id=ids["dept_id"], upload_type="finance",
            items=[_item(103, actual_value="98%", progress_grade="completed")],
        )
    )
    await ReviewService(auths["hrbp"], db).upload_self_eval(
        data=SelfEvalUploadSchema(
            period_code="TEST-H2", dept_id=ids["dept_id"], upload_type="hrbp",
            items=[_item(102, actual_value="2 次培训", progress_grade="steady_progress")],
        )
    )
    await head.submit_self_eval(data=payload)

    ops = ReviewService(auths["ops"], db)
    # 初审驳回后回到可编辑，重提后进入 submitted；历史保留驳回原因。
    await ops.reject_initial_review(
        data=InitialReviewRejectSchema(
            period_code="TEST-H2", dept_id=ids["dept_id"], reason="实际完成值需补充证据",
        )
    )
    rejected = await head.list_self_eval(period_code="TEST-H2", dept_id=ids["dept_id"])
    assert rejected.overall_status == "rejected"
    resubmit = SelfEvalBatchSaveSchema(
        period_code="TEST-H2", dept_id=ids["dept_id"],
        items=[
            _item(101, actual_value="3 个项目（补充验收单）", progress_grade="completed"),
            _item(102, actual_value="2 次培训", progress_grade="steady_progress"),
            _item(103, actual_value="98%", progress_grade="completed"),
        ],
    )
    await head.save_self_eval(data=resubmit)
    await head.submit_self_eval(data=resubmit)

    group = (await ops.list_initial_review(period_code="TEST-H2"))[0]
    assert group.total_weight == Decimal("100.00")
    await ops.approve_initial_review(
        data=InitialReviewApproveSchema(
            period_code="TEST-H2", dept_id=ids["dept_id"],
            scores=[
                {"contract_target_id": 101, "review_score": Decimal("90"), "review_note": "完成质量高"},
                {"contract_target_id": 102, "review_score": Decimal("80"), "review_note": ""},
                {"contract_target_id": 103, "review_score": Decimal("100"), "review_note": "费用控制达标"},
            ],
        )
    )

    reviewed = await head.list_self_eval(period_code="TEST-H2", dept_id=ids["dept_id"])
    item = [entry for group in reviewed.groups for entry in group.items if entry.contract_target_id == 101][0]
    assert item.review_score == Decimal("90.00")
    assert item.review_final_score == Decimal("90.00")
    assert item.review_comment == "完成质量高"

    history = await head.self_eval_history(period_code="TEST-H2", dept_id=ids["dept_id"])
    assert {entry.action for entry in history} >= {"submit", "reject", "approve"}
    assert any(entry.operator_name == "运营" for entry in history)
    reject_entry = next(entry for entry in history if entry.action == "reject")
    assert reject_entry.reason == "实际完成值需补充证据"

    result = await ops.evaluation_result(period_code="TEST-H2", dept_id=ids["dept_id"])
    assert result.contract_version == "contract-evaluation/v1"
    dept = result.depts[0]
    assert dept.contract is not None and dept.contract.version_no == 1
    assert dept.self_eval_status == "approved"
    assert dept.total_weight == Decimal("100.00")
    assert dept.final_score == Decimal("90.00")  # (90×40 + 80×30 + 100×30) / 100
    assert dept.score_review is not None and dept.score_review.status == "pending_emt"


@pytest.mark.parametrize("filename", ["evidence.png", "乙方自评佐证.png"])
async def test_self_eval_attachment_storage_and_scope(db, auths, tmp_path, monkeypatch, filename, test_client):
    from io import BytesIO

    from fastapi import UploadFile
    from httpx import ASGITransport, AsyncClient
    from starlette.datastructures import Headers

    from app.config.setting import settings
    from app.core.dependencies import db_getter, get_current_user
    from app.modules.perf.review.schema import SelfEvalAttachmentSchema

    await _seed(db)
    monkeypatch.chdir(tmp_path)
    content = b"\x89PNG\r\n\x1a\n"
    file = UploadFile(BytesIO(content), filename=filename, size=len(content), headers=Headers({"content-type": "image/png"}))
    head = ReviewService(auths["head"], db)
    with pytest.raises(CustomException):
        await head.upload_self_eval_attachment("TEST-H2", 11, 999, file)
    with pytest.raises(CustomException):
        await ReviewService(auths["finance"], db).upload_self_eval_attachment("TEST-H2", 11, 101, file)
    assert not list(tmp_path.rglob("*.png"))
    app = test_client.app
    auth = auths["head"].model_copy(update={"permissions": ["module_perf:review:save"]})
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: auth)
    monkeypatch.setitem(app.dependency_overrides, db_getter, lambda: db)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client:
        response = await client.post(
            "/perf/review/self-evaluation/attachment",
            data={"period_code": "TEST-H2", "dept_id": 11, "contract_target_id": 101},
            files={"file": (filename, content, "image/png")},
        )
    assert response.status_code == 200
    ref = SelfEvalAttachmentSchema.model_validate(response.json()["data"])
    assert ref.name == filename and ref.size == len(content) and ref.type == "image/png"
    assert ref.url.startswith(f"{settings.ROOT_PATH}/static/upload/file/")
    assert (tmp_path / ref.url.removeprefix(settings.ROOT_PATH + "/")).read_bytes() == content
    await head.save_self_eval(SelfEvalBatchSaveSchema(
        period_code="TEST-H2", dept_id=11, items=[_item(101, attachments=[ref])],
    ))
    listing = await head.list_self_eval("TEST-H2", 11)
    assert next(i for g in listing.groups for i in g.items if i.contract_target_id == 101).attachments == [ref]

    row = await db.scalar(select(SelfEvalModel).where(SelfEvalModel.contract_target_id == 101))
    row.status = "submitted"
    await db.flush()
    with pytest.raises(CustomException, match="已提交"):
        await head.upload_self_eval_attachment("TEST-H2", 11, 101, file)
