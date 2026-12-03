"""P2.1 公共工作流接口契约。

本文件只声明接口，不提供实现；P2.2 的运行时与业务适配器按这些协议接入：
- `WorkflowEngine`：流程实例的启动与推进；
- `PersonResolver`：把结构化处理人规则解析为用户/角色（复用 P1 周期映射与部门责任）；
- `PermissionChecker`：节点级操作权限校验（复用 Active Identity）；
- `BusinessAdapter`：业务校验、快照与终态副作用。

这些接口不在 P2.1 注册或调用，避免提前实现运行引擎。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, ClassVar, Protocol

from sqlalchemy.ext.asyncio import AsyncSession

from .workflow_schema import WorkflowDefinitionDocument, WorkflowHandlerRuleSchema, WorkflowNodeSchema


@dataclass(frozen=True, slots=True)
class PersonRef:
    """人员引用：可以是具体用户，也可以是待解析的角色/关系。"""

    user_id: int | None = None
    name: str | None = None
    role_code: str | None = None
    dept_id: int | None = None


@dataclass(frozen=True, slots=True)
class WorkflowContext:
    """一次流程实例的业务上下文。"""

    biz_type: str
    biz_id: int
    biz_title: str | None = None
    period_id: int | None = None
    dept_id: int | None = None
    submitter: PersonRef = field(default_factory=PersonRef)
    variables: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class TaskSnapshot:
    """任务生成时的处理人快照，落 `biz_workflow_task`。"""

    task_id: int
    node_key: str
    candidate_key: str
    assignee_id: int | None
    assignee_name: str | None
    assignee_role: str | None
    round: int


class PersonResolver(Protocol):
    """动态处理人解析器。

    实现方按 `WorkflowHandlerRuleSchema` 的 mode 解析：
    `USER` 直接取用户；`ROLE` 取角色全员；`DEPT_ROLE` 按实例责任部门；
    `PERIOD_ROLE` / `RELATION` 走当前考核周期人员映射（P1 `org_mapping`）；
    `SUBMITTER` 取提交人。解析结果写入任务快照，后续人员变动不影响已生成任务。
    """

    async def resolve(
        self,
        db: AsyncSession,
        rule: WorkflowHandlerRuleSchema,
        context: WorkflowContext,
    ) -> Sequence[PersonRef]: ...


class PermissionChecker(Protocol):
    """节点操作权限校验器。

    仅判断当前生效身份（Active Identity）是否可执行 `action`；不负责数据范围查询，
    数据范围仍由业务模块按 P1 的 `scope.py` 过滤。
    """

    async def check(
        self,
        db: AsyncSession,
        *,
        operator: PersonRef,
        node: WorkflowNodeSchema,
        action: str,
        context: WorkflowContext,
    ) -> bool: ...


class BusinessAdapter(Protocol):
    """业务适配器：流程只负责结构与状态，业务规则由各模块实现。"""

    biz_type: ClassVar[str]

    async def validate_submit(self, db: AsyncSession, context: WorkflowContext) -> None:
        """启动前校验业务单据（状态、数据完整性）。"""
        ...

    async def snapshot(self, db: AsyncSession, context: WorkflowContext) -> dict[str, Any]:
        """生成实例启动时的业务快照，写入 `payload_snapshot`。"""
        ...

    async def on_node_enter(
        self, db: AsyncSession, context: WorkflowContext, node: WorkflowNodeSchema
    ) -> None:
        """节点激活时的业务副作用（如解锁字段）。"""
        ...

    async def on_node_complete(
        self, db: AsyncSession, context: WorkflowContext, node: WorkflowNodeSchema
    ) -> None:
        """节点完成时的业务副作用（如写入初审调整）。"""
        ...

    async def on_terminal(self, db: AsyncSession, context: WorkflowContext, status: str) -> None:
        """实例终态的业务副作用（签约沉淀、指标库落库等）。"""
        ...


class WorkflowEngine(Protocol):
    """工作流引擎接口（P2.2 实现）。"""

    async def start(
        self,
        db: AsyncSession,
        *,
        definition_code: str,
        context: WorkflowContext,
        variables: Mapping[str, Any] | None = None,
    ) -> Any:
        """按已启用定义的最新发布版本启动实例。"""
        ...

    async def act(
        self,
        db: AsyncSession,
        *,
        task_id: int,
        operator: PersonRef,
        action: str,
        comment: str | None = None,
        payload: Mapping[str, Any] | None = None,
        idempotency_key: str | None = None,
    ) -> Any:
        """处理任务；幂等键用于网络重试，任务状态与乐观锁兜底并发。"""
        ...

    async def withdraw(self, db: AsyncSession, *, instance_id: int, operator: PersonRef) -> Any:
        """提交人撤回尚未推进的实例。"""
        ...

    async def terminate(
        self, db: AsyncSession, *, instance_id: int, operator: PersonRef, reason: str
    ) -> Any:
        """管理员/业务方强制终止。"""
        ...

    async def list_todo(
        self, db: AsyncSession, *, operator: PersonRef, biz_type: str | None = None
    ) -> Sequence[TaskSnapshot]:
        """当前用户待办。"""
        ...

    async def get_definition(self, db: AsyncSession, definition_code: str) -> WorkflowDefinitionDocument | None:
        """读取当前启用版本的不可变定义文档。"""
        ...


__all__ = [
    "BusinessAdapter",
    "PermissionChecker",
    "PersonRef",
    "PersonResolver",
    "TaskSnapshot",
    "WorkflowContext",
    "WorkflowEngine",
]
