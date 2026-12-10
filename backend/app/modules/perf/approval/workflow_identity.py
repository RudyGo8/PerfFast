"""P2.3 动态人员解析与实时权限校验。

借鉴（不引入依赖）：
- Flowable `IdentityLink`：任务生成时记录候选人，执行时按当前身份重新确认资格；
- Warm-Flow `PermissionHandler`：办理人权限标识由服务端会话解析，客户端不参与；
- Casbin RBAC-Domain / ABAC：角色必须落在具体部门域内，对象属性（周期、部门、责任人）参与判定。

职责边界：
- `WorkflowPersonResolver` 把结构化处理人规则解析为具体人员。周期人员映射优先；
  未确认映射的周期沿用 P1 全局授予口径（部门负责人画像 + 角色部门授予），
  已确认映射则只认该周期的责任授权，避免跨周期越权。
- `WorkflowPermissionChecker` 只认服务端会话里的生效身份（`AuthSchema.identity`）与
  数据库当前状态。任务快照只决定“任务当初派给谁”，不构成永久授权；处理任务时重新解析
  当前候选人，角色回收、调岗、停用都会立即失效。客户端传入的角色/部门/人员参数一律不采用。

字段权限：节点声明了 `fields` 且业务上下文在 `variables["field_object"]` 中给出字段权限对象时，
复用 P1 `get_field_permissions` 校验当前身份是否可编辑这些字段；业务数据范围与业务状态由
`BusinessAdapter` 在 `validate_action` 中继续校验，两层各自独立、不互相放大。
"""

from __future__ import annotations

from collections.abc import Sequence

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import RET
from app.core.base_schema import AuthSchema
from app.core.exceptions import CustomException
from app.modules.perf.constants import (
    ALL_EDITOR_MODULES,
    LEGACY_MODULE_ALIAS,
    LEVEL_EDIT,
    PERIOD_MAPPED_ROLES,
    ROLE_DEPT_HEAD,
    ROLE_EDITOR,
)
from app.modules.perf.org.field_perm_service import get_field_permissions
from app.modules.perf.org.model import DeptProfileModel, EditorAuthModel, UserRoleDeptModel
from app.modules.perf.org.scope import (
    DEPT_GRANTED_ROLES,
    DEPT_SCOPED_IDENTITY_ROLES,
    IDENTITY_KIND_ADMIN,
    IDENTITY_KIND_DEPT,
    IDENTITY_KIND_ROLE,
    EffectiveIdentity,
    business_roles,
    period_accessible,
    role_dept_grants,
)
from app.modules.perf.org_mapping.model import PeriodOrgMappingModel, PeriodRoleGrantModel
from app.modules.system.role.model import RoleModel
from app.modules.system.user.model import UserModel, UserRolesModel

from .interfaces import PersonRef, TaskSnapshot, WorkflowContext
from .model import ApprovalInstanceModel, ApprovalNodeModel, WorkflowTaskModel
from .workflow_constants import (
    ACTION_CANCEL,
    ACTION_EDIT,
    ACTION_RESUBMIT,
    ACTION_SUBMIT,
    ACTION_WITHDRAW,
    HANDLER_BIZ_CREATOR,
    HANDLER_BUSINESS_OWNER,
    HANDLER_DEPT_ROLE,
    HANDLER_PERIOD_ROLE,
    HANDLER_PREVIOUS_ASSIGNEE,
    HANDLER_RELATION,
    HANDLER_RELATIONS,
    HANDLER_ROLE,
    HANDLER_SUBMITTER,
    HANDLER_USER,
    INSTANCE_PENDING,
    NODE_STATUS_PENDING,
    TASK_PENDING,
)
from .workflow_schema import (
    WorkflowDefinitionDocument,
    WorkflowHandlerRuleSchema,
    WorkflowNodeSchema,
)


class WorkflowPersonResolver:
    """动态处理人解析器（`PersonResolver` 的 P2.3 实现）。"""

    async def resolve(
        self,
        db: AsyncSession,
        rule: WorkflowHandlerRuleSchema,
        context: WorkflowContext,
    ) -> Sequence[PersonRef]:
        mode = rule.mode
        if mode == HANDLER_USER:
            return await self._active_people(db, rule.user_ids)
        if mode == HANDLER_ROLE:
            return await self._by_roles(db, rule.role_codes)
        if mode == HANDLER_DEPT_ROLE:
            return await self._by_dept_roles(db, rule.role_codes, context, period_only=False)
        if mode == HANDLER_PERIOD_ROLE:
            return await self._by_dept_roles(db, rule.role_codes, context, period_only=True)
        if mode == HANDLER_RELATION:
            return await self._by_relation(db, rule.relation or "", context)
        if mode == HANDLER_SUBMITTER:
            return await self._by_context_person(db, context.submitter, "流程发起人")
        if mode == HANDLER_BIZ_CREATOR:
            return await self._by_context_person(db, context.business_creator, "业务创建人")
        if mode == HANDLER_BUSINESS_OWNER:
            return await self._by_context_person(db, context.business_owner, "业务责任人")
        if mode == HANDLER_PREVIOUS_ASSIGNEE:
            return await self._by_context_person(db, context.previous_assignee, "上一节点处理人")
        raise CustomException(msg=f"不支持的处理人解析方式：{mode}", code=RET.PARAMERR.code)

    # ------------------------------------------------------------------ #
    # 基础解析
    # ------------------------------------------------------------------ #
    async def _by_roles(self, db: AsyncSession, role_codes: Sequence[str]) -> list[PersonRef]:
        people: list[PersonRef] = []
        for code in role_codes:
            role = await self._active_role(db, code)
            duty = role.duty_code or role.code
            if duty in PERIOD_MAPPED_ROLES:
                # 分管 EMT / 甲方 / 乙方 / 人力BP 是部门责任，必须绑定实例周期与责任部门。
                raise CustomException(
                    msg=f"角色 {code} 必须按部门/考核周期解析，不能按角色全员解析",
                    code=RET.CONFLICT.code,
                )
            rows = (
                await db.execute(
                    select(UserModel.id, UserModel.name)
                    .join(UserRolesModel, UserRolesModel.user_id == UserModel.id)
                    .where(
                        UserRolesModel.role_id == role.id,
                        UserModel.status == 0,
                        UserModel.is_deleted.is_(False),
                    )
                    .order_by(UserModel.id)
                )
            ).all()
            if not rows:
                raise CustomException(msg=f"角色 {code} 没有启用中的处理人", code=RET.CONFLICT.code)
            people.extend(
                PersonRef(user_id=user_id, name=name, role_code=role.duty_code or role.code)
                for user_id, name in rows
            )
        return people

    async def _by_dept_roles(
        self,
        db: AsyncSession,
        role_codes: Sequence[str],
        context: WorkflowContext,
        *,
        period_only: bool,
    ) -> list[PersonRef]:
        dept_id = context.dept_id
        if dept_id is None:
            raise CustomException(msg="流程实例缺少责任部门，无法解析处理人", code=RET.CONFLICT.code)
        period_id = context.period_id
        if period_only and period_id is None:
            raise CustomException(msg="流程实例缺少考核周期，无法按周期解析处理人", code=RET.CONFLICT.code)
        mapped = await self._mapping_confirmed(db, period_id)

        people: list[PersonRef] = []
        for code in role_codes:
            role = await self._active_role(db, code)
            duty = role.duty_code or role.code
            if duty == ROLE_EDITOR:
                people.extend(await self._editors(db, role.id, dept_id, period_id, context))
                continue
            if duty not in PERIOD_MAPPED_ROLES:
                if period_only:
                    raise CustomException(
                        msg=f"角色 {code} 不在考核周期人员映射范围内，无法按周期解析",
                        code=RET.CONFLICT.code,
                    )
                people.extend(await self._explicit_dept_people(db, role.id, dept_id, duty))
                continue
            if mapped:
                people.extend(await self._period_grant_people(db, period_id, dept_id, duty))
            else:
                people.extend(await self._legacy_dept_people(db, role.id, dept_id, duty))
        return people

    async def _by_relation(self, db: AsyncSession, relation: str, context: WorkflowContext) -> list[PersonRef]:
        if relation not in HANDLER_RELATIONS:
            raise CustomException(msg=f"不支持的人员关系：{relation}", code=RET.PARAMERR.code)
        return await self._by_dept_roles(db, [relation], context, period_only=True)

    async def _by_context_person(
        self, db: AsyncSession, person: PersonRef | None, label: str
    ) -> list[PersonRef]:
        if person is None or person.user_id is None:
            return []
        return await self._active_people(db, [person.user_id], label=label)

    # ------------------------------------------------------------------ #
    # 周期映射与部门授予
    # ------------------------------------------------------------------ #
    async def _active_role(self, db: AsyncSession, code: str) -> RoleModel:
        role = await db.scalar(
            select(RoleModel).where(
                RoleModel.code == code,
                RoleModel.status == 0,
                RoleModel.is_deleted.is_(False),
            )
        )
        if role is None:
            raise CustomException(msg=f"角色已失效或不存在：{code}", code=RET.CONFLICT.code)
        return role

    async def _mapping_confirmed(self, db: AsyncSession, period_id: int | None) -> bool:
        if period_id is None:
            return False
        return (
            await db.scalar(
                select(PeriodOrgMappingModel.period_id)
                .where(PeriodOrgMappingModel.period_id == period_id)
                .limit(1)
            )
        ) is not None

    async def _period_grant_people(
        self, db: AsyncSession, period_id: int, dept_id: int, duty: str
    ) -> list[PersonRef]:
        """已确认映射的周期只认该周期责任授权；授权人为空就是没有处理人，不回落全局授予。"""
        rows = (
            await db.execute(
                select(UserModel.id, UserModel.name, UserModel.status, UserModel.is_deleted)
                .join(PeriodRoleGrantModel, PeriodRoleGrantModel.user_id == UserModel.id)
                .join(
                    UserRolesModel,
                    and_(
                        UserRolesModel.user_id == PeriodRoleGrantModel.user_id,
                        UserRolesModel.role_id == PeriodRoleGrantModel.role_id,
                    ),
                )
                .join(RoleModel, RoleModel.id == PeriodRoleGrantModel.role_id)
                .where(
                    PeriodRoleGrantModel.period_id == period_id,
                    PeriodRoleGrantModel.dept_id == dept_id,
                    RoleModel.duty_code == duty,
                    RoleModel.status == 0,
                    RoleModel.is_deleted.is_(False),
                )
                .order_by(UserModel.id)
            )
        ).all()
        self._reject_stopped(rows, f"考核周期责任人员（{duty}）")
        return [
            PersonRef(user_id=user_id, name=name, role_code=duty, dept_id=dept_id)
            for user_id, name, _, _ in rows
        ]

    async def _legacy_dept_people(
        self, db: AsyncSession, role_id: int, dept_id: int, duty: str
    ) -> list[PersonRef]:
        """未确认映射的周期沿用 P1 全局授予口径：负责人画像 + 角色部门授予。"""
        people: list[PersonRef] = []
        if duty == ROLE_DEPT_HEAD:
            head_id = await db.scalar(
                select(DeptProfileModel.head_id)
                .join(
                    UserRolesModel,
                    and_(
                        UserRolesModel.user_id == DeptProfileModel.head_id,
                        UserRolesModel.role_id == role_id,
                    ),
                )
                .where(
                    DeptProfileModel.dept_id == dept_id,
                    DeptProfileModel.is_deleted.is_(False),
                )
                .limit(1)
            )
            if head_id is not None:
                head = (await self._active_people(db, [head_id], label="部门负责人"))[0]
                people.append(PersonRef(user_id=head.user_id, name=head.name, role_code=duty, dept_id=dept_id))
        people.extend(await self._explicit_dept_people(db, role_id, dept_id, duty))
        return people

    async def _explicit_dept_people(
        self, db: AsyncSession, role_id: int, dept_id: int, duty: str
    ) -> list[PersonRef]:
        rows = (
            await db.execute(
                select(UserModel.id, UserModel.name, UserModel.status, UserModel.is_deleted)
                .join(UserRoleDeptModel, UserRoleDeptModel.user_id == UserModel.id)
                .join(
                    UserRolesModel,
                    and_(
                        UserRolesModel.user_id == UserRoleDeptModel.user_id,
                        UserRolesModel.role_id == UserRoleDeptModel.role_id,
                    ),
                )
                .where(
                    UserRoleDeptModel.role_id == role_id,
                    UserRoleDeptModel.dept_id == dept_id,
                    UserRoleDeptModel.is_deleted.is_(False),
                )
                .order_by(UserModel.id)
            )
        ).all()
        self._reject_stopped(rows, f"部门责任人员（{duty}）")
        return [
            PersonRef(user_id=user_id, name=name, role_code=duty, dept_id=dept_id)
            for user_id, name, _, _ in rows
        ]

    async def _editors(
        self,
        db: AsyncSession,
        role_id: int,
        dept_id: int,
        period_id: int | None,
        context: WorkflowContext,
    ) -> list[PersonRef]:
        stmt = (
            select(UserModel.id, UserModel.name, UserModel.status, UserModel.is_deleted)
            .join(EditorAuthModel, EditorAuthModel.user_id == UserModel.id)
            .join(
                UserRolesModel,
                and_(
                    UserRolesModel.user_id == EditorAuthModel.user_id,
                    UserRolesModel.role_id == role_id,
                ),
            )
            .where(
                EditorAuthModel.dept_id == dept_id,
                EditorAuthModel.status == 0,
                EditorAuthModel.is_deleted.is_(False),
            )
            .order_by(UserModel.id)
        )
        # 周期未指定时周期专属授权不能扩大权限（与 P1 scope 口径一致）。
        stmt = stmt.where(
            EditorAuthModel.period_id.is_(None)
            if period_id is None
            else or_(EditorAuthModel.period_id.is_(None), EditorAuthModel.period_id == period_id)
        )
        module = self.editor_module(context)
        if module is not None:
            stmt = stmt.where(EditorAuthModel.module == module)
        rows = (await db.execute(stmt)).all()
        self._reject_stopped(rows, "辅助编辑者")
        return [
            PersonRef(user_id=user_id, name=name, role_code=ROLE_EDITOR, dept_id=dept_id)
            for user_id, name, _, _ in rows
        ]

    # ------------------------------------------------------------------ #
    # 人员状态
    # ------------------------------------------------------------------ #
    async def _active_people(
        self, db: AsyncSession, user_ids: Sequence[int], *, label: str = "处理人"
    ) -> list[PersonRef]:
        unique = list(dict.fromkeys(user_ids))
        if not unique:
            return []
        rows = (
            await db.execute(
                select(UserModel.id, UserModel.name, UserModel.status, UserModel.is_deleted)
                .where(UserModel.id.in_(unique))
                .order_by(UserModel.id)
            )
        ).all()
        found = {user_id for user_id, _, _, _ in rows}
        missing = sorted(set(unique) - found)
        if missing:
            raise CustomException(msg=f"{label}不存在：{missing}", code=RET.CONFLICT.code)
        self._reject_stopped(rows, label)
        by_id = {user_id: name for user_id, name, _, _ in rows}
        return [PersonRef(user_id=user_id, name=by_id[user_id]) for user_id in unique]

    @staticmethod
    def _reject_stopped(rows: Sequence[tuple], label: str) -> None:
        """授权仍指向停用/删除账号时明确报错，禁止静默跳过转交。"""
        stopped = sorted(name for _, name, status, deleted in rows if status != 0 or deleted)
        if stopped:
            raise CustomException(msg=f"{label}已停用：{', '.join(stopped)}", code=RET.CONFLICT.code)

    @staticmethod
    def editor_module(context: WorkflowContext) -> str | None:
        raw = context.variables.get("module")
        if raw is None:
            return None
        module = LEGACY_MODULE_ALIAS.get(str(raw), str(raw))
        if module not in ALL_EDITOR_MODULES:
            raise CustomException(msg=f"不支持的编制授权模块：{raw}", code=RET.PARAMERR.code)
        return module


class WorkflowPermissionChecker:
    """节点/任务/实例级实时授权（`PermissionChecker` 的 P2.3 实现）。

    必须按请求构造并注入当前会话 `AuthSchema`；`operator` 只用于确认“就是本人”，
    其 `role_code` / `dept_id` 字段不参与判定，一律以会话生效身份和数据库为准。
    """

    def __init__(self, auth: AuthSchema, resolver: WorkflowPersonResolver | None = None) -> None:
        self.auth = auth
        self.resolver = resolver or WorkflowPersonResolver()

    async def active_identity(
        self, db: AsyncSession, *, operator: PersonRef
    ) -> tuple[EffectiveIdentity, str] | None:
        """查询当前仍有效的业务身份与职责，供待办的读取范围筛选。"""
        actor = await self._actor(db, operator)
        return (actor[1], actor[2]) if actor is not None else None

    async def check(
        self,
        db: AsyncSession,
        *,
        operator: PersonRef,
        node: WorkflowNodeSchema,
        action: str,
        context: WorkflowContext,
    ) -> bool:
        if node.handler is None or action not in node.operations:
            return False
        for user, identity, duty in await self._actors(db, operator, context):
            if await self._authorize_node(db, user.id, identity, duty, node, action, context):
                return True
        return False

    async def check_task(
        self,
        db: AsyncSession,
        *,
        task: TaskSnapshot,
        operator: PersonRef,
        action: str,
        context: WorkflowContext,
        replay: bool = False,
    ) -> bool:
        task_row = await db.get(WorkflowTaskModel, task.task_id)
        if (
            task_row is None
            or task_row.is_deleted
            or task_row.round != task.round
            or (not replay and task_row.status != TASK_PENDING)
        ):
            return False
        instance = await db.get(ApprovalInstanceModel, task_row.instance_id)
        if (
            instance is None
            or instance.is_deleted
            or not self._context_matches(instance, context)
            or (not replay and (instance.status != INSTANCE_PENDING or instance.round != task_row.round))
        ):
            return False
        node_row = await db.get(ApprovalNodeModel, task_row.node_id)
        if (
            node_row is None
            or node_row.is_deleted
            or node_row.instance_id != instance.id
            or node_row.round != task_row.round
            or (not replay and node_row.status != NODE_STATUS_PENDING)
        ):
            return False

        document = WorkflowDefinitionDocument.model_validate(instance.definition_snapshot or {})
        node = next((item for item in document.nodes if item.key == node_row.node_key), None)
        if node is None or node.handler is None or action not in node.operations:
            return False
        for user, identity, duty in await self._actors(db, operator, context):
            if task_row.assignee_id is None:
                if task_row.candidate_key != f"role:{duty}":
                    continue
            elif task_row.assignee_id != user.id:
                continue
            if await self._authorize_node(db, user.id, identity, duty, node, action, context):
                return True
        return False

    async def check_instance(
        self,
        db: AsyncSession,
        *,
        operator: PersonRef,
        action: str,
        context: WorkflowContext,
    ) -> bool:
        if action not in {ACTION_SUBMIT, ACTION_RESUBMIT, ACTION_WITHDRAW, ACTION_CANCEL}:
            return False
        for user, identity, duty in await self._actors(db, operator, context):
            if duty != ROLE_EDITOR and context.submitter.user_id == user.id:
                if await self._in_scope(db, identity, duty, context):
                    return True
        return False

    async def _authorize_node(
        self,
        db: AsyncSession,
        user_id: int,
        identity: EffectiveIdentity,
        duty: str,
        node: WorkflowNodeSchema,
        action: str,
        context: WorkflowContext,
    ) -> bool:
        """统一的节点授权条件：身份域 ∩ 当前候选人 ∩ 字段权限 ∩ 编辑者范围。

        明确指派到人的节点以定义里的指派为准：部门范围只约束「按职责领取」的候选人，
        否则高管委这类跨部门指派会因为 EMT 没有该部门授权而永远无人可审。
        """
        if node.handler is None:
            return False
        if node.handler.mode != HANDLER_USER and not await self._in_scope(db, identity, duty, context):
            return False
        target = await self._candidate(db, node.handler, user_id, duty, context)
        if target is None or not self._identity_matches(identity, duty, target, context):
            return False
        if not await self._fields_allowed(db, user_id, duty, node, action, context):
            return False
        return await self._editor_allowed(db, user_id, duty, action, context)

    # ------------------------------------------------------------------ #
    # 生效身份
    # ------------------------------------------------------------------ #
    async def _actors(
        self, db: AsyncSession, operator: PersonRef, context: WorkflowContext
    ) -> list[tuple[UserModel, EffectiveIdentity, str]]:
        if self.auth.identity is not None or self.auth.role_permissions is None:
            actor = await self._actor(db, operator)
            return [actor] if actor else []

        user = await self._active_user(db, operator)
        if user is None:
            return []
        actors = []
        for role in await business_roles(self.auth, db):
            duty = role.duty
            if duty is None:
                continue
            if duty in DEPT_SCOPED_IDENTITY_ROLES:
                if context.dept_id is None:
                    continue
                identity = EffectiveIdentity(IDENTITY_KIND_DEPT, role.code, context.dept_id)
            else:
                identity = EffectiveIdentity(IDENTITY_KIND_ROLE, role.code)
            actors.append((user, identity, duty))
        return actors

    async def _actor(
        self, db: AsyncSession, operator: PersonRef
    ) -> tuple[UserModel, EffectiveIdentity, str] | None:
        """返回 (当前用户, 生效身份, 身份职责)；任何一层不成立都拒绝。"""
        user = await self._active_user(db, operator)
        if user is None:
            return None
        identity = EffectiveIdentity.parse(self.auth.identity)
        if identity is None or identity.kind == IDENTITY_KIND_ADMIN:
            return None
        duty = await db.scalar(
            select(RoleModel.duty_code)
            .join(UserRolesModel, UserRolesModel.role_id == RoleModel.id)
            .where(
                UserRolesModel.user_id == user.id,
                RoleModel.code == identity.role_code,
                RoleModel.status == 0,
                RoleModel.is_deleted.is_(False),
            )
            .limit(1)
        )
        if not duty:
            return None
        expected_kind = IDENTITY_KIND_DEPT if duty in DEPT_SCOPED_IDENTITY_ROLES else IDENTITY_KIND_ROLE
        if identity.kind != expected_kind:
            return None
        return user, identity, duty

    async def _active_user(self, db: AsyncSession, operator: PersonRef) -> UserModel | None:
        if not operator.user_id or not self.auth.user or operator.user_id != self.auth.user.id:
            return None
        return await db.scalar(
            select(UserModel).where(
                UserModel.id == operator.user_id,
                UserModel.status == 0,
                UserModel.is_deleted.is_(False),
            )
        )

    async def _candidate(
        self,
        db: AsyncSession,
        rule: WorkflowHandlerRuleSchema,
        user_id: int,
        duty: str,
        context: WorkflowContext,
    ) -> PersonRef | None:
        """重新解析当前候选人；快照里的人不在候选人中即视为授权已失效。

        同一用户可能同时命中多个候选职责，以当前生效职责为准匹配，而不是取首个。
        """
        for person in await self.resolver.resolve(db, rule, context):
            if person.user_id is None:
                if person.role_code == duty:
                    return person
            elif person.user_id == user_id and (person.role_code is None or person.role_code == duty):
                return person
        return None

    @staticmethod
    def _identity_matches(
        identity: EffectiveIdentity, duty: str, target: PersonRef, context: WorkflowContext
    ) -> bool:
        if target.role_code is not None and target.role_code != duty:
            return False
        if duty in DEPT_SCOPED_IDENTITY_ROLES:
            return identity.kind == IDENTITY_KIND_DEPT and identity.dept_id == context.dept_id
        return identity.kind == IDENTITY_KIND_ROLE

    async def _in_scope(
        self, db: AsyncSession, identity: EffectiveIdentity, duty: str, context: WorkflowContext
    ) -> bool:
        """部门责任身份的部门域必须覆盖实例责任部门；职能角色不额外限制部门。"""
        if duty not in DEPT_GRANTED_ROLES:
            return True
        if context.dept_id is None or context.period_id is None:
            return False
        if not await period_accessible(self.auth, db, context.period_id):
            return False
        if identity.kind == IDENTITY_KIND_DEPT and identity.dept_id != context.dept_id:
            return False
        return context.dept_id in await role_dept_grants(
            self.auth, db, duty, period_id=context.period_id, selected_role_code=identity.role_code
        )

    @staticmethod
    def _context_matches(instance: ApprovalInstanceModel, context: WorkflowContext) -> bool:
        """上下文必须来自已落库实例，防止客户端伪造周期/部门。"""
        if context.biz_type != instance.biz_type or context.biz_id != instance.biz_id:
            return False
        if instance.dept_id is not None and context.dept_id != instance.dept_id:
            return False
        return instance.period_id is None or context.period_id == instance.period_id

    # ------------------------------------------------------------------ #
    # 字段与编辑者
    # ------------------------------------------------------------------ #
    async def _fields_allowed(
        self,
        db: AsyncSession,
        user_id: int,
        duty: str,
        node: WorkflowNodeSchema,
        action: str,
        context: WorkflowContext,
    ) -> bool:
        if action != ACTION_EDIT or not node.fields:
            return True
        object_code = context.variables.get("field_object")
        if not object_code:
            # 未声明字段权限对象的节点由业务适配器按 payload 校验，权限层不擅自扩大。
            return True
        levels = await get_field_permissions(db, str(object_code), user_id, {duty})
        return all(levels.get(field) == LEVEL_EDIT for field in node.fields)

    async def _editor_allowed(
        self,
        db: AsyncSession,
        user_id: int,
        duty: str,
        action: str,
        context: WorkflowContext,
    ) -> bool:
        if duty != ROLE_EDITOR:
            return True
        if action != ACTION_EDIT or context.dept_id is None:
            return False
        module = WorkflowPersonResolver.editor_module(context)
        if module is None:
            return False
        stmt = select(EditorAuthModel.id).where(
            EditorAuthModel.user_id == user_id,
            EditorAuthModel.dept_id == context.dept_id,
            EditorAuthModel.module == module,
            EditorAuthModel.status == 0,
            EditorAuthModel.is_deleted.is_(False),
        )
        stmt = stmt.where(
            EditorAuthModel.period_id.is_(None)
            if context.period_id is None
            else or_(EditorAuthModel.period_id.is_(None), EditorAuthModel.period_id == context.period_id)
        )
        return await db.scalar(stmt.limit(1)) is not None


__all__ = ["WorkflowPermissionChecker", "WorkflowPersonResolver"]
