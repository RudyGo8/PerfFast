"""P2.3 动态人员解析与实时权限治理。

覆盖（对应需求 3～6 节）：
1. 9 种处理人规则：USER/ROLE/DEPT_ROLE/PERIOD_ROLE/RELATION/SUBMITTER/BIZ_CREATOR/
   BUSINESS_OWNER/PREVIOUS_ASSIGNEE；
2. 周期映射优先、跨周期不回落全局授予、停用人员/失效角色明确报错；
3. 生效身份与部门域：多部门负责人必须切换到对应部门身份，禁止合并多个身份；
4. 任务快照失效：角色回收后，原任务立即不可处理；
5. 辅助编辑者只能保存（edit/comment），不得提交/审批/签署；
6. 财务只能编辑字段权限允许的字段；
7. 管理员身份不得代替业务角色审批/签署；
8. 甲乙方签署必须分别以各自身份执行，不因同一人重复而跳过。
"""

from __future__ import annotations

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.api.v1.routers  # noqa: F401
from app.common.enums import RET
from app.core.base_model import MappedBase
from app.core.base_schema import AuthSchema, CoreUserSchema
from app.core.exceptions import CustomException
from app.modules.perf.approval.interfaces import PersonRef, TaskSnapshot, WorkflowContext
from app.modules.perf.approval.model import WorkflowDefinitionModel, WorkflowVersionModel
from app.modules.perf.approval.workflow_identity import (
    WorkflowPermissionChecker,
    WorkflowPersonResolver,
)
from app.modules.perf.approval.workflow_runtime import WorkflowRuntimeEngine
from app.modules.perf.approval.workflow_schema import (
    WorkflowHandlerRuleSchema,
    WorkflowNodeSchema,
)
from app.modules.perf.org.model import DeptProfileModel, EditorAuthModel
from app.modules.perf.org_mapping.model import PeriodOrgMappingModel, PeriodRoleGrantModel
from app.modules.perf.period.model import PeriodModel
from app.modules.system.dept.model import DeptModel
from app.modules.system.role.model import RoleModel
from app.modules.system.user.model import UserModel, UserRolesModel
from tests.test_workflow_protocol import approval, edge, fill, flow, node

HEAD, EMT, HRBP, PARTY_A, OPS, FINANCE, EDITOR, COO, CEO = 10, 11, 12, 13, 14, 15, 16, 17, 18
DISABLED, H1_HEAD, PROVIDER, COLLAB, STRATEGY = 19, 20, 21, 22, 23

ROLE_IDS = {
    "dept_head": 1,
    "editor": 2,
    "emt": 3,
    "coo": 4,
    "ceo": 5,
    "president_office_ops": 6,
    "data_provider": 7,
    "hrbp": 8,
    "contract_party_a": 9,
    "index_collab": 10,
    "finance": 11,
    "strategy_admin": 12,
    "SUPER_ADMIN": 13,
}


@pytest.fixture
async def identity_db():
    engine = create_async_engine("sqlite+aiosqlite://")
    try:
        async with engine.begin() as conn:
            await conn.run_sync(MappedBase.metadata.create_all)
        async with async_sessionmaker(engine, expire_on_commit=False)() as db, db.begin():
            db.add_all(
                [
                    DeptModel(id=1, name="组甲", code="p23-d1"),
                    DeptModel(id=2, name="组乙", code="p23-d2"),
                    DeptModel(id=3, name="组丙", code="p23-d3"),
                    PeriodModel(id=1, name="26H1", period_code="26H1"),
                    PeriodModel(id=2, name="26H2", period_code="26H2", is_current=True),
                ]
            )
            db.add_all(
                [
                    RoleModel(id=role_id, name=code, code=code, duty_code=None if code == "SUPER_ADMIN" else code)
                    for code, role_id in ROLE_IDS.items()
                ]
            )
            db.add_all(
                [
                    UserModel(id=HEAD, name="负责人", username="p23_head", password="unused"),
                    UserModel(id=EMT, name="分管EMT", username="p23_emt", password="unused"),
                    UserModel(id=HRBP, name="人力BP", username="p23_hrbp", password="unused"),
                    UserModel(id=PARTY_A, name="签约甲方", username="p23_party_a", password="unused"),
                    UserModel(id=OPS, name="总裁办运营", username="p23_ops", password="unused"),
                    UserModel(id=FINANCE, name="财务", username="p23_finance", password="unused"),
                    UserModel(id=EDITOR, name="辅助编辑者", username="p23_editor", password="unused"),
                    UserModel(id=COO, name="COO", username="p23_coo", password="unused"),
                    UserModel(id=CEO, name="CEO", username="p23_ceo", password="unused"),
                    UserModel(id=DISABLED, name="停用人员", username="p23_disabled", password="unused", status=1),
                    UserModel(id=H1_HEAD, name="H1负责人", username="p23_h1_head", password="unused"),
                    UserModel(id=PROVIDER, name="数据提供人", username="p23_provider", password="unused"),
                    UserModel(id=COLLAB, name="指标协同", username="p23_collab", password="unused"),
                    UserModel(id=STRATEGY, name="战略管理", username="p23_strategy", password="unused"),
                ]
            )
            await db.flush()
            db.add_all(
                [
                    UserRolesModel(user_id=HEAD, role_id=ROLE_IDS["dept_head"]),
                    UserRolesModel(user_id=EMT, role_id=ROLE_IDS["emt"]),
                    UserRolesModel(user_id=EMT, role_id=ROLE_IDS["dept_head"]),  # 组丙负责人：多身份
                    UserRolesModel(user_id=HRBP, role_id=ROLE_IDS["hrbp"]),
                    UserRolesModel(user_id=PARTY_A, role_id=ROLE_IDS["contract_party_a"]),
                    UserRolesModel(user_id=OPS, role_id=ROLE_IDS["president_office_ops"]),
                    UserRolesModel(user_id=FINANCE, role_id=ROLE_IDS["finance"]),
                    UserRolesModel(user_id=EDITOR, role_id=ROLE_IDS["editor"]),
                    UserRolesModel(user_id=COO, role_id=ROLE_IDS["coo"]),
                    UserRolesModel(user_id=CEO, role_id=ROLE_IDS["ceo"]),
                    UserRolesModel(user_id=DISABLED, role_id=ROLE_IDS["president_office_ops"]),
                    UserRolesModel(user_id=H1_HEAD, role_id=ROLE_IDS["dept_head"]),
                    UserRolesModel(user_id=PROVIDER, role_id=ROLE_IDS["data_provider"]),
                    UserRolesModel(user_id=COLLAB, role_id=ROLE_IDS["index_collab"]),
                    UserRolesModel(user_id=STRATEGY, role_id=ROLE_IDS["strategy_admin"]),
                    DeptProfileModel(dept_id=1, head_id=HEAD),
                    DeptProfileModel(dept_id=2, head_id=HEAD),
                    DeptProfileModel(dept_id=3, head_id=EMT),
                    EditorAuthModel(dept_id=1, user_id=EDITOR, module="contract", period_id=None, status=0),
                ]
            )
            # 26H2 与 26H1 都已确认映射：周期责任只认各自映射，不回落全局授予。
            db.add_all(
                [
                    PeriodOrgMappingModel(period_id=2, row_number=1, dept_id=1, source={}),
                    PeriodOrgMappingModel(period_id=2, row_number=2, dept_id=2, source={}),
                    PeriodOrgMappingModel(period_id=2, row_number=3, dept_id=3, source={}),
                    PeriodOrgMappingModel(period_id=1, row_number=1, dept_id=1, source={}),
                ]
            )
            await db.flush()
            grants = []
            for period_id, dept_id, head_id in ((2, 1, HEAD), (2, 2, HEAD), (1, 1, H1_HEAD)):
                for role_code, user_id in (
                    ("dept_head", head_id),
                    ("emt", EMT),
                    ("hrbp", HRBP),
                    ("contract_party_a", PARTY_A),
                ):
                    grants.append(
                        PeriodRoleGrantModel(
                            period_id=period_id,
                            dept_id=dept_id,
                            role_id=ROLE_IDS[role_code],
                            user_id=user_id,
                        )
                    )
            grants.append(
                PeriodRoleGrantModel(period_id=2, dept_id=3, role_id=ROLE_IDS["dept_head"], user_id=EMT)
            )
            db.add_all(grants)
            await db.flush()
            yield db
    finally:
        await engine.dispose()


def auth_for(user_id: int, role_code: str, dept_id: int | None = None) -> AuthSchema:
    kind = "dept" if dept_id is not None else "role"
    return AuthSchema(
        user=CoreUserSchema(id=user_id),
        identity={"kind": kind, "role_code": role_code, "dept_id": dept_id},
    )


def context_for(
    *,
    dept_id: int = 1,
    period_id: int = 2,
    submitter_id: int = HEAD,
    business_creator: PersonRef | None = None,
    business_owner: PersonRef | None = None,
    previous_assignee: PersonRef | None = None,
    variables: dict | None = None,
    biz_id: int = 1,
) -> WorkflowContext:
    return WorkflowContext(
        biz_type="demo",
        biz_id=biz_id,
        period_id=period_id,
        dept_id=dept_id,
        submitter=PersonRef(user_id=submitter_id),
        business_creator=business_creator,
        business_owner=business_owner,
        previous_assignee=previous_assignee,
        variables=variables or {},
    )


def rule(mode: str, **kwargs) -> WorkflowHandlerRuleSchema:
    return WorkflowHandlerRuleSchema(mode=mode, **kwargs)


def snapshot_of(task) -> TaskSnapshot:
    return TaskSnapshot(
        task_id=task.id,
        node_key=(task.snapshot or {}).get("node_key", ""),
        candidate_key=task.candidate_key,
        assignee_id=task.assignee_id,
        assignee_name=task.assignee_name,
        assignee_role=task.assignee_role,
        round=task.round,
    )


class IdentityAdapter:
    """从已落库实例取周期/部门；上下文中的创建人/责任人由测试显式给出。"""

    biz_type = "demo"

    def __init__(
        self,
        *,
        biz_id: int,
        period_id: int = 2,
        dept_id: int = 1,
        submitter_id: int = HEAD,
        variables: dict | None = None,
    ) -> None:
        self.biz_id = biz_id
        self.period_id = period_id
        self.dept_id = dept_id
        self.submitter_id = submitter_id
        self.variables = variables or {}

    async def build_context(self, db, instance_id):
        return context_for(
            dept_id=self.dept_id,
            period_id=self.period_id,
            submitter_id=self.submitter_id,
            variables=self.variables,
            biz_id=self.biz_id,
        )

    async def validate_submit(self, db, context):
        return None

    async def validate_action(self, db, *, context, node, action, payload=None):
        return None

    async def snapshot(self, db, context):
        return {}

    async def on_node_enter(self, db, context, node):
        return None

    async def on_node_complete(self, db, context, node):
        return None

    async def on_reject(self, db, *, context, node, reason=None):
        return None

    async def on_cancel(self, db, *, context, reason=None):
        return None

    async def on_terminal(self, db, context, status):
        return None


async def publish(db, document, code: str) -> None:
    definition = WorkflowDefinitionModel(code=code, name="P2.3身份测试", biz_type="demo", status="enabled")
    db.add(definition)
    await db.flush()
    db.add(
        WorkflowVersionModel(
            definition_id=definition.id,
            version_no=1,
            status="published",
            version_slot="published",
            schema_version="1.0",
            definition_json=document.model_dump(mode="json"),
        )
    )
    await db.flush()


def engine_for(auth: AuthSchema, adapter: IdentityAdapter) -> WorkflowRuntimeEngine:
    return WorkflowRuntimeEngine.for_auth(auth, adapters={"demo": adapter})


async def start_flow(db, *, code: str, adapter: IdentityAdapter, auth: AuthSchema, submitter: int):
    adapter.submitter_id = submitter
    return await engine_for(auth, adapter).start(
        db,
        definition_code=code,
        biz_type="demo",
        biz_id=adapter.biz_id,
        submitter=PersonRef(user_id=submitter),
        period_id=adapter.period_id,
        dept_id=adapter.dept_id,
    )


async def test_task_replay_rechecks_current_identity(identity_db):
    db = identity_db
    await publish(db, emt_approval_flow(), "p23_task_replay")
    adapter = IdentityAdapter(biz_id=1013)
    instance = await start_flow(
        db, code="p23_task_replay", adapter=adapter, auth=auth_for(OPS, "president_office_ops"), submitter=OPS
    )
    request = {
        "task_id": instance.tasks[0].id,
        "operator": PersonRef(user_id=EMT),
        "action": "approve",
        "idempotency_key": "replay-task",
    }
    as_emt = engine_for(auth_for(EMT, "emt"), adapter)
    await as_emt.act(db, **request)
    assert (await as_emt.act(db, **request)).status == "approved"

    as_head = engine_for(auth_for(EMT, "dept_head", 3), adapter)
    with pytest.raises(CustomException) as denied:
        await as_head.act(db, **request)
    assert denied.value.code == RET.FORBIDDEN.code


async def test_submit_replay_rechecks_current_department(identity_db):
    db = identity_db
    await publish(db, dept_head_fill_flow(), "p23_submit_replay")
    adapter = IdentityAdapter(biz_id=1014)
    request = {
        "definition_code": "p23_submit_replay",
        "biz_type": "demo",
        "biz_id": 1014,
        "submitter": PersonRef(user_id=HEAD),
        "period_id": 2,
        "dept_id": 1,
        "idempotency_key": "replay-submit",
    }
    first = await engine_for(auth_for(HEAD, "dept_head", 1), adapter).start(db, **request)
    assert first.status == "pending"

    with pytest.raises(CustomException) as denied:
        await engine_for(auth_for(HEAD, "dept_head", 2), adapter).start(db, **request)
    assert denied.value.code == RET.FORBIDDEN.code


async def test_runtime_preserves_adapter_field_permission_object(identity_db):
    db = identity_db
    await publish(db, field_flow({"mode": "ROLE", "role_codes": ["finance"]}, ["indexName"]), "p23_runtime_fields")
    adapter = IdentityAdapter(biz_id=1015, variables={"field_object": "contract_target"})
    instance = await start_flow(
        db, code="p23_runtime_fields", adapter=adapter, auth=auth_for(OPS, "president_office_ops"), submitter=OPS
    )

    with pytest.raises(CustomException) as denied:
        await engine_for(auth_for(FINANCE, "finance"), adapter).act(
            db, task_id=instance.tasks[0].id, operator=PersonRef(user_id=FINANCE), action="edit"
        )
    assert denied.value.code == RET.FORBIDDEN.code


async def test_start_rejects_scope_mismatching_the_business_object(identity_db):
    db = identity_db
    await publish(db, dept_head_fill_flow(), "p23_scope_mismatch")
    adapter = IdentityAdapter(biz_id=1016, dept_id=1)
    with pytest.raises(CustomException) as denied:
        await engine_for(auth_for(HEAD, "dept_head", 1), adapter).start(
            db,
            definition_code="p23_scope_mismatch",
            biz_type="demo",
            biz_id=1016,
            submitter=PersonRef(user_id=HEAD),
            period_id=2,
            dept_id=2,
        )
    assert denied.value.code == RET.FORBIDDEN.code


async def test_start_records_adapter_scope_when_request_omits_it(identity_db):
    db = identity_db
    await publish(db, dept_head_fill_flow(), "p23_scope_defaults")
    adapter = IdentityAdapter(biz_id=1017, dept_id=1, period_id=2)
    instance = await engine_for(auth_for(HEAD, "dept_head", 1), adapter).start(
        db, definition_code="p23_scope_defaults", biz_type="demo", biz_id=1017, submitter=PersonRef(user_id=HEAD)
    )
    assert (instance.dept_id, instance.period_id) == (1, 2)


async def test_registered_adapter_is_available_to_request_scoped_engines(identity_db):
    db = identity_db
    await publish(db, dept_head_fill_flow(), "p23_registered_adapter")
    auth = auth_for(HEAD, "dept_head", 1)
    registration = WorkflowRuntimeEngine()
    registration.register_adapter(IdentityAdapter(biz_id=1019))
    request = {
        "definition_code": "p23_registered_adapter", "biz_type": "demo", "biz_id": 1019,
        "submitter": PersonRef(user_id=HEAD),
    }
    try:
        with pytest.raises(CustomException) as unregistered:
            await WorkflowRuntimeEngine.for_auth(auth, adapters={}).start(db, **request)
        assert unregistered.value.code == RET.SERVERERR.code

        instance = await WorkflowRuntimeEngine.for_auth(auth).start(db, **request)
        assert instance.tasks[0].assignee_id == HEAD
    finally:
        registration.adapters.pop("demo")


async def test_task_allows_one_person_to_use_either_matching_candidate_duty(identity_db):
    db = identity_db
    db.add(UserRolesModel(user_id=OPS, role_id=ROLE_IDS["finance"]))
    await db.flush()
    document = flow(
        [
            node("start", "START", "开始"),
            approval(
                "review", "审批", {"mode": "ROLE", "role_codes": ["president_office_ops", "finance"]},
                approve_mode="ANY",
            ),
            node("end", "END", "结束"),
        ],
        [edge("e1", "start", "review"), edge("e2", "review", "end")],
    )
    await publish(db, document, "p23_multiple_candidate_duties")
    adapter = IdentityAdapter(biz_id=1018)
    instance = await start_flow(
        db, code="p23_multiple_candidate_duties", adapter=adapter, auth=auth_for(OPS, "president_office_ops"),
        submitter=OPS,
    )
    task = next(task for task in instance.tasks if task.assignee_id == OPS)
    result = await engine_for(auth_for(OPS, "finance"), adapter).act(
        db, task_id=task.id, operator=PersonRef(user_id=OPS), action="approve"
    )
    assert result.status == "approved"


def dept_head_fill_flow():
    return flow(
        [
            node("start", "START", "开始"),
            fill("head_fill", "部门负责人填报", {"mode": "PERIOD_ROLE", "role_codes": ["dept_head"]}),
            node("end", "END", "结束"),
        ],
        [edge("e1", "start", "head_fill"), edge("e2", "head_fill", "end")],
    )


def emt_approval_flow():
    return flow(
        [
            node("start", "START", "开始"),
            approval(
                "emt_review",
                "EMT审批",
                {"mode": "PERIOD_ROLE", "role_codes": ["emt"]},
                approve_mode="SINGLE",
            ),
            node("end", "END", "结束"),
        ],
        [edge("e1", "start", "emt_review"), edge("e2", "emt_review", "end")],
    )


def field_flow(handler: dict, fields: list[str]):
    return flow(
        [
            node("start", "START", "开始"),
            fill("fill", "字段填报", handler, fields=fields),
            node("end", "END", "结束"),
        ],
        [edge("e1", "start", "fill"), edge("e2", "fill", "end")],
    )


def sign_flow():
    return flow(
        [
            node("start", "START", "开始"),
            node(
                "party_a_sign",
                "SIGN",
                "甲方签署",
                handler={"mode": "RELATION", "relation": "contract_party_a"},
                approve_mode="SINGLE",
                operations=["sign", "reject"],
                config={"sign_party": "party_a"},
            ),
            node(
                "party_b_sign",
                "SIGN",
                "乙方签署",
                handler={"mode": "PERIOD_ROLE", "role_codes": ["dept_head"]},
                approve_mode="SINGLE",
                operations=["sign", "reject"],
                config={"sign_party": "party_b"},
            ),
            node("end", "END", "结束"),
        ],
        [
            edge("e1", "start", "party_a_sign"),
            edge("e2", "party_a_sign", "party_b_sign"),
            edge("e3", "party_b_sign", "end"),
        ],
    )


# ====================================================================== #
# 动态人员解析
# ====================================================================== #
async def test_resolver_supports_all_handler_modes(identity_db):
    db = identity_db
    resolver = WorkflowPersonResolver()
    context = context_for(
        business_creator=PersonRef(user_id=COLLAB),
        business_owner=PersonRef(user_id=OPS),
        previous_assignee=PersonRef(user_id=FINANCE),
    )

    async def users(mode: str, **kwargs) -> list[int]:
        return [person.user_id for person in await resolver.resolve(db, rule(mode, **kwargs), context)]

    assert await users("USER", user_ids=[HEAD]) == [HEAD]
    assert await users("ROLE", role_codes=["president_office_ops"]) == [OPS]
    assert await users("DEPT_ROLE", role_codes=["dept_head"]) == [HEAD]
    assert await users("PERIOD_ROLE", role_codes=["dept_head"]) == [HEAD]
    assert await users("PERIOD_ROLE", role_codes=["emt"]) == [EMT]
    assert await users("RELATION", relation="hrbp") == [HRBP]
    assert await users("RELATION", relation="contract_party_a") == [PARTY_A]
    assert await users("RELATION", relation="dept_head") == [HEAD]
    assert await users("SUBMITTER") == [HEAD]
    assert await users("BIZ_CREATOR") == [COLLAB]
    assert await users("BUSINESS_OWNER") == [OPS]
    assert await users("PREVIOUS_ASSIGNEE") == [FINANCE]


async def test_resolver_is_period_scoped(identity_db):
    db = identity_db
    resolver = WorkflowPersonResolver()
    h2 = await resolver.resolve(db, rule("PERIOD_ROLE", role_codes=["dept_head"]), context_for(period_id=2))
    h1 = await resolver.resolve(db, rule("PERIOD_ROLE", role_codes=["dept_head"]), context_for(period_id=1))
    assert [person.user_id for person in h2] == [HEAD]
    assert [person.user_id for person in h1] == [H1_HEAD], "跨周期不得回落到其他周期的责任人"


async def test_resolver_reports_disabled_people_and_invalid_roles(identity_db):
    db = identity_db
    resolver = WorkflowPersonResolver()
    with pytest.raises(CustomException) as stopped:
        await resolver.resolve(db, rule("USER", user_ids=[DISABLED]), context_for())
    assert "已停用" in stopped.value.msg

    role = await db.get(RoleModel, ROLE_IDS["finance"])
    role.status = 1
    await db.flush()
    with pytest.raises(CustomException) as revoked:
        await resolver.resolve(db, rule("ROLE", role_codes=["finance"]), context_for())
    assert "角色已失效" in revoked.value.msg

    with pytest.raises(CustomException) as missing_dept:
        await resolver.resolve(db, rule("PERIOD_ROLE", role_codes=["dept_head"]), context_for(dept_id=None))
    assert "责任部门" in missing_dept.value.msg


async def test_all_thirteen_roles_follow_least_privilege(identity_db):
    """PDF 角色清单全覆盖：12 个业务角色 + 系统管理员逐个校验，默认拒绝。"""
    db = identity_db
    business = [
        ("dept_head", HEAD, 1, {"mode": "PERIOD_ROLE", "role_codes": ["dept_head"]}),
        ("emt", EMT, None, {"mode": "PERIOD_ROLE", "role_codes": ["emt"]}),
        ("coo", COO, None, {"mode": "ROLE", "role_codes": ["coo"]}),
        ("ceo", CEO, None, {"mode": "ROLE", "role_codes": ["ceo"]}),
        ("president_office_ops", OPS, None, {"mode": "ROLE", "role_codes": ["president_office_ops"]}),
        ("data_provider", PROVIDER, None, {"mode": "ROLE", "role_codes": ["data_provider"]}),
        ("hrbp", HRBP, None, {"mode": "RELATION", "relation": "hrbp"}),
        ("contract_party_a", PARTY_A, None, {"mode": "RELATION", "relation": "contract_party_a"}),
        ("index_collab", COLLAB, None, {"mode": "ROLE", "role_codes": ["index_collab"]}),
        ("finance", FINANCE, None, {"mode": "ROLE", "role_codes": ["finance"]}),
        ("strategy_admin", STRATEGY, None, {"mode": "ROLE", "role_codes": ["strategy_admin"]}),
    ]
    for role_code, user_id, dept_id, handler in business:
        node = WorkflowNodeSchema(
            key="approve",
            type="APPROVAL",
            name="审批",
            handler=handler,
            approve_mode="ANY",
            operations=["approve", "reject"],
        )
        checker = WorkflowPermissionChecker(auth_for(user_id, role_code, dept_id))
        assert await checker.check(
            db,
            operator=PersonRef(user_id=user_id),
            node=node,
            action="approve",
            context=context_for(dept_id=1),
        ), f"{role_code} 应能按本角色身份审批"

    # 辅助编辑者：可以保存，不能审批。
    fill_node = WorkflowNodeSchema(
        key="fill",
        type="FILL",
        name="填报",
        handler={"mode": "DEPT_ROLE", "role_codes": ["editor"]},
        fields=["yearTarget"],
        operations=["edit", "submit"],
    )
    editor = WorkflowPermissionChecker(auth_for(EDITOR, "editor", 1))
    assert await editor.check(
        db,
        operator=PersonRef(user_id=EDITOR),
        node=fill_node,
        action="edit",
        context=context_for(variables={"module": "contract", "field_object": "contract_target"}),
    )
    approval_node = WorkflowNodeSchema(
        key="approve",
        type="APPROVAL",
        name="审批",
        handler={"mode": "DEPT_ROLE", "role_codes": ["editor"]},
        approve_mode="ANY",
        operations=["approve", "reject"],
    )
    assert not await editor.check(
        db, operator=PersonRef(user_id=EDITOR), node=approval_node, action="approve", context=context_for()
    )

    # 系统管理员身份不得替任何业务角色审批。
    admin = AuthSchema(
        user=CoreUserSchema(id=OPS, is_superuser=True),
        is_admin=True,
        identity={"kind": "admin", "role_code": "SUPER_ADMIN", "dept_id": None},
    )
    admin_node = WorkflowNodeSchema(
        key="approve",
        type="APPROVAL",
        name="审批",
        handler={"mode": "ROLE", "role_codes": ["president_office_ops"]},
        approve_mode="ANY",
        operations=["approve", "reject"],
    )
    assert not await WorkflowPermissionChecker(admin).check(
        db, operator=PersonRef(user_id=OPS), node=admin_node, action="approve", context=context_for()
    )


# ====================================================================== #
# 生效身份与多部门切换
# ====================================================================== #
async def test_multi_department_head_must_switch_matching_identity(identity_db):
    db = identity_db
    await publish(db, dept_head_fill_flow(), "p23_multi_dept")
    adapter = IdentityAdapter(biz_id=1001, dept_id=1)
    instance = await start_flow(
        db, code="p23_multi_dept", adapter=adapter, auth=auth_for(HEAD, "dept_head", 1), submitter=HEAD
    )
    snapshot = snapshot_of(instance.tasks[0])
    context = context_for(dept_id=1, biz_id=1001)

    other_dept = WorkflowPermissionChecker(auth_for(HEAD, "dept_head", 2))
    assert not await other_dept.check_task(
        db, task=snapshot, operator=PersonRef(user_id=HEAD), action="submit", context=context
    ), "以组乙负责人身份不得处理组甲任务"

    matching = WorkflowPermissionChecker(auth_for(HEAD, "dept_head", 1))
    assert await matching.check_task(
        db, task=snapshot, operator=PersonRef(user_id=HEAD), action="submit", context=context
    )


async def test_role_identity_and_department_identity_cannot_be_merged(identity_db):
    db = identity_db
    await publish(db, emt_approval_flow(), "p23_emt_review")
    adapter = IdentityAdapter(biz_id=1002, dept_id=1)
    instance = await start_flow(
        db, code="p23_emt_review", adapter=adapter, auth=auth_for(OPS, "president_office_ops"), submitter=OPS
    )
    snapshot = snapshot_of(instance.tasks[0])
    context = context_for(submitter_id=OPS, biz_id=1002)

    # 同一人同时是组丙负责人和分管 EMT：用负责人身份不具备 EMT 审批资格。
    as_head = WorkflowPermissionChecker(auth_for(EMT, "dept_head", 3))
    assert not await as_head.check_task(
        db, task=snapshot, operator=PersonRef(user_id=EMT), action="approve", context=context
    )
    as_emt = WorkflowPermissionChecker(auth_for(EMT, "emt"))
    assert await as_emt.check_task(
        db, task=snapshot, operator=PersonRef(user_id=EMT), action="approve", context=context
    )

    aggregate = auth_for(EMT, "emt").model_copy(update={
        "identity": None,
        "role_permissions": {"emt": frozenset(), "dept_head": frozenset()},
    })
    checker = WorkflowPermissionChecker(aggregate)
    assert await checker.check_task(
        db, task=snapshot, operator=PersonRef(user_id=EMT), action="approve", context=context
    )
    emt_node = WorkflowNodeSchema(
        key="emt_review", type="APPROVAL", name="EMT", handler={
            "mode": "PERIOD_ROLE", "role_codes": ["emt"],
        },
        approve_mode="SINGLE", operations=["approve"],
    )
    assert not await checker.check(
        db, operator=PersonRef(user_id=EMT), node=emt_node, action="approve",
        context=context_for(dept_id=3),
    ), "组丙负责人授权不能扩大同一账号的 EMT 审批部门"


async def test_role_revocation_invalidates_existing_task(identity_db):
    db = identity_db
    await publish(db, emt_approval_flow(), "p23_revoke")
    adapter = IdentityAdapter(biz_id=1003, dept_id=1)
    instance = await start_flow(
        db, code="p23_revoke", adapter=adapter, auth=auth_for(OPS, "president_office_ops"), submitter=OPS
    )
    task = instance.tasks[0]
    engine = engine_for(auth_for(EMT, "emt"), adapter)

    # 责任部门授权移除：任务快照仍是本人，但当前周期已无处理资格。
    grant = (
        await db.execute(
            select(PeriodRoleGrantModel).where(
                PeriodRoleGrantModel.period_id == 2,
                PeriodRoleGrantModel.dept_id == 1,
                PeriodRoleGrantModel.role_id == ROLE_IDS["emt"],
            )
        )
    ).scalars().first()
    await db.delete(grant)
    await db.flush()
    assert not await WorkflowPermissionChecker(auth_for(EMT, "emt")).check_task(
        db,
        task=snapshot_of(task),
        operator=PersonRef(user_id=EMT),
        action="approve",
        context=context_for(submitter_id=OPS, biz_id=1003),
    )
    db.add(
        PeriodRoleGrantModel(period_id=2, dept_id=1, role_id=ROLE_IDS["emt"], user_id=EMT)
    )
    await db.flush()

    # 回收角色绑定：任务快照仍是本人，但实时授权已失效。
    binding = (
        await db.execute(
            select(UserRolesModel).where(
                UserRolesModel.user_id == EMT, UserRolesModel.role_id == ROLE_IDS["emt"]
            )
        )
    ).scalars().first()
    await db.delete(binding)
    await db.flush()
    with pytest.raises(CustomException) as denied:
        await engine.act(db, task_id=task.id, operator=PersonRef(user_id=EMT), action="approve")
    assert denied.value.code == RET.FORBIDDEN.code


# ====================================================================== #
# 辅助编辑者 / 字段权限 / 管理员
# ====================================================================== #
async def test_editor_can_only_save_within_grant(identity_db):
    db = identity_db
    await publish(
        db,
        field_flow({"mode": "DEPT_ROLE", "role_codes": ["editor"]}, ["yearTarget"]),
        "p23_editor",
    )
    variables = {"module": "contract", "field_object": "contract_target"}
    adapter = IdentityAdapter(biz_id=1004, dept_id=1, variables=variables)
    instance = await start_flow(
        db, code="p23_editor", adapter=adapter, auth=auth_for(HEAD, "dept_head", 1), submitter=HEAD
    )
    task = instance.tasks[0]
    snapshot = snapshot_of(task)
    editor_engine = engine_for(auth_for(EDITOR, "editor", 1), adapter)
    context = context_for(variables=variables, biz_id=1004)

    assert await WorkflowPermissionChecker(auth_for(EDITOR, "editor", 1)).check_task(
        db, task=snapshot, operator=PersonRef(user_id=EDITOR), action="edit", context=context
    )
    assert await editor_engine.act(db, task_id=task.id, operator=PersonRef(user_id=EDITOR), action="edit")

    # 编辑者没有提交/审批资格。
    checker = WorkflowPermissionChecker(auth_for(EDITOR, "editor", 1))
    assert not await checker.check_task(
        db, task=snapshot, operator=PersonRef(user_id=EDITOR), action="submit", context=context
    )
    assert not await checker.check_instance(
        db, operator=PersonRef(user_id=EDITOR), action="submit", context=context_for(submitter_id=EDITOR)
    )
    with pytest.raises(CustomException) as submit_denied:
        await editor_engine.act(db, task_id=task.id, operator=PersonRef(user_id=EDITOR), action="submit")
    assert submit_denied.value.code == RET.FORBIDDEN.code

    # 撤销授权后连保存也不再允许。
    grant = (
        await db.execute(select(EditorAuthModel).where(EditorAuthModel.user_id == EDITOR))
    ).scalars().first()
    grant.status = 1
    await db.flush()
    assert not await checker.check_task(
        db, task=snapshot, operator=PersonRef(user_id=EDITOR), action="edit", context=context
    )


@pytest.mark.parametrize(("action", "variables"), [("comment", {"module": "contract"}), ("edit", {})])
async def test_editor_requires_a_save_action_with_a_known_module(identity_db, action, variables):
    editor_node = WorkflowNodeSchema(
        key="fill",
        type="FILL",
        name="填报",
        handler={"mode": "DEPT_ROLE", "role_codes": ["editor"]},
        operations=["edit", "comment"],
    )
    assert not await WorkflowPermissionChecker(auth_for(EDITOR, "editor", 1)).check(
        identity_db,
        operator=PersonRef(user_id=EDITOR),
        node=editor_node,
        action=action,
        context=context_for(variables=variables),
    )


async def test_finance_field_permissions_are_enforced(identity_db):
    db = identity_db
    await publish(db, field_flow({"mode": "ROLE", "role_codes": ["finance"]}, ["yearTarget"]), "p23_finance_ok")
    await publish(db, field_flow({"mode": "ROLE", "role_codes": ["finance"]}, ["indexName"]), "p23_finance_denied")
    variables = {"field_object": "contract_target"}
    allowed_adapter = IdentityAdapter(biz_id=1005, dept_id=1, variables=variables)
    allowed = await start_flow(
        db, code="p23_finance_ok", adapter=allowed_adapter, auth=auth_for(OPS, "president_office_ops"), submitter=OPS
    )
    denied_adapter = IdentityAdapter(biz_id=1006, dept_id=1, variables=variables)
    denied = await start_flow(
        db, code="p23_finance_denied", adapter=denied_adapter, auth=auth_for(OPS, "president_office_ops"), submitter=OPS
    )
    checker = WorkflowPermissionChecker(auth_for(FINANCE, "finance"))
    allowed_context = context_for(submitter_id=OPS, variables=variables, biz_id=1005)
    denied_context = context_for(submitter_id=OPS, variables=variables, biz_id=1006)
    assert await checker.check_task(
        db,
        task=snapshot_of(allowed.tasks[0]),
        operator=PersonRef(user_id=FINANCE),
        action="edit",
        context=allowed_context,
    ), "财务可以编辑年度目标值"
    assert not await checker.check_task(
        db,
        task=snapshot_of(denied.tasks[0]),
        operator=PersonRef(user_id=FINANCE),
        action="edit",
        context=denied_context,
    ), "财务不得编辑财务指标以外的定义字段"


async def test_admin_identity_cannot_act_as_business_role(identity_db):
    db = identity_db
    await publish(db, emt_approval_flow(), "p23_admin")
    adapter = IdentityAdapter(biz_id=1007, dept_id=1)
    instance = await start_flow(
        db, code="p23_admin", adapter=adapter, auth=auth_for(OPS, "president_office_ops"), submitter=OPS
    )
    admin = AuthSchema(
        user=CoreUserSchema(id=EMT, is_superuser=True),
        is_admin=True,
        identity={"kind": "admin", "role_code": "SUPER_ADMIN", "dept_id": None},
    )
    checker = WorkflowPermissionChecker(admin)
    assert not await checker.check_task(
        db,
        task=snapshot_of(instance.tasks[0]),
        operator=PersonRef(user_id=EMT),
        action="approve",
        context=context_for(submitter_id=OPS, biz_id=1007),
    )
    assert not await checker.check_instance(
        db, operator=PersonRef(user_id=EMT), action="submit", context=context_for(submitter_id=EMT)
    )


async def test_instance_action_requires_recorded_submitter(identity_db):
    db = identity_db
    await publish(db, dept_head_fill_flow(), "p23_submitter")
    adapter = IdentityAdapter(biz_id=1008, dept_id=1)
    await start_flow(
        db, code="p23_submitter", adapter=adapter, auth=auth_for(HEAD, "dept_head", 1), submitter=HEAD
    )
    other = WorkflowPermissionChecker(auth_for(OPS, "president_office_ops"))
    assert not await other.check_instance(
        db, operator=PersonRef(user_id=OPS), action="submit", context=context_for(submitter_id=HEAD)
    )
    assert await WorkflowPermissionChecker(auth_for(HEAD, "dept_head", 1)).check_instance(
        db, operator=PersonRef(user_id=HEAD), action="submit", context=context_for(submitter_id=HEAD)
    )
    assert not await WorkflowPermissionChecker(auth_for(DISABLED, "president_office_ops")).check_instance(
        db, operator=PersonRef(user_id=DISABLED), action="submit", context=context_for(submitter_id=DISABLED)
    )


# ====================================================================== #
# 签署独立性与失败场景
# ====================================================================== #
async def test_party_a_and_party_b_must_sign_with_their_own_identity(identity_db):
    db = identity_db
    # 同一人同时承担乙方（部门负责人）与甲方：仍必须分别以两个身份各签一次。
    grant = (
        await db.execute(
            select(PeriodRoleGrantModel).where(
                PeriodRoleGrantModel.period_id == 2,
                PeriodRoleGrantModel.dept_id == 1,
                PeriodRoleGrantModel.role_id == ROLE_IDS["contract_party_a"],
            )
        )
    ).scalars().first()
    grant.user_id = HEAD
    db.add(UserRolesModel(user_id=HEAD, role_id=ROLE_IDS["contract_party_a"]))
    await db.flush()

    await publish(db, sign_flow(), "p23_sign")
    adapter = IdentityAdapter(biz_id=1009, dept_id=1)
    instance = await start_flow(
        db, code="p23_sign", adapter=adapter, auth=auth_for(HEAD, "dept_head", 1), submitter=HEAD
    )
    party_a_task = instance.tasks[0]
    assert (party_a_task.snapshot or {}).get("node_key") == "party_a_sign"

    engine_head = engine_for(auth_for(HEAD, "dept_head", 1), adapter)
    with pytest.raises(CustomException) as denied:
        await engine_head.act(db, task_id=party_a_task.id, operator=PersonRef(user_id=HEAD), action="sign")
    assert denied.value.code == RET.FORBIDDEN.code, "乙方身份不能代签甲方"

    engine_party_a = engine_for(auth_for(HEAD, "contract_party_a"), adapter)
    after_party_a = await engine_party_a.act(
        db, task_id=party_a_task.id, operator=PersonRef(user_id=HEAD), action="sign"
    )
    party_b_task = next(
        task for task in after_party_a.tasks if (task.snapshot or {}).get("node_key") == "party_b_sign"
    )
    with pytest.raises(CustomException):
        await engine_party_a.act(db, task_id=party_b_task.id, operator=PersonRef(user_id=HEAD), action="sign")
    await engine_head.act(db, task_id=party_b_task.id, operator=PersonRef(user_id=HEAD), action="sign")

    detail = await engine_head.detail(db, instance.id)
    assert detail.status == "approved"
    assert {task.snapshot.get("node_key") for task in detail.tasks if task.status == "approved"} == {
        "party_a_sign",
        "party_b_sign",
    }


async def test_designated_people_can_sign_any(identity_db):
    db = identity_db
    document = flow(
        [
            node("start", "START", "开始"),
            approval("any", "指定人员或签", {"mode": "USER", "user_ids": [HEAD, EMT]}, approve_mode="ANY"),
            node("end", "END", "结束"),
        ],
        [edge("e1", "start", "any"), edge("e2", "any", "end")],
    )
    await publish(db, document, "p23_any")
    adapter = IdentityAdapter(biz_id=1012, dept_id=1)
    instance = await start_flow(
        db, code="p23_any", adapter=adapter, auth=auth_for(OPS, "president_office_ops"), submitter=OPS
    )
    assert {task.assignee_id for task in instance.tasks} == {HEAD, EMT}
    completed = await engine_for(auth_for(HEAD, "dept_head", 1), adapter).act(
        db, task_id=instance.tasks[0].id, operator=PersonRef(user_id=HEAD), action="approve"
    )
    assert completed.status == "approved"
    assert {task.status for task in completed.tasks} == {"approved", "skipped"}


async def test_single_node_with_multiple_candidates_is_rejected(identity_db):
    db = identity_db
    document = flow(
        [
            node("start", "START", "开始"),
            approval("single", "指定单人", {"mode": "USER", "user_ids": [HEAD, EMT]}, approve_mode="SINGLE"),
            node("end", "END", "结束"),
        ],
        [edge("e1", "start", "single"), edge("e2", "single", "end")],
    )
    await publish(db, document, "p23_single")
    adapter = IdentityAdapter(biz_id=1010, dept_id=1)
    with pytest.raises(CustomException) as multiple:
        await start_flow(
            db, code="p23_single", adapter=adapter, auth=auth_for(OPS, "president_office_ops"), submitter=OPS
        )
    assert "单人节点但解析到多个处理人" in multiple.value.msg


async def test_missing_handler_is_rejected_explicitly(identity_db):
    db = identity_db
    document = flow(
        [
            node("start", "START", "开始"),
            approval("emt_only", "EMT审批", {"mode": "PERIOD_ROLE", "role_codes": ["emt"]}, approve_mode="ANY"),
            node("end", "END", "结束"),
        ],
        [edge("e1", "start", "emt_only"), edge("e2", "emt_only", "end")],
    )
    await publish(db, document, "p23_missing")
    # 组丙已确认映射但没有 EMT 责任授权：不得静默转交管理员或自动通过。
    adapter = IdentityAdapter(biz_id=1011, dept_id=3)
    with pytest.raises(CustomException) as missing:
        await start_flow(
            db, code="p23_missing", adapter=adapter, auth=auth_for(OPS, "president_office_ops"), submitter=OPS
        )
    assert "未解析到处理人" in missing.value.msg
