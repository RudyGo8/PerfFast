"""P7.3–P7.5：初审完整性、得分校正约束与历史、述职打分约束。

复用 P7.2 用例的 SQLite 事务夹具（签约快照 + 三个指标），只补充 EMT/COO 身份与
部门授权；字段权限走默认职责基线（score_review: emt/coo/ops 可写）。
"""

from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.base_model import MappedBase
from app.core.base_schema import AuthSchema, CoreUserSchema
from app.core.exceptions import CustomException
from app.modules.perf.audit.model import AuditLogModel
from app.modules.perf.inbox.constants import KIND_TODO
from app.modules.perf.inbox.service import InboxService
from app.modules.perf.org.model import UserRoleDeptModel
from app.modules.perf.review.model import ScoreReviewModel, SelfEvalModel
from app.modules.perf.review.schema import (
    CalibrationUpdateSchema,
    InitialReviewApproveSchema,
    InitialReviewSubmitCalibrationSchema,
    PresentationSaveSchema,
    ScoreAdjustPairSchema,
    ScoreIndicatorDetailSchema,
    ScoreReviewUpdateSchema,
    SelfEvalBatchSaveSchema,
    SelfEvalUploadSchema,
)
from app.modules.perf.review.service import ReviewService, _parse_indicator_details
from app.modules.perf.review.workflow import pending_review_instance
from app.modules.system.role.model import RoleModel
from app.modules.system.user.model import UserModel, UserRolesModel
from tests.test_review_self_eval_p72 import _auth, _item, _seed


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
def auths() -> dict[str, AuthSchema]:
    return {
        "ops": _auth(1, "运营", "president_office_ops"),
        "head": _auth(2, "被考核人", "dept_head", kind="dept", dept_id=11),
        "finance": _auth(3, "财务", "finance"),
        "hrbp": _auth(4, "人力BP", "hrbp"),
        "editor": _auth(5, "编辑者", "editor", kind="dept", dept_id=11),
    }

SCORES = [
    {"contract_target_id": 101, "review_score": Decimal("90"), "review_note": "完成质量高"},
    {"contract_target_id": 102, "review_score": Decimal("80"), "review_note": ""},
    {"contract_target_id": 103, "review_score": Decimal("100"), "review_note": "费用控制达标"},
]
ITEMS = [
    _item(101, actual_value="3 个项目", progress_grade="completed"),
    _item(102, actual_value="2 次培训", progress_grade="steady_progress"),
    _item(103, actual_value="98%", progress_grade="completed"),
]


async def _seed_reviewers(db) -> dict[str, int]:
    """补 EMT / COO / 无授权 EMT 三个真实角色用户。"""
    db.add_all(
        [
            UserModel(id=6, username="emt", name="分管EMT", password="unused", status=0),
            UserModel(id=7, username="coo", name="COO", password="unused", status=0),
            UserModel(id=8, username="emt2", name="其他EMT", password="unused", status=0),
        ]
    )
    db.add_all(
        [
            RoleModel(id=6, name="分管EMT", code="emt", duty_code="emt"),
            RoleModel(id=7, name="COO", code="coo", duty_code="coo"),
        ]
    )
    db.add_all(
        [
            UserRolesModel(user_id=6, role_id=6),
            UserRolesModel(user_id=7, role_id=7),
            UserRolesModel(user_id=8, role_id=6),
            UserRoleDeptModel(user_id=6, role_id=6, dept_id=11),
        ]
    )
    await db.flush()
    from tests.review_workflow_support import install_review_workflow
    await install_review_workflow(db, include_emt=True)
    return {"emt": 6, "coo": 7, "emt2": 8}


async def _submitted(db, auths) -> dict[str, int]:
    ids = await _seed(db)
    await _seed_reviewers(db)
    head = ReviewService(auths["head"], db)
    payload = SelfEvalBatchSaveSchema(period_code="TEST-H2", dept_id=ids["dept_id"], items=ITEMS)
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
    return ids


async def _initial_approved(db, auths) -> ScoreReviewModel:
    ids = await _submitted(db, auths)
    await ReviewService(auths["ops"], db).approve_initial_review(
        data=InitialReviewApproveSchema(period_code="TEST-H2", dept_id=ids["dept_id"], scores=SCORES)
    )
    return (await db.execute(select(ScoreReviewModel))).scalars().one()


def _indicators(row: ScoreReviewModel, adjust: dict[int, tuple[Decimal, str]] | None = None) -> list[ScoreIndicatorDetailSchema]:
    """按已生成的初审明细构造入参；`adjust` 以指标 ID 指定 (adjust_score, adjust_reason)。"""
    values = adjust or {}
    return [
        ScoreIndicatorDetailSchema(
            target_id=item.target_id,
            name=item.name,
            type=item.type,
            weight=item.weight,
            cap_score=item.cap_score,
            base_score=item.base_score,
            adjust_score=values.get(item.target_id, (Decimal("0"), ""))[0],
            adjust_reason=values.get(item.target_id, (Decimal("0"), ""))[1],
        )
        for item in _parse_indicator_details(row.indicator_details)
    ]


def _update(row: ScoreReviewModel, indicators=None, **overrides) -> ScoreReviewUpdateSchema:
    return ScoreReviewUpdateSchema(
        indicator_details=_indicators(row) if indicators is None else indicators,
        emt_adjust=overrides.get("emt", ScoreAdjustPairSchema()),
        team_adjust=overrides.get("team", ScoreAdjustPairSchema()),
        ai_adjust=overrides.get("ai", ScoreAdjustPairSchema()),
        ceo_adjust=overrides.get("ceo", ScoreAdjustPairSchema()),
    )


async def test_initial_review_requires_every_indicator_and_known_targets(db, auths) -> None:
    ids = await _submitted(db, auths)
    ops = ReviewService(auths["ops"], db)
    with pytest.raises(CustomException) as missing:
        await ops.approve_initial_review(
            data=InitialReviewApproveSchema(period_code="TEST-H2", dept_id=ids["dept_id"], scores=SCORES[:2])
        )
    assert "请为全部指标填写初审得分" in missing.value.msg
    with pytest.raises(CustomException) as unknown:
        await ops.approve_initial_review(
            data=InitialReviewApproveSchema(
                period_code="TEST-H2",
                dept_id=ids["dept_id"],
                scores=[*SCORES, {"contract_target_id": 999, "review_score": Decimal("1"), "review_note": ""}],
            )
        )
    assert "不属于该部门" in unknown.value.msg

    await ops.approve_initial_review(
        data=InitialReviewApproveSchema(period_code="TEST-H2", dept_id=ids["dept_id"], scores=SCORES)
    )
    audit = (
        await db.execute(
            select(AuditLogModel).where(
                AuditLogModel.target_type == "self_eval", AuditLogModel.operation_type == "approve"
            )
        )
    ).scalars().one()
    assert [entry["name"] for entry in audit.after_data["scores"]] == ["项目综合评价", "团队建设", "费用控制率"]


async def test_initial_review_approved_to_calibration(db, auths) -> None:
    row = await _initial_approved(db, auths)
    ops = ReviewService(auths["ops"], db)

    passed = await ops.list_initial_review(period_code="TEST-H2", status="audit_passed_pending_submit")
    assert len(passed) == 1
    assert passed[0].audit_id == row.id
    assert passed[0].weighted_score == Decimal("90.00")
    stats = await ops.initial_review_stats(period_code="TEST-H2")
    assert stats.audit_passed_pending_submit == 1

    result = await ops.submit_initial_calibration(
        InitialReviewSubmitCalibrationSchema(period_code="TEST-H2", audit_ids=[row.id])
    )
    assert result["submitted_count"] == 1
    await db.refresh(row)
    assert row.audit_status == "submitted_calibration"
    assert row.calibration_status == "pending_calibration"


async def test_calibration_updates_total_and_result_contract(db, auths) -> None:
    row = await _initial_approved(db, auths)
    ops = ReviewService(auths["ops"], db)
    await ops.submit_initial_calibration(
        InitialReviewSubmitCalibrationSchema(period_code="TEST-H2", audit_ids=[row.id])
    )
    emt = ReviewService(_auth(6, "分管EMT", "emt"), db)
    rows = await emt.list_calibrations(period_code="TEST-H2")
    assert len(rows) == 1 and rows[0].calibration_status == "pending_calibration"
    saved = await emt.update_calibration(
        row.id, CalibrationUpdateSchema(calibration_delta=Decimal("2.5"), calibration_note="横向平衡")
    )
    assert saved.calibrated_score == Decimal("92.50")
    assert await pending_review_instance(db, row.period_id, row.dept_id) is not None
    finalized = await emt.submit_calibration(row.id)
    assert finalized.calibration_status == "calibrated"
    # EMT 提交校准即推进流程的 EMT 校准节点，待办随之关闭
    assert await pending_review_instance(db, row.period_id, row.dept_id) is None
    await db.refresh(row)
    assert row.status == "finalized"
    result = await ops.evaluation_result(period_code="TEST-H2", dept_id=row.dept_id)
    assert result.depts[0].final_score == Decimal("92.50")


def _admin(db) -> ReviewService:
    return ReviewService(
        AuthSchema(is_admin=True, user=CoreUserSchema(id=99, name="管理员", is_superuser=True)),
        db,
    )


async def test_calibration_admin_keeps_emt_task(db, auths) -> None:
    """管理员兜底校准不占用 EMT 的流程待办：业务定稿，实例仍停在 EMT 校准节点。"""
    row = await _initial_approved(db, auths)
    await ReviewService(auths["ops"], db).submit_initial_calibration(
        InitialReviewSubmitCalibrationSchema(period_code="TEST-H2", audit_ids=[row.id])
    )
    admin = _admin(db)
    await admin.update_calibration(
        row.id, CalibrationUpdateSchema(calibration_delta=Decimal("1"), calibration_note="")
    )
    finalized = await admin.submit_calibration(row.id)
    assert finalized.calibration_status == "calibrated"
    assert await pending_review_instance(db, row.period_id, row.dept_id) is not None


async def test_calibration_emt_not_blocked_without_task(db, auths) -> None:
    """初审由管理员兜底时实例停在运营节点，EMT 提交校准不应被流程待办拦住。"""
    ids = await _submitted(db, auths)
    admin = _admin(db)
    await admin.approve_initial_review(
        data=InitialReviewApproveSchema(period_code="TEST-H2", dept_id=ids["dept_id"], scores=SCORES)
    )
    row = (await db.execute(select(ScoreReviewModel))).scalars().one()
    await admin.submit_initial_calibration(
        InitialReviewSubmitCalibrationSchema(period_code="TEST-H2", audit_ids=[row.id])
    )
    emt = ReviewService(_auth(6, "分管EMT", "emt"), db)
    await emt.update_calibration(
        row.id, CalibrationUpdateSchema(calibration_delta=Decimal("0"), calibration_note="")
    )
    finalized = await emt.submit_calibration(row.id)
    assert finalized.calibration_status == "calibrated"


async def test_initial_review_admin_can_approve(db, auths) -> None:
    ids = await _submitted(db, auths)
    admin = ReviewService(
        AuthSchema(is_admin=True, user=CoreUserSchema(id=99, name="管理员", is_superuser=True)),
        db,
    )
    await admin.approve_initial_review(
        data=InitialReviewApproveSchema(
            period_code="TEST-H2", dept_id=ids["dept_id"], scores=SCORES
        )
    )
    rows = await admin.list_initial_review(period_code="TEST-H2", status="audit_passed_pending_submit")
    assert len(rows) == 1


async def test_score_review_guards_initial_scores_and_requires_reasons(db, auths) -> None:
    row = await _initial_approved(db, auths)
    emt = ReviewService(_auth(6, "分管EMT", "emt"), db)

    tampered = _indicators(row)
    tampered[0].base_score = Decimal("120")
    with pytest.raises(CustomException) as base_changed:
        await emt.update_score_review(row.id, _update(row, tampered))
    assert "初审得分与权重不可在得分评审阶段修改" in base_changed.value.msg

    with pytest.raises(CustomException) as no_item_reason:
        await emt.update_score_review(
            row.id, _update(row, _indicators(row, {101: (Decimal("2"), "")}))
        )
    assert "必须填写调整原因" in no_item_reason.value.msg

    with pytest.raises(CustomException) as no_total_reason:
        await emt.update_score_review(
            row.id, _update(row, emt=ScoreAdjustPairSchema(value=Decimal("1"), reason=""))
        )
    assert "总体调整分数后必须填写调整原因" in no_total_reason.value.msg

    # 只提交一个指标的校正：其余指标保留原值，不被清空。
    saved = await emt.update_score_review(
        row.id, _update(row, _indicators(row, {101: (Decimal("2"), "重点交付提前完成")}))
    )
    assert saved.indicator_details[0].adjust_score == Decimal("2.00")
    assert saved.indicator_details[1].adjust_score == Decimal("0.00")
    assert saved.final_score == Decimal("90.80")  # 90 + 2×40%

    audit = (
        await db.execute(
            select(AuditLogModel).where(
                AuditLogModel.target_type == "score_review", AuditLogModel.operation_type == "update"
            )
        )
    ).scalars().first()
    assert audit.before_data["final_score"] == "90.00"
    assert audit.after_data["indicators"][0]["adjust_reason"] == "重点交付提前完成"
    history = await ReviewService(auths["ops"], db).score_review_history(row.id)
    assert [entry.action for entry in history] == ["adjust"]
    assert history[0].operator_name == "分管EMT"


async def test_score_review_stage_owner_and_finalized_lock(db, auths) -> None:
    row = await _initial_approved(db, auths)
    emt = ReviewService(_auth(6, "分管EMT", "emt"), db)
    coo = ReviewService(_auth(7, "COO", "coo"), db)

    with pytest.raises(CustomException):
        await coo.update_score_review(row.id, _update(row))
    with pytest.raises(CustomException):
        await ReviewService(_auth(8, "其他EMT", "emt"), db).update_score_review(row.id, _update(row))

    await emt.approve_score_review(row.id)
    with pytest.raises(CustomException):
        await emt.update_score_review(row.id, _update(row))
    # 方案 §4.7.2：COO 轮同样可以逐项校正，不只是 CEO 加减分。
    saved = await coo.update_score_review(
        row.id, _update(row, _indicators(row, {102: (Decimal("-1"), "培训证据不足")}))
    )
    assert saved.review_stage == "coo"
    await coo.approve_score_review(row.id)
    with pytest.raises(CustomException) as locked:
        await coo.update_score_review(row.id, _update(row))
    assert "分数不可回退" in locked.value.msg


async def test_score_review_reject_restores_self_eval_and_traces_reason(db, auths) -> None:
    row = await _initial_approved(db, auths)
    emt = ReviewService(_auth(6, "分管EMT", "emt"), db)
    with pytest.raises(CustomException):
        await emt.reject_score_review(row.id, "")

    await emt.reject_score_review(row.id, "完成情况说明需补充验收材料")
    evals = (await db.execute(select(SelfEvalModel))).scalars().all()
    assert {item.status for item in evals} == {"rejected"}
    assert {item.reject_reason for item in evals} == {"完成情况说明需补充验收材料"}
    history = await ReviewService(auths["ops"], db).score_review_history(row.id)
    reject = next(entry for entry in history if entry.action == "reject")
    assert reject.reason == "完成情况说明需补充验收材料"


async def test_presentation_scores_admin_only(db, auths) -> None:
    ids = await _seed(db)
    await _seed_reviewers(db)
    admin = ReviewService(
        AuthSchema(
            is_admin=True,
            user=CoreUserSchema(id=9, name="管理员", is_superuser=True),
            identity=None,
        ),
        db,
    )
    saved = await admin.save_presentation_score(
        data=PresentationSaveSchema(
            period_code="TEST-H2",
            dept_id=ids["dept_id"],
            goal_raw_score=Decimal("90"),
            team_raw_score=Decimal("80"),
            ai_raw_score=Decimal("70"),
            goal_trimmed_score=Decimal("85"),
            team_trimmed_score=Decimal("80"),
            ai_trimmed_score=Decimal("75"),
            remark="首次归集",
        )
    )
    assert saved.overall_avg_score == Decimal("80.00")
    ledger = await admin.list_presentation_scores(period_code="TEST-H2")
    assert any(item.status == "recorded" and item.overall_avg_score == Decimal("80.00") for item in ledger)
    stats = await admin.presentation_stats(period_code="TEST-H2")
    assert stats.total_orgs >= 1 and stats.recorded == 1

    with pytest.raises(CustomException):
        await ReviewService(_auth(6, "分管EMT", "emt"), db).save_presentation_score(
            data=PresentationSaveSchema(
                period_code="TEST-H2",
                dept_id=ids["dept_id"],
                goal_trimmed_score=Decimal("90"),
                team_trimmed_score=Decimal("90"),
                ai_trimmed_score=Decimal("90"),
            )
        )

    await admin.save_presentation_score(
        data=PresentationSaveSchema(
            period_code="TEST-H2",
            dept_id=ids["dept_id"],
            goal_trimmed_score=Decimal("90"),
            team_trimmed_score=Decimal("90"),
            ai_trimmed_score=Decimal("90"),
        )
    )
    audits = (
        await db.execute(
            select(AuditLogModel).where(AuditLogModel.target_type == "presentation_score")
        )
    ).scalars().all()
    assert audits[-1].before_data["overall_avg_score"] == "80.00"
    assert audits[-1].after_data["overall_avg_score"] == "90.00"


async def test_inbox_projects_initial_review_todo_for_ops(db, auths) -> None:
    """P7.3：自评提交后运营的待办由自评状态投影，不再依赖流程实例。"""
    ids = await _submitted(db, auths)
    ops = _auth(1, "运营", "president_office_ops")
    service = InboxService(ops, db, role_codes={"president_office_ops"})

    page = await service.page(KIND_TODO, page_no=1, page_size=20)
    assert {item.biz_type for item in page.items} == {"initial_review"}
    item = page.items[0]
    assert (item.dept_id, item.period_id) == (ids["dept_id"], ids["period_id"])
    assert item.title == "室内BU 指标自评初审"
    assert (await service.counts()).todo == page.total == 1

    detail = await service.detail("initial_review", 100011)
    assert detail.item.biz_type == "initial_review"
    summary = {field.label: field.value for field in detail.summary}
    assert summary["业务类型"] == "initial_review"
    assert summary["当前节点"] == "总裁办运营初审"
    assert summary["当前轮次"] == "第 1 轮"


async def test_submitted_evidence_survives_initial_and_calibration(db, auths):
    from app.modules.perf.contract.model import ContractVersionModel

    await _seed(db)
    await _seed_reviewers(db)
    version = (await db.scalars(select(ContractVersionModel))).one()
    targets = version.snapshot["targets"]
    fourth = {**targets[0], "id": 104, "seq": 4, "uuid": "t-104", "index_library_uuid": "u-4", "annual_target": "第四项目标"}
    version.snapshot = {**version.snapshot, "targets": [*targets, fourth]}
    await db.flush()
    attachment = {"name": "佐证.png", "url": "/static/upload/file/proof.png"}
    items = [
        _item(i, actual_value=f"完成值{i}", completion_description=f"自评{i}", attachments=[attachment] if i == 104 else [])
        for i in (104, 102, 101, 103)
    ]
    for role, index in (("finance", 3), ("hrbp", 1)):
        await ReviewService(auths[role], db).upload_self_eval(SelfEvalUploadSchema(
            period_code="TEST-H2", dept_id=11, upload_type=role, items=[items[index]],
        ))
    await ReviewService(auths["head"], db).submit_self_eval(SelfEvalBatchSaveSchema(
        period_code="TEST-H2", dept_id=11, items=items,
    ))
    ops = ReviewService(auths["ops"], db)

    def check(rows):
        by_id = {item.contract_target_id: item for item in rows}
        assert set(by_id) == {101, 102, 103, 104}
        for target in version.snapshot["targets"]:
            item = by_id[target["id"]]
            assert item.annual_target == target["annual_target"]
            assert item.actual_value == f"完成值{target['id']}"
            assert item.completion_description == f"自评{target['id']}"
        assert by_id[104].attachments[0].name == "佐证.png"
        assert not by_id[101].attachments

    check((await ops.list_initial_review("TEST-H2"))[0].items)
    await ops.approve_initial_review(InitialReviewApproveSchema(
        period_code="TEST-H2", dept_id=11, scores=[*SCORES, {"contract_target_id": 104, "review_score": 80}],
    ))
    record = (await db.scalars(select(ScoreReviewModel))).one()
    await ops.submit_initial_calibration(InitialReviewSubmitCalibrationSchema(period_code="TEST-H2", audit_ids=[record.id]))
    emt = ReviewService(_auth(6, "分管EMT", "emt"), db)
    check((await emt.list_calibrations("TEST-H2"))[0].indicators)
    # 旧版打分回写的空快照也能读取原自评，同名指标按 ID 区分。
    record.indicator_details = [
        {**d, "actual_value": "", "annual_target": "", "self_comment": "", "attachments": []}
        for d in record.indicator_details
    ]
    await db.flush()
    check((await ops.list_initial_review("TEST-H2"))[0].items)
    check((await emt.list_calibrations("TEST-H2"))[0].indicators)
    assert all(not d["actual_value"] for d in record.indicator_details)


async def test_initial_score_is_blank_until_approved_and_explicit_zero_survives(db, auths):
    await _submitted(db, auths)
    ops = ReviewService(auths["ops"], db)
    pending = (await ops.list_initial_review("TEST-H2"))[0]
    assert len(pending.items) == 3
    assert all(item.review_score is None and item.review_weighted_score is None for item in pending.items)
    with pytest.raises(ValueError, match="review_score"):
        InitialReviewApproveSchema(
            period_code="TEST-H2", dept_id=11, scores=[{**SCORES[0], "review_score": None}, *SCORES[1:]],
        )
    await ops.approve_initial_review(InitialReviewApproveSchema(
        period_code="TEST-H2", dept_id=11, scores=[{**SCORES[0], "review_score": 0}, *SCORES[1:]],
    ))
    passed = (await ops.list_initial_review("TEST-H2"))[0]
    assert [(item.review_score, item.review_weighted_score) for item in passed.items] == [(0, 0), (80, 24), (100, 30)]


@pytest.mark.parametrize(("attribute", "expected"), [("", 32), ("权重指标", 32), ("红黑榜", 80), ("底限型指标", 80)])
def test_initial_scoring_applies_weight_only_to_weighted_items(attribute, expected):
    record = ScoreReviewModel(indicator_details=[{"target_id": 101, "weight": 40, "attribute": attribute}])
    data = InitialReviewApproveSchema(period_code="TEST-H2", dept_id=11, scores=[{"contract_target_id": 101, "review_score": 80}])
    details = ReviewService._apply_audit_scores(record, data.scores, "")
    assert details[0].calculated_score == record.final_score == expected
