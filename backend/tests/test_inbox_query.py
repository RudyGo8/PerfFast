"""P2.5 统一审批与待办中心：查询、权限、分页、详情与去重。

覆盖口径：
- 待办 / 已办 / 我发起的 / 抄送我的四类查询与计数同口径；
- 业务表与引擎任务按单据互斥，不重复计数；
- 分页与筛选在服务端完成，查询次数不随页大小增长；
- 详情返回当前节点、审批轨迹与「动作锁定」（P2.2/P2.3 未完成前不开放写操作）。
"""

import json
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import event, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.api.v1.routers  # noqa: F401  SQLAlchemy relationship registration
from app.core.base_model import MappedBase
from app.core.base_schema import AuthSchema, CoreUserSchema
from app.core.exceptions import CustomException
from app.modules.perf.approval.interfaces import PersonRef, WorkflowContext
from app.modules.perf.approval.model import (
    ApprovalInstanceModel,
    ApprovalLogModel,
    ApprovalNodeModel,
    WorkflowNotificationModel,
    WorkflowOutboxModel,
    WorkflowTaskModel,
)
from app.modules.perf.approval.workflow_constants import EVENT_CC_SENT, EVENT_CONTRACT_SECTION_SUBMITTED
from app.modules.perf.approval.workflow_notification import _publisher
from app.modules.perf.approval.workflow_registry import workflow_adapters
from app.modules.perf.audit.model import AuditLogModel
from app.modules.perf.contract.contract_controller import (
    get_contract_task_detail_controller,
    reject_contract_sign_task_controller,
    sign_contract_task_controller,
)
from app.modules.perf.contract.contract_schema import (
    ContractQueryParam,
    ContractSignRejectSchema,
    ContractSignSchema,
)
from app.modules.perf.contract.contract_service import ContractService
from app.modules.perf.contract.model import ContractApprovalModel, ContractModel
from app.modules.perf.dashboard.dashboard_service import DashboardService
from app.modules.perf.inbox.constants import KIND_CC, KIND_DONE, KIND_INITIATED, KIND_TODO
from app.modules.perf.inbox.schema import InboxQueryParam
from app.modules.perf.inbox.service import InboxService
from app.modules.perf.index.model import IndexChangeModel
from app.modules.perf.org.model import EditorAuthModel, UserRoleDeptModel
from app.modules.perf.org_mapping.model import PeriodOrgMappingModel, PeriodRoleGrantModel
from app.modules.perf.period.model import PeriodModel
from app.modules.perf.review.model import ScoreReviewModel
from app.modules.system.dept.model import DeptModel
from app.modules.system.menu.model import MenuModel
from app.modules.system.role.model import RoleMenusModel, RoleModel
from app.modules.system.user.model import UserModel, UserRolesModel

BASE = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
EMT_ID = 10
OWNER_ID = 20
OPS_ID = 30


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
    return AuthSchema(user=CoreUserSchema(id=EMT_ID, is_superuser=True))


async def _seed(db) -> None:
    db.add(PeriodModel(id=1, period_code="26H2", name="2026 下半年"))
    db.add_all(
        [
            # 合约：EMT 待办 / 初审待办 / 已通过且待乙方签署 / COO 待办
            ContractModel(
                id=1,
                period_id=1,
                dept_id=2,
                dept_name="研发部",
                approval_status="pending_emt",
                emt_id=EMT_ID,
                emt_name="EMT甲",
                party_b_id=OWNER_ID,
                party_b_name="负责人乙",
                party_a_id=EMT_ID,
                party_a_name="甲方丙",
                submit_count=1,
                submitted_time=BASE + timedelta(hours=1),
            ),
            ContractModel(
                id=2,
                period_id=1,
                dept_id=3,
                dept_name="市场部",
                approval_status="pending_review",
                party_b_id=OWNER_ID,
                party_b_name="负责人乙",
                submitted_time=BASE + timedelta(hours=2),
            ),
            ContractModel(
                id=3,
                period_id=1,
                dept_id=4,
                dept_name="财务部",
                approval_status="ceo_approved",
                sign_status="sign_initiated",
                party_b_id=OWNER_ID,
                party_b_name="负责人乙",
                party_a_id=EMT_ID,
                party_a_name="甲方丙",
                submitted_time=BASE + timedelta(hours=3),
            ),
            ContractModel(
                id=4,
                period_id=1,
                dept_id=5,
                dept_name="运营部",
                approval_status="pending_coo",
                party_b_id=OWNER_ID,
                party_b_name="负责人乙",
                submitted_time=BASE + timedelta(hours=4),
            ),
            # 指标变更：运营待办 + EMT 待办
            IndexChangeModel(
                id=1,
                change_no="IC000001",
                change_type="create",
                index_name="客户满意度",
                status="pending_ops",
                current_round=1,
                total_rounds=3,
                applicant_id=OWNER_ID,
                applicant_name="负责人乙",
                applied_at=BASE + timedelta(hours=5),
            ),
            IndexChangeModel(
                id=2,
                change_no="IC000002",
                change_type="update",
                index_name="交付及时率",
                status="pending_emt",
                current_round=2,
                total_rounds=3,
                applicant_id=OPS_ID,
                applicant_name="运营丁",
                applied_at=BASE + timedelta(hours=6),
            ),
            # 得分评审：EMT 待办
            ScoreReviewModel(
                id=1,
                period_id=1,
                dept_id=2,
                dept_name="研发部",
                status="pending_emt",
                review_stage="emt",
                total_score=88,
                no_team_score=90,
                final_score=88,
                emt_comment="请补充说明",
            ),
            # 通用引擎：自定义流程（非业务自维护类型）
            ApprovalInstanceModel(
                id=1,
                biz_type="custom_flow",
                biz_id=100,
                biz_title="自定义审批单",
                status="pending",
                current_seq=1,
                total_nodes=2,
                round=1,
                submitter_id=OWNER_ID,
                submitted_at=BASE + timedelta(hours=7),
            ),
            ApprovalNodeModel(
                instance_id=1,
                seq=1,
                node_code="review",
                node_key="review",
                node_name="部门复核",
                status="pending",
                round=1,
                assignee_id=EMT_ID,
            ),
            # P2.2 运行引擎：任务待办 + 我已办任务
            ApprovalInstanceModel(
                id=2,
                biz_type="runtime_flow",
                biz_id=200,
                biz_title="运行引擎审批单",
                status="pending",
                current_seq=1,
                total_nodes=2,
                round=1,
                submitter_id=OWNER_ID,
                submitted_at=BASE + timedelta(hours=8),
            ),
            ApprovalNodeModel(
                instance_id=2,
                seq=1,
                node_code="approve",
                node_key="approve",
                node_name="经理审批",
                node_type="APPROVAL",
                status="pending",
                round=1,
                operation_whitelist={"operations": ["approve", "reject", "comment"]},
            ),
            WorkflowTaskModel(
                instance_id=2,
                node_id=2,
                candidate_key=f"user:{EMT_ID}",
                assignee_id=EMT_ID,
                status="pending",
                round=1,
            ),
            WorkflowTaskModel(
                instance_id=2,
                node_id=2,
                candidate_key="role:coo",
                assignee_role="coo",
                status="pending",
                round=1,
            ),
            # 已办：合约审批流水 + 引擎审批日志
            ContractApprovalModel(
                contract_id=1,
                round=1,
                node="review",
                action="approve",
                operator_id=EMT_ID,
                operator_name="EMT甲",
                comment="初审通过",
                operated_time=BASE + timedelta(days=1),
            ),
            ApprovalLogModel(
                instance_id=2,
                node_code="approve",
                action="approve",
                operator_id=EMT_ID,
                operator_name="EMT甲",
                comment="同意",
                from_status="pending",
                to_status="pending",
                round=1,
                created_time=BASE + timedelta(days=2),
            ),
            # 抄送：Outbox 事件收件人包含 EMT
            WorkflowOutboxModel(
                aggregate_type="instance",
                aggregate_id="2",
                event_type=EVENT_CC_SENT,
                payload={
                    "node_id": 2,
                    "node_key": "cc",
                    "recipients": [{"user_id": EMT_ID, "name": "EMT甲"}],
                },
                dedup_key="cc:2",
                status="published",
                created_time=BASE + timedelta(days=3),
            ),
        ]
    )
    await db.flush()


def _service(db, auth, roles: set[str]) -> InboxService:
    return InboxService(auth, db, role_codes=roles)


async def test_todo_covers_all_sources_and_counts_match(db, super_auth):
    await _seed(db)
    service = _service(db, super_auth, {"emt"})

    page = await service.page(KIND_TODO, page_no=1, page_size=20)
    types = [item.biz_type for item in page.items]
    # 合约（仅分管 EMT 本人）+ 指标变更 + 得分评审 + 两个引擎实例；待签约不属于审批待办。
    assert set(types) == {"contract", "index_change", "review", "custom_flow", "runtime_flow"}
    assert types.count("contract") == 1
    assert page.total == len(page.items) == 5

    counts = await service.counts()
    assert counts.todo == page.total == 5
    assert counts.done == 2
    assert counts.initiated == 0
    assert counts.cc == 1


async def test_permission_isolation_between_users(db, super_auth):
    await _seed(db)
    other = AuthSchema(user=CoreUserSchema(id=99, is_superuser=True))
    page = await _service(db, other, {"emt"}).page(KIND_TODO, page_no=1, page_size=20)

    # 99 没有分管合约，也不在引擎任务里；指标变更 / 得分评审按角色可见（与业务口径一致）。
    assert "contract" not in {item.biz_type for item in page.items}
    assert "custom_flow" not in {item.biz_type for item in page.items}
    assert "runtime_flow" not in {item.biz_type for item in page.items}
    assert (await _service(db, other, {"emt"}).page(KIND_DONE, page_no=1, page_size=20)).total == 0
    assert (await _service(db, other, {"emt"}).page(KIND_INITIATED, page_no=1, page_size=20)).total == 0


async def test_department_options_follow_visible_inbox_items(db, super_auth):
    await _seed(db)
    db.add_all([
        DeptModel(id=2, name="研发部", code="dept2"),
        DeptModel(id=5, name="运营部", code="dept5"),
    ])
    await db.flush()

    service = _service(db, super_auth, {"emt"})
    options = await service.dept_options(KIND_TODO)
    assert [(option.id, option.name) for option in options] == [(2, "研发部")]
    assert await service.dept_options(KIND_INITIATED) == []


async def test_approval_notifications_are_unread_pending_and_recipient_scoped(db):
    await _seed(db)
    node = await db.get(ApprovalNodeModel, 2)
    node.node_type = "APPROVAL"
    for event_id, task_id, recipient, status in [
        (100, 100, EMT_ID, "pending"),
        (101, 101, EMT_ID, "approved"),
        (102, 102, OWNER_ID, "pending"),
    ]:
        db.add_all([
            WorkflowTaskModel(
                id=task_id, instance_id=node.instance_id, node_id=node.id,
                candidate_key=f"user:{recipient}:{task_id}", assignee_id=recipient, status=status,
            ),
            WorkflowOutboxModel(
                id=event_id, aggregate_type="instance", aggregate_id=str(node.instance_id),
                event_type="workflow.task.created", payload={"task_id": task_id}, dedup_key=f"task:{task_id}:created",
            ),
        ])
        await db.flush()
        db.add(WorkflowNotificationModel(outbox_id=event_id, recipient_id=recipient, created_at=BASE))
    await db.flush()

    service = InboxService(AuthSchema(user=CoreUserSchema(id=EMT_ID)), db)
    result = await service.approval_notifications()
    assert result.unread == 1
    assert [(item.id, item.biz_id, item.instance_id) for item in result.items] == [(100, 200, 2)]
    await service.mark_approval_notification_read(102)
    other = InboxService(AuthSchema(user=CoreUserSchema(id=OWNER_ID)), db)
    assert (await other.approval_notifications()).unread == 1

    await service.mark_approval_notification_read(100)
    await service.mark_approval_notification_read(100)
    assert (await service.approval_notifications()).unread == 0


async def test_party_a_task_resolves_without_changing_coo_session(db):
    await _seed(db)
    contract = await db.get(ContractModel, 3)
    contract.sign_status = "party_b_signed"
    db.add_all([
        UserModel(id=EMT_ID, username="multi_role_signer", name="甲方丙", password="unused"),
        DeptModel(id=4, name="财务部", code="multi_role_finance"),
        RoleModel(id=95, code="coo", name="COO"),
        RoleModel(id=96, code="contract_party_a", name="经营合约甲方"),
        MenuModel(id=95, name="审批待办", permission="module_perf:inbox:query", type=3),
        MenuModel(id=96, name="签署合约", permission="module_perf:contract:sign", type=3),
        MenuModel(id=97, name="查询合约", permission="module_perf:contract:query", type=3),
    ])
    await db.flush()
    db.add_all([
        UserRolesModel(user_id=EMT_ID, role_id=95),
        UserRolesModel(user_id=EMT_ID, role_id=96),
        RoleMenusModel(role_id=95, menu_id=95),
        RoleMenusModel(role_id=96, menu_id=95),
        RoleMenusModel(role_id=96, menu_id=96),
        RoleMenusModel(role_id=96, menu_id=97),
        PeriodOrgMappingModel(period_id=1, row_number=1, dept_id=4, source={}),
        PeriodRoleGrantModel(period_id=1, dept_id=4, role_id=96, user_id=EMT_ID),
    ])
    await db.flush()
    auth = AuthSchema(
        user=CoreUserSchema(id=EMT_ID),
        identity={"kind": "role", "role_code": "coo"},
        permissions=["module_perf:inbox:query"],
    )
    inbox = InboxService(auth, db, across_identities=True)
    items = await inbox.page(KIND_TODO, search=InboxQueryParam(flow_type="contract_sign"))
    assert [item.biz_id for item in items.items] == [3]
    assert (await inbox.detail("contract_sign", 3)).actionable_contract
    task_auth = await inbox.task_auth("contract_sign", 3, permission="module_perf:contract:sign")
    assert task_auth.identity["role_code"] == "contract_party_a"
    assert auth.identity["role_code"] == "coo"

    with pytest.raises(CustomException, match="无权"):
        await inbox.task_auth("contract_sign", 1, permission="module_perf:contract:sign")
    response = await get_contract_task_detail_controller(auth, db, 3)
    assert json.loads(response.body)["data"]["can_sign"]
    signed = await sign_contract_task_controller(auth, db, ContractSignSchema(contract_id=3, party="a"))
    assert json.loads(signed.body)["data"]["sign_status"] == "both_signed"
    assert auth.identity["role_code"] == "coo"
    with pytest.raises(CustomException, match="无权"):
        await inbox.task_auth("contract_sign", 3, permission="module_perf:contract:sign")


async def test_party_b_task_reject_sign_controller(db) -> None:
    await _seed(db)
    (await db.get(PeriodModel, 1)).is_current = True
    db.add_all([
        UserModel(id=OWNER_ID, username="party_b_signer", name="负责人乙", password="unused"),
        DeptModel(id=4, name="财务部", code="party_b_finance"),
        RoleModel(id=95, code="dept_head", name="部门负责人"),
        MenuModel(id=95, name="审批待办", permission="module_perf:inbox:query", type=3),
        MenuModel(id=96, name="签署合约", permission="module_perf:contract:sign", type=3),
    ])
    await db.flush()
    db.add_all([
        UserRolesModel(user_id=OWNER_ID, role_id=95),
        RoleMenusModel(role_id=95, menu_id=95),
        RoleMenusModel(role_id=95, menu_id=96),
        PeriodOrgMappingModel(period_id=1, row_number=1, dept_id=4, source={}),
        PeriodRoleGrantModel(period_id=1, dept_id=4, role_id=95, user_id=OWNER_ID),
    ])
    await db.flush()
    auth = AuthSchema(user=CoreUserSchema(id=OWNER_ID), permissions=["module_perf:inbox:query"])
    response = await reject_contract_sign_task_controller(
        auth,
        db,
        ContractSignRejectSchema(contract_id=3, party="b", reason="目标口径需调整"),
    )
    data = json.loads(response.body)["data"]
    assert data["approval_status"] == "rejected" and data["sign_status"] == "sign_rejected"
    assert data["reject_reason"] == "乙方拒签：目标口径需调整"


async def test_party_b_signing_notifies_party_a_across_identities(db, monkeypatch):
    await _seed(db)
    db.add(UserModel(id=EMT_ID, username="pending_party_a", name="甲方丙", password="unused"))
    await db.flush()
    owner = AuthSchema(user=CoreUserSchema(id=OWNER_ID, is_superuser=True))
    party_a = AuthSchema(user=CoreUserSchema(id=EMT_ID), identity={"kind": "role", "role_code": "coo"})
    inbox = InboxService(party_a, db)
    assert (await inbox.approval_notifications()).unread == 0

    async def owner_roles(*_args):
        return {"dept_head"}

    monkeypatch.setattr("app.modules.perf.contract.contract_service.get_user_role_codes", owner_roles)
    result = await ContractService(owner, db).sign(ContractSignSchema(contract_id=3, party="b"))
    assert result.sign_status == "party_b_signed"
    await _publisher.publish_pending(db)
    notices = await inbox.approval_notifications()
    assert notices.unread == 1
    item = notices.items[0]
    assert (item.biz_type, item.biz_id, item.role_code, item.instance_id) == ("contract_sign", 3, "contract_party_a", None)
    assert (await InboxService(owner, db).approval_notifications()).unread == 0
    await InboxService(owner, db).mark_approval_notification_read(item.id)
    assert (await inbox.approval_notifications()).unread == 1
    await inbox.mark_approval_notification_read(item.id)
    assert (await inbox.approval_notifications()).unread == 0


async def test_contract_approval_flag_checks_current_identity(db):
    await _seed(db)
    db.add_all([
        UserModel(id=90, name="审批人", username="multi_role_approver", password="unused"),
        RoleModel(id=90, code="coo", name="COO"),
        RoleModel(id=91, code="ceo", name="CEO"),
        MenuModel(id=90, name="审批待办", permission="module_perf:inbox:query", type=3),
        MenuModel(id=91, name="审批合约", permission="module_perf:contract:approve", type=3),
        ApprovalInstanceModel(
            id=3, biz_type="contract", biz_id=4, dept_id=5, period_id=1, status="pending",
            definition_snapshot={"nodes": [{
                "key": "coo_review", "type": "APPROVAL", "name": "COO审批",
                "handler": {"mode": "ROLE", "role_codes": ["coo"]},
                "operations": ["approve", "reject"],
            }]},
        ),
    ])
    await db.flush()
    db.add_all([
        UserRolesModel(user_id=90, role_id=90),
        UserRolesModel(user_id=90, role_id=91),
        RoleMenusModel(role_id=90, menu_id=90),
        RoleMenusModel(role_id=91, menu_id=90),
        RoleMenusModel(role_id=90, menu_id=91),
        ApprovalNodeModel(
            id=3, instance_id=3, seq=1, node_code="coo", node_key="coo_review", status="pending",
            operation_whitelist={"operations": ["approve", "reject"]},
        ),
        WorkflowTaskModel(id=90, instance_id=3, node_id=3, assignee_id=90, assignee_role="coo", candidate_key="user:90"),
    ])
    await db.flush()

    contract = await db.get(ContractModel, 4)
    auth = AuthSchema(user=CoreUserSchema(id=90), identity={"kind": "role", "role_code": "ceo"})
    service = ContractService(auth, db)
    assert not (await service._access_flags([contract]))[4]["can_approve"]
    search = ContractQueryParam(todo=True)
    conditions = await service._build_conditions(search)
    assert (await db.scalars(select(ContractModel.id).where(*conditions))).all() == []
    inbox = InboxService(auth, db, across_identities=True)
    scoped_detail = await inbox.detail("contract", contract.id, instance_id=3)
    assert scoped_detail.actionable_contract and scoped_detail.contract_task_id == 90
    scoped = await inbox.task_auth("contract", contract.id, permission="module_perf:contract:approve", task_id=90)
    assert scoped.identity["role_code"] == "coo"
    assert auth.identity["role_code"] == "ceo"
    with pytest.raises(CustomException, match="无权"):
        await inbox.task_auth("contract", contract.id, permission="module_perf:contract:approve", task_id=91)

    auth.identity = {"kind": "role", "role_code": "coo"}
    assert (await service._access_flags([contract]))[4]["can_approve"]
    conditions = await service._build_conditions(search)
    assert (await db.scalars(select(ContractModel.id).where(*conditions))).all() == [4]

    aggregate = auth.model_copy(update={
        "identity": None,
        "role_permissions": {"coo": frozenset({"module_perf:contract:approve"}), "ceo": frozenset()},
    })
    aggregate_service = ContractService(aggregate, db)
    assert (await aggregate_service._access_flags([contract]))[4]["can_approve"]
    assert (await aggregate_service.pending_approval(1, 10, search)).total == 1

    # CEO has business access but the only role that matched this task just lost its approve permission.
    denied = aggregate.model_copy(update={"role_permissions": {
        "coo": frozenset(), "ceo": frozenset({"module_perf:contract:approve"}),
    }})
    assert not (await ContractService(denied, db)._access_flags([contract]))[4]["can_approve"]

    from app.core.dependencies import AuthPermission

    # A permission from a system role without a business duty cannot be paired
    # with a different business role's department and assignment.
    permission_only = denied.model_copy(update={
        "permissions": ["module_perf:contract:approve"],
        "role_permissions": {"coo": frozenset(), "ceo": frozenset()},
    })
    scoped_auth = await AuthPermission(["module_perf:contract:approve"])(permission_only)
    assert scoped_auth.allowed_role_codes == frozenset()
    assert not (await ContractService(scoped_auth, db)._access_flags([contract]))[4]["can_approve"]


async def test_done_and_initiated_share_one_projection(db, super_auth):
    await _seed(db)
    service = _service(db, super_auth, {"emt"})

    done = await service.page(KIND_DONE, page_no=1, page_size=20)
    assert {item.biz_type for item in done.items} == {"contract", "runtime_flow"}
    assert all(item.acted_at is not None for item in done.items)

    owner_auth = AuthSchema(user=CoreUserSchema(id=OWNER_ID, is_superuser=True))
    initiated = await _service(db, owner_auth, {"dept_head"}).page(KIND_INITIATED, page_no=1, page_size=20)
    assert {item.biz_type for item in initiated.items} == {"contract", "custom_flow", "runtime_flow", "index_change"}


async def test_filters_and_server_side_pagination(db, super_auth):
    await _seed(db)
    service = _service(db, super_auth, {"emt"})

    filtered = await service.page(
        KIND_TODO, page_no=1, page_size=20, search=InboxQueryParam(flow_type="index_change")
    )
    assert filtered.total == 1
    assert filtered.items[0].title == "指标update审批：交付及时率"

    keyword = await service.page(KIND_TODO, page_no=1, page_size=20, search=InboxQueryParam(keyword="自定义"))
    assert keyword.total == 1
    assert keyword.items[0].biz_type == "custom_flow"

    status = await service.page(KIND_TODO, page_no=1, page_size=20, search=InboxQueryParam(status="pending_emt"))
    assert {item.biz_type for item in status.items} == {"contract", "index_change", "review"}

    first = await service.page(KIND_TODO, page_no=1, page_size=2)
    second = await service.page(KIND_TODO, page_no=2, page_size=2)
    assert first.total == second.total == 5
    assert len(first.items) == len(second.items) == 2
    assert {item.key for item in first.items}.isdisjoint({item.key for item in second.items})


async def test_detail_reuses_business_timeline_and_locks_actions(db, super_auth):
    await _seed(db)
    detail = await _service(db, super_auth, {"emt"}).detail("contract", 1)

    assert detail.item.biz_type == "contract"
    assert detail.item.dept_name == "研发部"
    assert [entry.action for entry in detail.timeline] == ["approve"]
    assert detail.timeline[0].operator_name == "EMT甲"
    assert detail.active_nodes[0].node_name == "分管EMT审批"
    assert [action.action for action in detail.actions] == ["approve", "reject"]
    assert all(action.enabled is False for action in detail.actions)
    assert all(action.reason for action in detail.actions)


async def test_engine_detail_and_cc_list(db, super_auth):
    await _seed(db)
    service = _service(db, super_auth, {"emt"})

    cc = await service.page(KIND_CC, page_no=1, page_size=20)
    assert cc.total == 1
    assert cc.items[0].biz_type == "runtime_flow"

    detail = await service.detail("runtime_flow", 200, instance_id=2)
    assert detail.definition_name is None
    assert [node.node_name for node in detail.active_nodes] == ["经理审批"]
    assert [action.action for action in detail.actions] == ["approve", "reject"]
    assert detail.actions[0].enabled is False
    assert [entry.action for entry in detail.timeline] == ["approve"]


async def test_engine_detail_rejects_non_participant(db, super_auth):
    await _seed(db)
    other = AuthSchema(user=CoreUserSchema(id=99, is_superuser=True))
    with pytest.raises(Exception) as exc:
        await _service(db, other, {"emt"}).detail("runtime_flow", 200, instance_id=2)
    assert "无权" in str(exc.value)


async def test_review_detail_uses_audit_history_when_available(db, super_auth):
    await _seed(db)
    db.add(
        AuditLogModel(
            operator_id=EMT_ID,
            operator_name="EMT甲",
            operation_module="review",
            operation_type="reject",
            target_type="score_review",
            target_id="1",
            target_name="研发部",
            change_summary="得分评审驳回：emt → emt，原因：请补充说明",
            before_data={"review_stage": "emt"},
            after_data={"review_stage": "emt", "status": "rejected"},
            operated_time=BASE + timedelta(days=4),
        )
    )
    await db.flush()

    detail = await _service(db, super_auth, {"emt"}).detail("review", 1)
    actions = [(entry.action, entry.state) for entry in detail.timeline]
    assert actions[0] == ("reject", "rejected")
    assert actions[-1] == ("pending", "current")
    assert detail.timeline[0].operator_name == "EMT甲"


async def test_query_count_does_not_grow_with_page(db, super_auth):
    await _seed(db)
    statements: list[str] = []

    def listener(conn, cursor, statement, parameters, context, executemany):  # noqa: ANN001
        statements.append(statement)

    engine = db.get_bind()
    event.listen(engine, "before_cursor_execute", listener)
    try:
        # 先预热请求级权限缓存（角色/周期授权），再比较不同页大小的查询次数。
        await _service(db, super_auth, {"emt"}).page(KIND_TODO, page_no=1, page_size=5)
        statements.clear()
        await _service(db, super_auth, {"emt"}).page(KIND_TODO, page_no=1, page_size=5)
        small = len(statements)
        statements.clear()
        await _service(db, super_auth, {"emt"}).page(KIND_TODO, page_no=1, page_size=20)
        large = len(statements)
    finally:
        event.remove(engine, "before_cursor_execute", listener)

    # 列表 + 计数 + 周期/部门/提交人批量回填，页大小不改变查询次数。
    assert small == large
    assert large <= 8


async def test_workbench_count_uses_the_same_source(db, super_auth):
    await _seed(db)
    inbox = _service(db, super_auth, {"emt"})
    inbox_total = (await inbox.page(KIND_TODO, page_no=1, page_size=5)).total
    dashboard_total, items = await DashboardService(super_auth, db)._load_todos(inbox, limit=5)
    assert dashboard_total == inbox_total
    assert len(items) == 5
    assert all(item.path for item in items)
    # 「待我审批」只统计审批引擎来源，不会超过我的待办总数。
    assert await inbox.count_approval_todo() <= inbox_total


async def test_engine_owns_only_its_exact_business_object(db, super_auth):
    await _seed(db)
    for instance_id, biz_id in [(3, 1), (4, 999)]:
        db.add(ApprovalInstanceModel(id=instance_id, biz_type="contract", biz_id=biz_id,
                                     biz_title="引擎合约", submitter_id=OWNER_ID))
        db.add(ApprovalNodeModel(instance_id=instance_id, seq=1, node_code="a", node_name="引擎结转",
                                 status="pending", assignee_id=EMT_ID))
    await db.flush()

    service = _service(db, super_auth, {"emt", "president_office_ops"})
    page = await service.page(KIND_TODO, search=InboxQueryParam(flow_type="contract"))
    assert {(item.biz_id, item.instance_id) for item in page.items} == {(1, 3), (2, None), (999, 4)}
    detail = await service.detail("contract", 1, instance_id=3)
    assert detail.item.title == "引擎合约"
    assert detail.item.instance_id == 3
    assert (await service.detail("contract", 999)).item.instance_id == 4
    with pytest.raises(Exception, match="无权"):
        await service.detail("contract", 1, instance_id=4)


async def test_parallel_todos_have_distinct_keys_and_stable_pages(db, super_auth):
    await _seed(db)
    db.add_all([
        ApprovalNodeModel(id=3, instance_id=2, seq=2, node_code="parallel", node_name="并行审批", status="pending"),
        ApprovalNodeModel(id=4, instance_id=2, seq=3, node_code="closed", node_name="旧节点", status="approved"),
        WorkflowTaskModel(id=3, instance_id=2, node_id=3, candidate_key=f"user:{EMT_ID}", assignee_id=EMT_ID),
        WorkflowTaskModel(id=4, instance_id=2, node_id=4, candidate_key=f"user:{EMT_ID}", assignee_id=EMT_ID),
    ])
    await db.flush()
    service = _service(db, super_auth, {"emt"})
    search = InboxQueryParam(flow_type="runtime_flow")
    first = await service.page(KIND_TODO, page_no=1, page_size=1, search=search)
    second = await service.page(KIND_TODO, page_no=2, page_size=1, search=search)
    assert first.total == second.total == 2
    assert {first.items[0].key, second.items[0].key} == {"task:1", "task:3"}
    assert (await service.counts()).todo == 6
    assert (await service.page(KIND_DONE, search=search)).items[0].key == "instance:2"


async def test_detail_requires_current_task_or_actual_participation(db, super_auth):
    await _seed(db)
    db.add_all([
        WorkflowTaskModel(instance_id=2, node_id=2, candidate_key="role:ceo", assignee_role="ceo", status="cancelled"),
        ApprovalLogModel(instance_id=2, node_code="approve", action="comment", operator_id=98),
    ])
    await db.flush()
    for user_id, roles in [(99, {"ceo"}), (98, set())]:
        auth = AuthSchema(user=CoreUserSchema(id=user_id))
        service = _service(db, auth, roles)
        assert (await service.page(KIND_TODO)).total == 0
        assert (await service.page(KIND_DONE)).total == 0
        with pytest.raises(Exception, match="无权"):
            await service.detail("runtime_flow", 200, instance_id=2)


async def test_cc_filters_before_pagination_across_full_history(db, super_auth):
    await _seed(db)
    db.add(WorkflowOutboxModel(aggregate_type="instance", aggregate_id="2", event_type=EVENT_CC_SENT,
                               payload={"node_key": "cc_old", "recipients": [{"user_id": str(EMT_ID)}]},
                               dedup_key="cc:older", created_time=BASE))
    await db.flush()
    db.add_all([
        WorkflowOutboxModel(aggregate_type="instance", aggregate_id="2", event_type=EVENT_CC_SENT,
                           payload={"recipients": [{"user_id": OWNER_ID}]}, dedup_key=f"other:{i}")
        for i in range(1001)
    ])
    db.add_all([
        WorkflowOutboxModel(aggregate_type="instance", aggregate_id="999", event_type=EVENT_CC_SENT,
                           payload={"recipients": [{"user_id": EMT_ID}]}, dedup_key="cc:missing"),
        WorkflowOutboxModel(aggregate_type="definition", aggregate_id="2", event_type=EVENT_CC_SENT,
                           payload={"recipients": [{"user_id": EMT_ID}]}, dedup_key="cc:wrong_aggregate"),
    ])
    await db.flush()
    service = _service(db, super_auth, {"emt"})
    first = await service.page(KIND_CC, page_size=1)
    second = await service.page(KIND_CC, page_no=2, page_size=1, search=InboxQueryParam(keyword="运行引擎"))
    assert first.total == second.total == (await service.counts()).cc == 2
    assert first.has_next is True
    assert second.has_next is False
    assert first.items[0].node_label == "cc"
    assert second.items[0].node_label == "cc_old"
    assert first.items[0].key != second.items[0].key


async def test_runtime_pending_task_requires_current_identity_and_duty(db):
    await _seed(db)
    finance = RoleModel(id=90, code="finance", name="财务")
    db.add_all([finance, RoleModel(id=91, code="ceo", name="首席执行官"),
                UserModel(id=90, name="财务甲", username="test_inbox_finance", password="unused")])
    await db.flush()
    db.add_all([UserRolesModel(user_id=90, role_id=90), UserRolesModel(user_id=90, role_id=91)])
    instance = await db.get(ApprovalInstanceModel, 2)
    instance.definition_snapshot = {"nodes": [{
        "key": "approve", "type": "APPROVAL", "name": "经理审批",
        "handler": {"mode": "ROLE", "role_codes": ["finance"]}, "operations": ["approve", "reject"],
    }]}
    db.add(WorkflowTaskModel(instance_id=2, node_id=2, candidate_key="user:90", assignee_id=90,
                             assignee_role="finance"))
    await db.flush()

    def service(role):
        auth = AuthSchema(user=CoreUserSchema(id=90), identity={"kind": "role", "role_code": role})
        return InboxService(auth, db)

    allowed = service("finance")
    assert (await allowed.page(KIND_TODO)).total == (await allowed.counts()).todo == 1
    assert (await allowed.detail("runtime_flow", 200, instance_id=2)).item.instance_id == 2

    wrong_identity = service("ceo")
    assert (await wrong_identity.page(KIND_TODO, search=InboxQueryParam(flow_type="runtime_flow"))).total == 0
    with pytest.raises(Exception, match="无权"):
        await wrong_identity.detail("runtime_flow", 200, instance_id=2)

    finance.status = 1
    await db.flush()
    assert (await allowed.page(KIND_TODO)).total == (await allowed.counts()).todo == 0
    with pytest.raises(Exception, match="无权"):
        await allowed.detail("runtime_flow", 200, instance_id=2)


async def test_sign_and_confirm_history_remains_one_completed_instance(db, super_auth):
    await _seed(db)
    db.add(ApprovalInstanceModel(id=3, biz_type="runtime_flow", biz_id=201, status="approved"))
    db.add_all([
        ApprovalLogModel(instance_id=3, node_code="sign", action="sign", operator_id=EMT_ID),
        ApprovalLogModel(instance_id=3, node_code="confirm", action="confirm", operator_id=EMT_ID),
    ])
    await db.flush()
    service = _service(db, super_auth, {"emt"})
    done = await service.page(KIND_DONE, search=InboxQueryParam(flow_type="runtime_flow"))
    assert {item.key for item in done.items} == {"instance:2", "instance:3"}
    assert done.total == 2
    assert (await service.detail("runtime_flow", 201)).item.instance_id == 3


async def test_review_rejection_is_visible_after_other_reviewer_approved(db, super_auth):
    await _seed(db)
    review = await db.get(ScoreReviewModel, 1)
    review.status = "rejected"
    review.emt_reviewer_id = OWNER_ID
    review.emt_reviewed_at = BASE
    db.add(AuditLogModel(
        operator_id=EMT_ID, operator_name="评审甲", operation_module="review", operation_type="reject",
        target_type="score_review", target_id="1", target_name="研发部", change_summary="COO 驳回",
        operated_time=BASE + timedelta(days=1),
    ))
    await db.flush()
    service = _service(db, super_auth, set())
    done = await service.page(KIND_DONE, search=InboxQueryParam(flow_type="review"))
    assert [item.biz_id for item in done.items] == [1]
    assert (await service.detail("review", 1)).timeline[-1].action == "reject"


async def test_runtime_snapshot_assignee_loses_visibility_when_dept_grant_removed(db):
    await _seed(db)
    db.add_all([RoleModel(id=90, code="finance", name="财务"),
                UserModel(id=90, name="财务甲", username="test_inbox_finance", password="unused")])
    await db.flush()
    grant = UserRoleDeptModel(user_id=90, role_id=90, dept_id=2)
    db.add_all([UserRolesModel(user_id=90, role_id=90), grant])
    instance = await db.get(ApprovalInstanceModel, 2)
    instance.dept_id = 2
    instance.definition_snapshot = {"nodes": [{
        "key": "approve", "type": "APPROVAL", "name": "经理审批",
        "handler": {"mode": "DEPT_ROLE", "role_codes": ["finance"]}, "operations": ["approve", "reject"],
    }]}
    db.add(WorkflowTaskModel(instance_id=2, node_id=2, candidate_key="user:90", assignee_id=90, assignee_role="finance"))
    await db.flush()

    auth = AuthSchema(user=CoreUserSchema(id=90), identity={"kind": "role", "role_code": "finance"})
    service = InboxService(auth, db)
    assert (await service.page(KIND_TODO)).total == (await service.counts()).todo == 1
    assert (await service.detail("runtime_flow", 200, instance_id=2)).item.instance_id == 2

    grant.is_deleted = True
    await db.flush()
    assert (await service.page(KIND_TODO)).total == (await service.counts()).todo == 0
    with pytest.raises(Exception, match="无权"):
        await service.detail("runtime_flow", 200, instance_id=2)


async def test_editor_todo_requires_trusted_edit_scope(db, monkeypatch):
    await _seed(db)
    db.add_all([DeptModel(id=2, name="研发部", code="test_inbox_dept_2", status=0),
                RoleModel(id=90, code="editor", name="编制人"),
                UserModel(id=90, name="编制甲", username="test_inbox_editor", password="unused")])
    await db.flush()
    grant = EditorAuthModel(user_id=90, dept_id=2, period_id=1, module="contract", status=0)
    db.add_all([UserRolesModel(user_id=90, role_id=90), grant])
    instance = await db.get(ApprovalInstanceModel, 2)
    instance.dept_id = 2
    instance.period_id = 1
    instance.definition_snapshot = {"nodes": [{
        "key": "approve", "type": "FILL", "name": "辅助编制",
        "handler": {"mode": "DEPT_ROLE", "role_codes": ["editor"]}, "operations": ["edit"],
    }]}
    node = await db.get(ApprovalNodeModel, 2)
    node.operation_whitelist = {"operations": ["edit"]}
    db.add(WorkflowTaskModel(instance_id=2, node_id=2, candidate_key="user:90", assignee_id=90, assignee_role="editor"))
    await db.flush()

    class Adapter:
        async def build_context(self, db, instance_id):
            return WorkflowContext(
                biz_type="runtime_flow", biz_id=200, period_id=1, dept_id=2,
                submitter=PersonRef(user_id=OWNER_ID), variables={"module": "contract"},
            )

    auth = AuthSchema(user=CoreUserSchema(id=90), identity={"kind": "dept", "role_code": "editor", "dept_id": 2})
    service = InboxService(auth, db)
    assert (await service.page(KIND_TODO)).total == 0

    monkeypatch.setitem(workflow_adapters, "runtime_flow", Adapter())
    assert (await service.page(KIND_TODO)).total == (await service.counts()).todo == 1
    actions = (await service.detail("runtime_flow", 200, instance_id=2)).actions
    assert [(action.action, action.enabled) for action in actions] == [("edit", False)]

    grant.module = "data_collection"
    await db.flush()
    assert (await service.page(KIND_TODO)).total == (await service.counts()).todo == 0
    with pytest.raises(Exception, match="无权"):
        await service.detail("runtime_flow", 200, instance_id=2)


async def test_section_submit_notifies_party_b(db):
    """财务/BP/战略管理段位提交后，乙方在通知中心看到未读提示并可直接回目标制定页。"""
    await _seed(db)
    db.add(
        ContractModel(
            id=7,
            period_id=1,
            dept_id=6,
            dept_name="战略部",
            approval_status="draft",
            party_b_id=OWNER_ID,
            party_b_name="负责人乙",
        )
    )
    await db.flush()
    db.add(
        WorkflowOutboxModel(
            id=200,
            aggregate_type="contract",
            aggregate_id="7",
            event_type=EVENT_CONTRACT_SECTION_SUBMITTED,
            payload={"contract_id": 7, "recipient_id": OWNER_ID, "section_label": "财务指标"},
            dedup_key="contract:7:section-submit:test",
        )
    )
    await db.flush()
    db.add(WorkflowNotificationModel(outbox_id=200, recipient_id=OWNER_ID, created_at=BASE))
    await db.flush()

    owner = InboxService(AuthSchema(user=CoreUserSchema(id=OWNER_ID)), db)
    notices = await owner.approval_notifications()
    assert notices.unread == 1
    item = notices.items[0]
    assert (item.biz_type, item.biz_id, item.node_name) == ("contract_section", 7, "财务指标")
    assert (item.dept_id, item.period_id) == (6, 1)
    # 只有乙方本人收到，其他身份收不到
    assert (await InboxService(AuthSchema(user=CoreUserSchema(id=EMT_ID)), db).approval_notifications()).unread == 0

    await owner.mark_approval_notification_read(200)
    assert (await owner.approval_notifications()).unread == 0
