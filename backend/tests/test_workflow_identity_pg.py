"""P2.3 PostgreSQL 集成：真实数据库下的周期责任、多部门身份切换、角色回收与独立签署。

运行方式：
    AI_INTEGRATION_PG=1 DATABASE_NAME=perf_fast_p2_test \
        uv run python -m pytest tests/test_workflow_identity_pg.py -q
"""

from __future__ import annotations

import os
import uuid
from dataclasses import dataclass, field

import pytest
import pytest_asyncio
from sqlalchemy import delete, select

from app.common.enums import RET
from app.core.database import async_db_session
from app.core.exceptions import CustomException
from app.modules.perf.approval.interfaces import PersonRef
from app.modules.perf.approval.model import (
    ApprovalInstanceModel,
    ApprovalLogModel,
    ApprovalNodeModel,
    WorkflowDefinitionModel,
    WorkflowOutboxModel,
    WorkflowTaskModel,
    WorkflowVersionModel,
)
from app.modules.perf.approval.workflow_identity import (
    WorkflowPermissionChecker,
    WorkflowPersonResolver,
)
from app.modules.perf.approval.workflow_schema import WorkflowHandlerRuleSchema
from app.modules.perf.org.model import DeptProfileModel, EditorAuthModel
from app.modules.perf.org_mapping.model import PeriodOrgMappingModel, PeriodRoleGrantModel
from app.modules.perf.period.model import PeriodModel
from app.modules.system.dept.model import DeptModel
from app.modules.system.role.model import RoleModel
from app.modules.system.user.model import UserModel, UserRolesModel
from tests.test_workflow_identity import (
    IdentityAdapter,
    auth_for,
    context_for,
    dept_head_fill_flow,
    emt_approval_flow,
    engine_for,
    publish,
    sign_flow,
    snapshot_of,
    start_flow,
)

pytestmark = [
    pytest.mark.asyncio(loop_scope="session"),
    pytest.mark.skipif(
        os.getenv("AI_INTEGRATION_PG") != "1",
        reason="需要真实 PostgreSQL：设置 AI_INTEGRATION_PG=1 后运行",
    ),
]

BUSINESS_ROLES = (
    "dept_head",
    "editor",
    "emt",
    "coo",
    "ceo",
    "president_office_ops",
    "data_provider",
    "hrbp",
    "contract_party_a",
    "index_collab",
    "finance",
    "strategy_admin",
)


@dataclass
class PgData:
    suffix: str
    dept_ids: tuple[int, int]
    period_a: int
    period_b: int
    roles: dict[str, int]
    users: dict[str, int]
    created_roles: list[int] = field(default_factory=list)

    @property
    def definition_code(self) -> str:
        return f"p23pg_{self.suffix}"


@pytest_asyncio.fixture(scope="module", loop_scope="session")
async def pg():
    suffix = uuid.uuid4().hex[:8]
    data = PgData(suffix=suffix, dept_ids=(0, 0), period_a=0, period_b=0, roles={}, users={})
    async with async_db_session() as db, db.begin():
        depts = [DeptModel(name=f"P23集成甲-{suffix}", code=f"p23pg-d1-{suffix}"), DeptModel(name=f"P23集成乙-{suffix}", code=f"p23pg-d2-{suffix}")]
        db.add_all(depts)
        await db.flush()
        data.dept_ids = (depts[0].id, depts[1].id)

        periods = [
            PeriodModel(name=f"P23周期A-{suffix}", period_code=f"P23A{suffix}"),
            PeriodModel(name=f"P23周期B-{suffix}", period_code=f"P23B{suffix}"),
        ]
        db.add_all(periods)
        await db.flush()
        data.period_a, data.period_b = periods[0].id, periods[1].id

        for code in (*BUSINESS_ROLES, "SUPER_ADMIN"):
            role = await db.scalar(select(RoleModel).where(RoleModel.code == code))
            if role is None:
                role = RoleModel(
                    name=f"P23-{code}",
                    code=code,
                    duty_code=None if code == "SUPER_ADMIN" else code,
                )
                db.add(role)
                await db.flush()
                data.created_roles.append(role.id)
            data.roles[code] = role.id

        for index, code in enumerate(BUSINESS_ROLES, start=1):
            user = UserModel(
                name=f"P23-{code}",
                username=f"p23pg_{suffix}_{index}",
                password="unused",
            )
            db.add(user)
            await db.flush()
            data.users[code] = user.id
            db.add(UserRolesModel(user_id=user.id, role_id=data.roles[code]))
        # 周期 B 的责任人由另一名实际持有 dept_head 角色的用户承担，验证跨周期隔离。
        db.add(UserRolesModel(user_id=data.users["data_provider"], role_id=data.roles["dept_head"]))
        admin = UserModel(
            name="P23-管理员",
            username=f"p23pg_{suffix}_admin",
            password="unused",
            is_superuser=True,
        )
        db.add(admin)
        await db.flush()
        data.users["SUPER_ADMIN"] = admin.id

        db.add_all(
            [
                DeptProfileModel(dept_id=data.dept_ids[0], head_id=data.users["dept_head"]),
                DeptProfileModel(dept_id=data.dept_ids[1], head_id=data.users["dept_head"]),
                EditorAuthModel(
                    dept_id=data.dept_ids[0],
                    user_id=data.users["editor"],
                    module="contract",
                    period_id=None,
                    status=0,
                ),
            ]
        )
        db.add_all(
            [
                PeriodOrgMappingModel(period_id=data.period_a, row_number=1, dept_id=data.dept_ids[0], source={}),
                PeriodOrgMappingModel(period_id=data.period_a, row_number=2, dept_id=data.dept_ids[1], source={}),
                PeriodOrgMappingModel(period_id=data.period_b, row_number=1, dept_id=data.dept_ids[0], source={}),
            ]
        )
        await db.flush()

        grants = []
        for period_id, dept_id, head_code in (
            (data.period_a, data.dept_ids[0], "dept_head"),
            (data.period_a, data.dept_ids[1], "dept_head"),
            (data.period_b, data.dept_ids[0], "data_provider"),
        ):
            for role_code, user_code in (
                ("dept_head", head_code),
                ("emt", "emt"),
                ("hrbp", "hrbp"),
                ("contract_party_a", "contract_party_a"),
            ):
                grants.append(
                    PeriodRoleGrantModel(
                        period_id=period_id,
                        dept_id=dept_id,
                        role_id=data.roles[role_code],
                        user_id=data.users[user_code],
                    )
                )
        db.add_all(grants)
        await db.flush()

    try:
        yield data
    finally:
        async with async_db_session() as db, db.begin():
            own_instances = []
            definitions = (
                await db.execute(
                    select(WorkflowDefinitionModel.id).where(
                        WorkflowDefinitionModel.code.like(f"p23_{suffix}%")
                    )
                )
            ).scalars().all()
            if definitions:
                own_instances = (
                    await db.execute(
                        select(ApprovalInstanceModel.id).where(
                            ApprovalInstanceModel.definition_id.in_(definitions)
                        )
                    )
                ).scalars().all()
            if own_instances:
                await db.execute(
                    delete(WorkflowOutboxModel).where(
                        WorkflowOutboxModel.aggregate_id.in_([str(item) for item in own_instances])
                    )
                )
                await db.execute(delete(ApprovalLogModel).where(ApprovalLogModel.instance_id.in_(own_instances)))
                await db.execute(delete(WorkflowTaskModel).where(WorkflowTaskModel.instance_id.in_(own_instances)))
                await db.execute(delete(ApprovalNodeModel).where(ApprovalNodeModel.instance_id.in_(own_instances)))
                await db.execute(delete(ApprovalInstanceModel).where(ApprovalInstanceModel.id.in_(own_instances)))
            if definitions:
                await db.execute(delete(WorkflowVersionModel).where(WorkflowVersionModel.definition_id.in_(definitions)))
                await db.execute(delete(WorkflowDefinitionModel).where(WorkflowDefinitionModel.id.in_(definitions)))

            await db.execute(
                delete(PeriodRoleGrantModel).where(
                    PeriodRoleGrantModel.period_id.in_((data.period_a, data.period_b))
                )
            )
            await db.execute(
                delete(PeriodOrgMappingModel).where(
                    PeriodOrgMappingModel.period_id.in_((data.period_a, data.period_b))
                )
            )
            await db.execute(delete(EditorAuthModel).where(EditorAuthModel.dept_id.in_(data.dept_ids)))
            await db.execute(delete(DeptProfileModel).where(DeptProfileModel.dept_id.in_(data.dept_ids)))
            user_ids = list(data.users.values())
            await db.execute(delete(UserRolesModel).where(UserRolesModel.user_id.in_(user_ids)))
            await db.execute(delete(UserModel).where(UserModel.id.in_(user_ids)))
            if data.created_roles:
                await db.execute(delete(RoleModel).where(RoleModel.id.in_(data.created_roles)))
            await db.execute(delete(DeptModel).where(DeptModel.id.in_(data.dept_ids)))
            await db.execute(delete(PeriodModel).where(PeriodModel.id.in_((data.period_a, data.period_b))))


async def test_period_roles_resolve_from_real_grants(pg: PgData):
    async with async_db_session() as db:
        resolver = WorkflowPersonResolver()
        dept_id = pg.dept_ids[0]
        context = context_for(dept_id=dept_id, period_id=pg.period_a, submitter_id=pg.users["dept_head"])

        async def users(mode: str, **kwargs) -> list[int]:
            return [
                person.user_id
                for person in await resolver.resolve(db, WorkflowHandlerRuleSchema(mode=mode, **kwargs), context)
            ]

        assert await users("USER", user_ids=[pg.users["dept_head"]]) == [pg.users["dept_head"]]
        assert await users("ROLE", role_codes=["finance"]) == [pg.users["finance"]]
        assert await users("PERIOD_ROLE", role_codes=["dept_head"]) == [pg.users["dept_head"]]
        assert await users("PERIOD_ROLE", role_codes=["emt"]) == [pg.users["emt"]]
        assert await users("DEPT_ROLE", role_codes=["editor"]) == [pg.users["editor"]]
        assert await users("RELATION", relation="hrbp") == [pg.users["hrbp"]]
        assert await users("RELATION", relation="contract_party_a") == [pg.users["contract_party_a"]]

        h1_context = context_for(dept_id=dept_id, period_id=pg.period_b, submitter_id=pg.users["dept_head"])
        h1 = await resolver.resolve(
            db, WorkflowHandlerRuleSchema(mode="PERIOD_ROLE", role_codes=["dept_head"]), h1_context
        )
        assert [person.user_id for person in h1] == [pg.users["data_provider"]], "26H1 必须使用本周期责任人"


async def test_multi_department_switch_and_live_role_revocation(pg: PgData):
    dept_a, dept_b = pg.dept_ids
    head = pg.users["dept_head"]
    async with async_db_session() as db, db.begin():
        adapter = IdentityAdapter(biz_id=9001, dept_id=dept_a, period_id=pg.period_a)
        await publish(db, dept_head_fill_flow(), f"p23_{pg.suffix}_dept")
        instance = await start_flow(
            db, code=f"p23_{pg.suffix}_dept", adapter=adapter,
            auth=auth_for(head, "dept_head", dept_a), submitter=head,
        )
        snapshot = snapshot_of(instance.tasks[0])
        assert not await WorkflowPermissionChecker(auth_for(head, "dept_head", dept_b)).check_task(
            db, task=snapshot, operator=PersonRef(user_id=head), action="submit",
            context=context_for(dept_id=dept_a, period_id=pg.period_a, biz_id=9001),
        )
        assert await WorkflowPermissionChecker(auth_for(head, "dept_head", dept_a)).check_task(
            db, task=snapshot, operator=PersonRef(user_id=head), action="submit",
            context=context_for(dept_id=dept_a, period_id=pg.period_a, biz_id=9001),
        )

        emt_adapter = IdentityAdapter(biz_id=9002, dept_id=dept_a, period_id=pg.period_a)
        await publish(db, emt_approval_flow(), f"p23_{pg.suffix}_emt")
        emt_instance = await start_flow(
            db, code=f"p23_{pg.suffix}_emt", adapter=emt_adapter,
            auth=auth_for(pg.users["president_office_ops"], "president_office_ops"),
            submitter=pg.users["president_office_ops"],
        )
        emt_task = emt_instance.tasks[0]
        engine = engine_for(auth_for(pg.users["emt"], "emt"), emt_adapter)
        assert await engine.act(db, task_id=emt_task.id, operator=PersonRef(user_id=pg.users["emt"]), action="approve") is not None

        second_adapter = IdentityAdapter(biz_id=9003, dept_id=dept_a, period_id=pg.period_a)
        second = await start_flow(
            db, code=f"p23_{pg.suffix}_emt", adapter=second_adapter,
            auth=auth_for(pg.users["president_office_ops"], "president_office_ops"),
            submitter=pg.users["president_office_ops"],
        )
        grant = (
            await db.execute(
                select(PeriodRoleGrantModel).where(
                    PeriodRoleGrantModel.period_id == pg.period_a,
                    PeriodRoleGrantModel.dept_id == dept_a,
                    PeriodRoleGrantModel.role_id == pg.roles["emt"],
                )
            )
        ).scalars().first()
        await db.delete(grant)
        await db.flush()
        with pytest.raises(CustomException) as denied:
            await engine_for(auth_for(pg.users["emt"], "emt"), second_adapter).act(
                db, task_id=second.tasks[0].id, operator=PersonRef(user_id=pg.users["emt"]), action="approve"
            )
        assert denied.value.code == RET.FORBIDDEN.code
        db.add(
            PeriodRoleGrantModel(
                period_id=pg.period_a,
                dept_id=dept_a,
                role_id=pg.roles["emt"],
                user_id=pg.users["emt"],
            )
        )
        await db.flush()


async def test_signing_parties_are_independent_on_postgres(pg: PgData):
    dept_id = pg.dept_ids[1]
    head = pg.users["dept_head"]
    async with async_db_session() as db, db.begin():
        grant = (
            await db.execute(
                select(PeriodRoleGrantModel).where(
                    PeriodRoleGrantModel.period_id == pg.period_a,
                    PeriodRoleGrantModel.dept_id == dept_id,
                    PeriodRoleGrantModel.role_id == pg.roles["contract_party_a"],
                )
            )
        ).scalars().first()
        grant.user_id = head
        db.add(UserRolesModel(user_id=head, role_id=pg.roles["contract_party_a"]))
        await db.flush()

        adapter = IdentityAdapter(biz_id=9004, dept_id=dept_id, period_id=pg.period_a)
        await publish(db, sign_flow(), f"p23_{pg.suffix}_sign")
        instance = await start_flow(
            db, code=f"p23_{pg.suffix}_sign", adapter=adapter,
            auth=auth_for(head, "dept_head", dept_id), submitter=head,
        )
        party_a = instance.tasks[0]
        assert (party_a.snapshot or {}).get("node_key") == "party_a_sign"

        with pytest.raises(CustomException):
            await engine_for(auth_for(head, "dept_head", dept_id), adapter).act(
                db, task_id=party_a.id, operator=PersonRef(user_id=head), action="sign"
            )
        engine_a = engine_for(auth_for(head, "contract_party_a"), adapter)
        after_a = await engine_a.act(db, task_id=party_a.id, operator=PersonRef(user_id=head), action="sign")
        party_b = next(
            task for task in after_a.tasks if (task.snapshot or {}).get("node_key") == "party_b_sign"
        )
        await engine_for(auth_for(head, "dept_head", dept_id), adapter).act(
            db, task_id=party_b.id, operator=PersonRef(user_id=head), action="sign"
        )
        detail = await engine_for(auth_for(head, "dept_head", dept_id), adapter).detail(db, instance.id)
        assert detail.status == "approved"
        assert {task.snapshot.get("node_key") for task in detail.tasks if task.status == "approved"} == {
            "party_a_sign",
            "party_b_sign",
        }
