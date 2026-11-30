"""公共审批 · 业务编排。

职责边界：
- 权限上下文组装（登录人 → 业务角色码 / 管理员标记）；
- 调用 `engine.py` 的流程原语，不做任何业务规则判断；
- 终态回调在事务提交后触发（引擎不碰事务）；
- 提交/通过/驳回写一条业务审计（`biz_audit_log`，与流程推进同一事务）。

节点级处理权由引擎按 `assignee_id / approver_role / admin_bypass` 判定；业务侧数据范围
（例如合约按部门可见）属于各业务模块自己的过滤，不在通用审批里臆测。
"""

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import RET
from app.core.base_schema import AuthSchema
from app.core.exceptions import CustomException
from app.modules.perf.audit.audit_service import record_audit_log
from app.modules.perf.constants import (
    ACTION_APPROVE,
    ACTION_REJECT,
    AUDIT_MODULE_BY_BIZ_TYPE,
    AUDIT_MODULE_SYSTEM,
    AUDIT_TYPE_APPROVE,
    AUDIT_TYPE_REJECT,
    AUDIT_TYPE_SUBMIT,
    ROLE_SYSTEM_ADMIN,
)
from app.modules.system.role.model import RoleModel
from app.modules.system.user.model import UserModel

from . import engine
from .approval_schema import (
    ApprovalActionSchema,
    ApprovalInstanceOutSchema,
    ApprovalInstanceSchema,
    ApprovalLogOutSchema,
    ApprovalNodeOutSchema,
    ApprovalQueryParam,
    ApprovalRejectSchema,
    ApprovalResubmitSchema,
    ApprovalSubmitSchema,
    ApprovalTodoOutSchema,
    ApprovalWithdrawSchema,
)
from .engine import ApprovalNodeSpec, ApprovalOperator
from .model import ApprovalInstanceModel


class ApprovalService:
    """公共审批服务：提交、审批、驳回、重提、撤回、待办、详情。"""

    def __init__(self, auth: AuthSchema, db: AsyncSession) -> None:
        self.auth = auth
        self.db = db

    async def submit(self, data: ApprovalSubmitSchema) -> ApprovalInstanceOutSchema:
        """提交审批：创建实例 + 节点 + 流水（同一事务）。"""
        operator = await self._operator()
        instance = await engine.submit(
            self.db,
            biz_type=data.biz_type,
            biz_id=data.biz_id,
            nodes=[
                ApprovalNodeSpec(
                    node_code=node.node_code,
                    node_name=node.node_name,
                    approver_role=node.approver_role,
                    assignee_id=node.assignee_id,
                    capabilities=node.capabilities,
                )
                for node in data.nodes
            ],
            submitter=operator,
            payload=data.payload,
            payload_patch=data.payload_patch,
            biz_title=data.biz_title,
            resubmit_policy=data.resubmit_policy,
        )
        await self._record_audit(
            instance=instance,
            operator=operator,
            operation_type=AUDIT_TYPE_SUBMIT,
            change_summary=f"提交审批：{instance.biz_title or instance.biz_type + '#' + str(instance.biz_id)}",
        )
        return await self.detail(id=instance.id)

    async def approve(self, data: ApprovalActionSchema) -> ApprovalInstanceOutSchema:
        """通过当前节点。"""
        return await self._act(
            instance_id=data.instance_id, action=ACTION_APPROVE, comment=data.comment, node_seq=data.node_seq
        )

    async def reject(self, data: ApprovalRejectSchema) -> ApprovalInstanceOutSchema:
        """驳回当前节点（流程进入终态）。"""
        return await self._act(
            instance_id=data.instance_id, action=ACTION_REJECT, comment=data.comment, node_seq=data.node_seq
        )

    async def resubmit(self, data: ApprovalResubmitSchema) -> ApprovalInstanceOutSchema:
        """驳回后重新提交（仅 allow 策略可用）。"""
        operator = await self._operator()
        instance = await engine.resubmit(self.db, data.instance_id, operator)
        return await self.detail(id=instance.id)

    async def withdraw(self, data: ApprovalWithdrawSchema) -> ApprovalInstanceOutSchema:
        """撤回审批（仅提交人本人、且流程仍停在第一节点未处理时可用）。"""
        operator = await self._operator()
        instance = await engine.withdraw(self.db, data.instance_id, operator)
        return await self.detail(id=instance.id)

    async def todo(self, search: ApprovalQueryParam | None = None) -> list[ApprovalTodoOutSchema]:
        """当前用户待办：未结束实例的待处理节点。"""
        operator = await self._operator()
        rows = await engine.list_todo(self.db, operator=operator, biz_type=search.biz_type if search else None)
        return [
            ApprovalTodoOutSchema(
                instance=ApprovalInstanceSchema.model_validate(instance),
                node=ApprovalNodeOutSchema.model_validate(node),
            )
            for instance, node in rows
        ]

    async def detail(self, id: int) -> ApprovalInstanceOutSchema:
        """实例详情：实例 + 全部节点 + 全部流水。"""
        instance, nodes, logs = await engine.get_detail(self.db, id)
        result = ApprovalInstanceOutSchema.model_validate(instance)
        result.nodes = [ApprovalNodeOutSchema.model_validate(node) for node in nodes]
        result.logs = [ApprovalLogOutSchema.model_validate(log) for log in logs]
        return result

    async def _act(
        self, *, instance_id: int, action: str, comment: str | None, node_seq: int | None = None
    ) -> ApprovalInstanceOutSchema:
        """通过 / 驳回的共同编排。

        终态回调由引擎在事务提交成功后自动调度（`after_commit` 事件 + 独立会话），
        这里不提交事务：提交后同一会话不可再用，会让后续的详情查询失败。
        """
        operator = await self._operator()
        instance = await engine.act(self.db, instance_id, operator, action, comment, expected_seq=node_seq)
        summary = "审批通过" if action == ACTION_APPROVE else "审批驳回"
        if comment:
            summary = f"{summary}：{comment}"
        await self._record_audit(
            instance=instance,
            operator=operator,
            operation_type=AUDIT_TYPE_APPROVE if action == ACTION_APPROVE else AUDIT_TYPE_REJECT,
            change_summary=f"{summary}（{instance.biz_type}#{instance.biz_id}）",
        )
        return await self.detail(id=instance_id)

    async def _record_audit(
        self,
        *,
        instance: ApprovalInstanceModel,
        operator: ApprovalOperator,
        operation_type: str,
        change_summary: str,
    ) -> None:
        """把审批动作写入业务审计（同一事务，失败则整体回滚）。

        before 快照留空：审批是**流程状态机推进**，不是字段改写；单据字段级 before/after
        由业务模块自己的审计承担，这里记录流程侧结果（状态/节点/轮次），避免同一变更两处重复。
        """
        after: dict[str, Any] = {
            "instance_id": instance.id,
            "status": instance.status,
            "current_seq": instance.current_seq,
            "total_nodes": instance.total_nodes,
            "round": instance.round,
        }
        await record_audit_log(
            self.db,
            operator_id=operator.id,
            operator_name=operator.name,
            operation_module=AUDIT_MODULE_BY_BIZ_TYPE.get(instance.biz_type, AUDIT_MODULE_SYSTEM),
            operation_type=operation_type,
            target_type=instance.biz_type,
            target_id=instance.biz_id,
            target_name=instance.biz_title,
            change_summary=change_summary,
            after_data=after,
        )

    async def _operator(self) -> ApprovalOperator:
        """组装操作人上下文；`system_admin` 与超管都按管理员代行处理（源系统 system_admin 硬放行）。"""
        user = self.auth.user
        if not user or not user.id:
            raise CustomException(msg="未登录", code=RET.UNAUTHORIZED.code)
        role_codes = await self._role_codes(user.id)
        return ApprovalOperator(
            id=user.id,
            name=user.name,
            role_codes=frozenset(role_codes),
            is_admin=bool(user.is_superuser) or ROLE_SYSTEM_ADMIN in role_codes,
        )

    async def _role_codes(self, user_id: int) -> set[str]:
        """当前用户已启用的业务角色码（取自 `sys_user_roles`）。"""
        stmt = select(RoleModel.code).join(RoleModel.users).where(UserModel.id == user_id, RoleModel.status == 0)
        return {str(code) for code in (await self.db.execute(stmt)).scalars().all() if code}
