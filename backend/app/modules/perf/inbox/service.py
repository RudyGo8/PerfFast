"""P2.5 统一审批与待办中心 · 查询服务。

查询口径（与 Flowable TaskQuery / Camunda Task REST 一致的最小集合）：
- 我的待办：当前轮次、状态为待处理，处理人是本人或命中本人角色；
- 我的已办：本人作为操作人留下审批记录（含驳回）；
- 我发起的：本人提交的业务单据/流程实例；
- 抄送我的：P2.2 Outbox `workflow.cc.sent` 事件中的收件人。

分页与计数使用**同一个 UNION 子查询**，因此列表与数量天然同口径；
每页固定查询次数：列表 + 计数 + 周期/部门/提交人名称批量回填，不随页大小增长。
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import Integer, Row, func, literal, select, union, union_all, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql import Select
from sqlalchemy.sql.selectable import Subquery

from app.common.enums import RET
from app.core.base_schema import AuthSchema, PageResultSchema
from app.core.exceptions import CustomException
from app.modules.perf.approval.interfaces import PersonRef
from app.modules.perf.approval.model import (
    ApprovalInstanceModel,
    ApprovalNodeModel,
    WorkflowNotificationModel,
    WorkflowOutboxModel,
    WorkflowTaskModel,
)
from app.modules.perf.approval.workflow_constants import (
    EVENT_CONTRACT_EVALUATION_LAUNCHED,
    EVENT_CONTRACT_PARTY_A_SIGN_REQUESTED,
    EVENT_CONTRACT_PARTY_B_SIGN_REQUESTED,
    EVENT_CONTRACT_SECTION_SUBMITTED,
    EVENT_TASK_CREATED,
    INSTANCE_PENDING,
    NODE_APPROVAL,
    NODE_STATUS_PENDING,
    TASK_PENDING,
)
from app.modules.perf.approval.workflow_identity import WorkflowPermissionChecker
from app.modules.perf.constants import ROLE_CONTRACT_PARTY_A, ROLE_DEPT_HEAD
from app.modules.perf.contract.contract_service import EDITABLE_STATUSES, SIGN_INITIATED, SIGN_PARTY_B
from app.modules.perf.contract.model import ContractModel
from app.modules.perf.org.identity_service import IdentityService
from app.modules.perf.org.scope import get_user_role_codes
from app.modules.perf.period.model import PeriodModel
from app.modules.system.dept.model import DeptModel
from app.modules.system.user.model import UserModel

from .constants import INBOX_KINDS, KIND_CC, KIND_DONE, KIND_INITIATED, KIND_TODO, PERM_INBOX_QUERY
from .schema import (
    InboxApprovalNotificationSchema,
    InboxApprovalNotificationsSchema,
    InboxCountSchema,
    InboxDeptOptionSchema,
    InboxDetailSchema,
    InboxFlowMetaSchema,
    InboxItemSchema,
    InboxKindOptionSchema,
    InboxMetaSchema,
    InboxQueryParam,
    InboxStatusOptionSchema,
)
from .sources import (
    BUSINESS_SOURCES,
    ENGINE_SOURCE,
    ENGINE_STATUS_META,
    InboxContext,
    get_business_source,
)

KIND_LABELS = {
    KIND_TODO: "我的待办",
    KIND_DONE: "我的已办",
    KIND_INITIATED: "我发起的",
    KIND_CC: "抄送我的",
}


class InboxService:
    """统一任务查询、流程详情与工作台待办数量。"""

    def __init__(
        self, auth: AuthSchema, db: AsyncSession, *,
        role_codes: set[str] | None = None, across_identities: bool = False,
    ) -> None:
        self.auth = auth
        self.db = db
        self._role_codes = role_codes
        self._ctx: InboxContext | None = None
        self._across_identities = across_identities
        self._inbox_contexts: list[InboxContext] | None = None

    # ------------------------------------------------------------------ #
    # 查询
    # ------------------------------------------------------------------ #
    async def page(
        self,
        kind: str,
        *,
        page_no: int = 1,
        page_size: int = 20,
        search: InboxQueryParam | None = None,
    ) -> PageResultSchema[InboxItemSchema]:
        """按分类分页；`kind` 必须是 `INBOX_KINDS` 之一。"""
        self._ensure_kind(kind)
        search = search or InboxQueryParam()
        ctx = await self._context()
        union_subq = await self._visible_rows(kind, biz_type=search.flow_type)
        conditions = self._conditions(union_subq, search)
        total = (
            await self.db.execute(select(func.count()).select_from(union_subq).where(*conditions))
        ).scalar() or 0
        stmt = (
            select(union_subq)
            .where(*conditions)
            .order_by(
                union_subq.c.sort_time.is_(None).asc(),
                union_subq.c.sort_time.desc(),
                union_subq.c.biz_id.desc(),
                union_subq.c.biz_type.asc(),
                union_subq.c.instance_id.desc(),
                union_subq.c.task_id.desc(),
                union_subq.c.outbox_id.desc(),
            )
            .offset((page_no - 1) * page_size)
            .limit(page_size)
        )
        rows = (await self.db.execute(stmt)).all()
        items = [self._to_item(row) for row in rows]
        await self._decorate(ctx, items)
        return PageResultSchema[InboxItemSchema](
            page_no=page_no,
            page_size=page_size,
            total=total,
            has_next=page_no * page_size < total,
            items=items,
        )

    async def count_approval_todo(self) -> int:
        """审批引擎中分配给我、尚未处理的数量；与待办列表使用同一来源与权限口径。

        工作台的「待我审批」只统计审批引擎（线性节点 + 运行任务），业务表投影的
        待办（如待签署、待确认）计入「我的待办」但不计入审批。
        """
        ctx = await self._context()
        selects = await ENGINE_SOURCE.selects(ctx, KIND_TODO)
        if not selects:
            return 0
        union_subq = union_all(*selects).subquery()
        return int(await self.db.scalar(select(func.count()).select_from(union_subq)) or 0)

    async def counts(self) -> InboxCountSchema:
        """四类数量；与各自列表使用同一查询构造。"""
        result = InboxCountSchema()
        for kind in INBOX_KINDS:
            union_subq = await self._visible_rows(kind)
            setattr(result, kind, await self.db.scalar(select(func.count()).select_from(union_subq)) or 0)
        return result

    async def dept_options(self, kind: str) -> list[InboxDeptOptionSchema]:
        """只返回当前身份在该分类可见的流程责任部门。"""
        self._ensure_kind(kind)
        visible = await self._visible_rows(kind)
        rows = await self.db.execute(
            select(DeptModel.id, DeptModel.name)
            .join(visible, visible.c.dept_id == DeptModel.id)
            .distinct()
            .order_by(DeptModel.name, DeptModel.id)
        )
        return [InboxDeptOptionSchema(id=row.id, name=row.name) for row in rows]

    async def approval_notifications(self) -> InboxApprovalNotificationsSchema:
        """当前账号收到、尚未读取且仍待处理的审批或签署任务。"""
        notice = WorkflowNotificationModel
        event = WorkflowOutboxModel
        task = WorkflowTaskModel
        node = ApprovalNodeModel
        instance = ApprovalInstanceModel
        unread = (
            select(notice.outbox_id.label("id"), notice.created_at, event.event_type, event.payload)
            .join(event, event.id == notice.outbox_id)
            .where(notice.recipient_id == self.auth.user.id, notice.read_at.is_(None))
            .cte("unread_workflow_notification")
        )
        approvals = (
            select(
                unread.c.id, unread.c.created_at, instance.biz_type,
                instance.biz_id, instance.id.label("instance_id"), task.id.label("task_id"),
                task.assignee_role.label("role_code"),
                func.coalesce(instance.biz_title, node.node_name, node.node_code).label("title"),
                func.coalesce(node.node_name, node.node_code).label("node_name"),
                instance.dept_id.label("dept_id"), instance.period_id.label("period_id"),
            )
            .select_from(unread)
            .join(task, task.id == unread.c.payload["task_id"].as_integer())
            .join(node, node.id == task.node_id)
            .join(instance, instance.id == task.instance_id)
            .where(
                unread.c.event_type == EVENT_TASK_CREATED,
                task.assignee_id == self.auth.user.id,
                task.status == TASK_PENDING,
                task.round == instance.round,
                task.is_deleted.is_(False),
                node.node_type == NODE_APPROVAL,
                node.status == NODE_STATUS_PENDING,
                node.is_deleted.is_(False),
                instance.status == INSTANCE_PENDING,
                instance.is_deleted.is_(False),
            )
        )
        contract = ContractModel
        signatures_b = (
            select(
                unread.c.id, unread.c.created_at, literal("contract_sign").label("biz_type"),
                contract.id.label("biz_id"), literal(None, Integer()).label("instance_id"),
                literal(None, Integer()).label("task_id"),
                literal(ROLE_DEPT_HEAD).label("role_code"), contract.dept_name.label("title"),
                literal("乙方签署").label("node_name"),
                contract.dept_id.label("dept_id"), contract.period_id.label("period_id"),
            )
            .select_from(unread)
            .join(contract, contract.id == unread.c.payload["contract_id"].as_integer())
            .where(
                unread.c.event_type == EVENT_CONTRACT_PARTY_B_SIGN_REQUESTED,
                contract.party_b_id == self.auth.user.id,
                contract.sign_status == SIGN_INITIATED,
                contract.is_deleted.is_(False),
                contract.archived_at.is_(None),
            )
        )
        signatures_a = (
            select(
                unread.c.id, unread.c.created_at, literal("contract_sign").label("biz_type"),
                contract.id.label("biz_id"), literal(None, Integer()).label("instance_id"),
                literal(None, Integer()).label("task_id"),
                literal(ROLE_CONTRACT_PARTY_A).label("role_code"), contract.dept_name.label("title"),
                literal("甲方签署").label("node_name"),
                contract.dept_id.label("dept_id"), contract.period_id.label("period_id"),
            )
            .select_from(unread)
            .join(contract, contract.id == unread.c.payload["contract_id"].as_integer())
            .where(
                unread.c.event_type == EVENT_CONTRACT_PARTY_A_SIGN_REQUESTED,
                contract.party_a_id == self.auth.user.id,
                contract.sign_status == SIGN_PARTY_B,
                contract.is_deleted.is_(False),
                contract.archived_at.is_(None),
            )
        )
        # 目标制定：财务/人力BP/战略管理把本人部分提交给乙方后，提示乙方汇总提交审批
        sections = (
            select(
                unread.c.id, unread.c.created_at, literal("contract_section").label("biz_type"),
                contract.id.label("biz_id"), literal(None, Integer()).label("instance_id"),
                literal(None, Integer()).label("task_id"),
                literal(ROLE_DEPT_HEAD).label("role_code"), contract.dept_name.label("title"),
                unread.c.payload["section_label"].as_string().label("node_name"),
                contract.dept_id.label("dept_id"), contract.period_id.label("period_id"),
            )
            .select_from(unread)
            .join(contract, contract.id == unread.c.payload["contract_id"].as_integer())
            .where(
                unread.c.event_type == EVENT_CONTRACT_SECTION_SUBMITTED,
                contract.party_b_id == self.auth.user.id,
                contract.approval_status.in_(tuple(EDITABLE_STATUSES)),
                contract.is_deleted.is_(False),
                contract.archived_at.is_(None),
            )
        )
        # 合约总表「发起考核」后提醒自评人（乙方）录入完成情况
        evaluations = (
            select(
                unread.c.id, unread.c.created_at, literal("contract_evaluation").label("biz_type"),
                contract.id.label("biz_id"), literal(None, Integer()).label("instance_id"),
                literal(None, Integer()).label("task_id"),
                literal(ROLE_DEPT_HEAD).label("role_code"), contract.dept_name.label("title"),
                literal("完成情况录入").label("node_name"),
                contract.dept_id.label("dept_id"), contract.period_id.label("period_id"),
            )
            .select_from(unread)
            .join(contract, contract.id == unread.c.payload["contract_id"].as_integer())
            .where(
                unread.c.event_type == EVENT_CONTRACT_EVALUATION_LAUNCHED,
                contract.party_b_id == self.auth.user.id,
                contract.evaluation_launched_at.is_not(None),
                contract.is_deleted.is_(False),
                contract.archived_at.is_(None),
            )
        )
        pending = union_all(approvals, signatures_b, signatures_a, sections, evaluations).subquery()
        rows = (await self.db.execute(
            select(pending, func.count().over().label("unread"))
            .order_by(pending.c.created_at.desc(), pending.c.id.desc())
            .limit(30)
        )).mappings().all()
        return InboxApprovalNotificationsSchema(
            unread=rows[0]["unread"] if rows else 0,
            items=[InboxApprovalNotificationSchema.model_validate(row) for row in rows],
        )

    async def mark_approval_notification_read(self, id: int) -> None:
        """幂等确认本人通知，同时保留投递记录供待办页检测更新。"""
        notice = WorkflowNotificationModel
        await self.db.execute(
            update(notice)
            .where(
                notice.outbox_id == id,
                notice.recipient_id == self.auth.user.id,
                notice.read_at.is_(None),
                select(WorkflowOutboxModel.id).where(
                    WorkflowOutboxModel.id == id,
                    WorkflowOutboxModel.event_type.in_(
                        (
                            EVENT_TASK_CREATED,
                            EVENT_CONTRACT_PARTY_A_SIGN_REQUESTED,
                            EVENT_CONTRACT_PARTY_B_SIGN_REQUESTED,
                            EVENT_CONTRACT_SECTION_SUBMITTED,
                            EVENT_CONTRACT_EVALUATION_LAUNCHED,
                        )
                    ),
                ).exists(),
            )
            .values(read_at=datetime.now(UTC))
        )

    async def detail(
        self,
        biz_type: str,
        biz_id: int,
        *,
        instance_id: int | None = None,
        task_id: int | None = None,
    ) -> InboxDetailSchema:
        """流程详情；业务来源与引擎来源分别组装，敏感明细仍回原业务页面。"""
        ctx = await self._context()
        matched = await self._find_pending(
            biz_type, biz_id, instance_id, task_id=task_id,
        ) if self._across_identities else None
        if matched:
            ctx, row = matched
        elif task_id is not None:
            raise CustomException(msg="当前账号无权处理该待办，或待办已更新", code=RET.FORBIDDEN.code)
        else:
            row = await self._find_visible(ctx, biz_type, biz_id, instance_id)
        if row is None:
            raise CustomException(msg="无权查看该流程", code=RET.FORBIDDEN.code)

        if row.instance_id is not None:
            item, payload = await ENGINE_SOURCE.detail(
                ctx, biz_type=biz_type, biz_id=biz_id, instance_id=row.instance_id
            )
        else:
            source = get_business_source(biz_type)
            item = self._to_item(row)
            payload = await source.detail(ctx, biz_id)
        await self._decorate(ctx, [item])
        actionable_contract = bool(
            matched and (biz_type == "contract_sign" or (biz_type == "contract" and row.task_id is not None))
        )
        return InboxDetailSchema(
            item=item, actionable_contract=actionable_contract,
            contract_task_id=row.task_id if actionable_contract else None, **asdict(payload),
        )

    async def _find_visible(
        self, ctx: InboxContext, biz_type: str, biz_id: int, instance_id: int | None,
    ) -> Row[Any] | None:
        selects = []
        for priority, kind in enumerate(INBOX_KINDS):
            selects.extend(
                stmt.add_columns(literal(priority).label("priority"))
                for stmt in await self._selects(ctx, kind, biz_type=biz_type, biz_id=biz_id, instance_id=instance_id)
            )
        visible = union_all(*selects).subquery()
        stmt = select(visible).where(visible.c.biz_type == biz_type, visible.c.biz_id == biz_id)
        if instance_id is not None:
            stmt = stmt.where(visible.c.instance_id == instance_id)
        # 旧链接没有实例 ID 时，选择最新的可见实例。带 ID 的链接精确匹配该实例。
        return (await self.db.execute(
            stmt.order_by(visible.c.instance_id.desc(), visible.c.priority).limit(1)
        )).first()

    async def task_auth(
        self, biz_type: str, biz_id: int, *, permission: str, task_id: int | None = None,
    ) -> AuthSchema:
        """只有匹配这项待办的业务身份才可用于执行操作。"""
        matched = await self._find_pending(biz_type, biz_id, permission=permission, task_id=task_id)
        if matched is None:
            raise CustomException(msg="当前账号无权处理该待办，或待办已更新", code=RET.FORBIDDEN.code)
        return matched[0].auth

    async def _find_pending(
        self, biz_type: str, biz_id: int, instance_id: int | None = None,
        *, permission: str = PERM_INBOX_QUERY, task_id: int | None = None,
    ) -> tuple[InboxContext, Row[Any]] | None:
        for ctx in await self._task_contexts():
            if permission not in ctx.auth.permissions:
                continue
            selects = await self._selects(ctx, KIND_TODO, biz_type=biz_type, biz_id=biz_id, instance_id=instance_id)
            visible = union_all(*selects).subquery()
            stmt = select(visible).where(visible.c.biz_type == biz_type, visible.c.biz_id == biz_id)
            if instance_id is not None:
                stmt = stmt.where(visible.c.instance_id == instance_id)
            if task_id is not None:
                stmt = stmt.where(visible.c.task_id == task_id)
            row = (await self.db.execute(stmt.order_by(visible.c.instance_id.desc(), visible.c.task_id).limit(1))).first()
            if row is not None:
                return ctx, row
        return None

    async def _task_contexts(self) -> list[InboxContext]:
        if self._inbox_contexts is None:
            authorizations = await IdentityService(self.auth, self.db).task_authorizations(PERM_INBOX_QUERY)
            self._inbox_contexts = [await InboxService(auth, self.db)._context() for auth in authorizations]
        return self._inbox_contexts

    async def _visible_rows(self, kind: str, *, biz_type: str | None = None) -> Subquery:
        current = await self._context()
        if kind != KIND_TODO or not self._across_identities:
            return union_all(*(await self._selects(current, kind, biz_type=biz_type))).subquery()
        contexts = await self._task_contexts()
        if not contexts:
            contexts = [current]
        queries = [stmt for ctx in contexts for stmt in await self._selects(ctx, kind, biz_type=biz_type)]
        return (union(*queries) if len(contexts) > 1 else union_all(*queries)).subquery()

    def meta(self) -> InboxMetaSchema:
        """筛选项元数据；纯静态，不查库。"""
        return InboxMetaSchema(
            flows=[
                InboxFlowMetaSchema(
                    biz_type=source.meta.biz_type,
                    label=source.meta.label,
                    detail_path=source.meta.detail_path,
                    statuses=[
                        InboxStatusOptionSchema(value=value, label=meta.label)
                        for value, meta in source.meta.statuses.items()
                    ],
                )
                for source in BUSINESS_SOURCES
            ],
            kinds=[
                InboxKindOptionSchema(value=kind, label=KIND_LABELS[kind]) for kind in INBOX_KINDS
            ],
        )

    # ------------------------------------------------------------------ #
    # 内部
    # ------------------------------------------------------------------ #
    async def _context(self) -> InboxContext:
        """同一请求内身份/角色/运行时身份不变，复用上下文避免重复鉴权查询。"""
        if self._ctx is not None:
            return self._ctx
        user = self.auth.user
        if user is None or not user.id:
            raise CustomException(msg="未登录", code=RET.UNAUTHORIZED.code)
        role_codes = self._role_codes
        if role_codes is None:
            role_codes = await get_user_role_codes(self.auth, self.db)
        runtime_identity = None
        if self.auth.identity is not None:
            runtime_identity = await WorkflowPermissionChecker(self.auth).active_identity(
                self.db, operator=PersonRef(user_id=user.id)
            )
        self._ctx = InboxContext(
            auth=self.auth,
            db=self.db,
            user_id=user.id,
            role_codes=frozenset(role_codes),
            runtime_identity=runtime_identity,
        )
        return self._ctx

    @staticmethod
    def _ensure_kind(kind: str) -> None:
        if kind not in INBOX_KINDS:
            raise CustomException(msg=f"未知的待办分类：{kind}", code=RET.PARAMERR.code)

    async def _selects(
        self, ctx: InboxContext, kind: str, *, biz_type: str | None = None, biz_id: int | None = None,
        instance_id: int | None = None,
    ) -> list[Select]:
        selects = await ENGINE_SOURCE.selects(ctx, kind, biz_type=biz_type, biz_id=biz_id, instance_id=instance_id)
        if kind == KIND_CC:
            return selects
        for source in BUSINESS_SOURCES:
            if biz_type and source.meta.biz_type != biz_type:
                continue
            for stmt in await source.selects(ctx, kind, biz_id):
                # An engine instance takes precedence for its exact business object.
                engine_owned = select(ApprovalInstanceModel.id).where(
                    ApprovalInstanceModel.biz_type == source.meta.biz_type,
                    ApprovalInstanceModel.biz_id == stmt.selected_columns.biz_id.element,
                    ApprovalInstanceModel.is_deleted.is_(False),
                ).exists()
                selects.append(stmt.where(~engine_owned))
        return selects

    def _to_item(self, row: Any) -> InboxItemSchema:
        source = get_business_source(row.biz_type)
        is_business = source is not None and row.instance_id is None
        status_meta = (source.meta.statuses if is_business else ENGINE_STATUS_META).get(row.status)
        if row.outbox_id is not None:
            key = f"cc:{row.outbox_id}"
        elif row.task_id is not None:
            key = f"task:{row.task_id}"
        elif row.instance_id is not None:
            key = f"instance:{row.instance_id}"
        else:
            key = f"{row.biz_type}:{row.biz_id}"
            if row.period_id:
                # 业务待办按「周期 + 部门」聚合（指标初审每周期一行），周期入键避免跨周期撞键。
                key = f"{row.biz_type}:{row.period_id}:{row.biz_id}"
        return InboxItemSchema(
            key=key,
            biz_type=row.biz_type,
            biz_type_label=source.meta.label if source is not None else row.biz_type,
            biz_id=row.biz_id,
            instance_id=row.instance_id,
            task_id=row.task_id,
            title=row.title or f"{row.biz_type}#{row.biz_id}",
            period_id=row.period_id,
            dept_id=row.dept_id,
            dept_name=row.dept_name,
            status=row.status,
            status_label="抄送" if row.status == KIND_CC else (status_meta.label if status_meta else row.status),
            node_label=row.node_label or (status_meta.node if status_meta else None),
            submitter_id=row.submitter_id,
            submitter_name=row.submitter_name,
            submitted_at=row.submitted_at,
            acted_at=row.acted_at,
            round_no=row.round_no or 1,
            total_rounds=row.total_rounds,
            detail_path=source.meta.detail_path if is_business else None,
        )

    @staticmethod
    def _conditions(union_subq: Any, search: InboxQueryParam) -> list[Any]:
        conditions: list[Any] = []
        if search.flow_type:
            conditions.append(union_subq.c.biz_type == search.flow_type)
        if search.keyword:
            conditions.append(union_subq.c.title.ilike(f"%{search.keyword}%"))
        if search.period_id is not None:
            conditions.append(union_subq.c.period_id == search.period_id)
        if search.dept_id is not None:
            conditions.append(union_subq.c.dept_id == search.dept_id)
        if search.status:
            values = [part.strip() for part in search.status.split(",") if part.strip()]
            conditions.append(union_subq.c.status.in_(values) if values else union_subq.c.status.is_(None))
        if search.start_time is not None:
            conditions.append(union_subq.c.sort_time >= _aware(search.start_time))
        if search.end_time is not None:
            conditions.append(union_subq.c.sort_time <= _aware(search.end_time))
        return conditions

    async def _decorate(self, ctx: InboxContext, items: list[InboxItemSchema]) -> None:
        """批量回填周期编码/部门名/提交人姓名，避免逐行查询。"""
        if not items:
            return
        period_ids = {item.period_id for item in items if item.period_id}
        dept_ids = {item.dept_id for item in items if item.dept_id and not item.dept_name}
        user_ids = {item.submitter_id for item in items if item.submitter_id and not item.submitter_name}
        period_codes: dict[int, str] = {}
        dept_names: dict[int, str] = {}
        user_names: dict[int, str] = {}
        if period_ids:
            rows = (
                await ctx.db.execute(
                    select(PeriodModel.id, PeriodModel.period_code).where(PeriodModel.id.in_(period_ids))
                )
            ).all()
            period_codes = {row.id: row.period_code for row in rows}
        if dept_ids:
            rows = (
                await ctx.db.execute(select(DeptModel.id, DeptModel.name).where(DeptModel.id.in_(dept_ids)))
            ).all()
            dept_names = {row.id: row.name for row in rows}
        if user_ids:
            rows = (
                await ctx.db.execute(select(UserModel.id, UserModel.name).where(UserModel.id.in_(user_ids)))
            ).all()
            user_names = {row.id: row.name for row in rows}
        for item in items:
            if item.period_id:
                item.period_code = period_codes.get(item.period_id)
            if item.dept_id and not item.dept_name:
                item.dept_name = dept_names.get(item.dept_id)
            if item.submitter_id and not item.submitter_name:
                item.submitter_name = user_names.get(item.submitter_id)


def _aware(value: datetime) -> datetime:
    """SQLite 返回的 naive 时间按 UTC 处理，避免与带时区的查询参数比较报错。"""
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


__all__ = ["InboxService"]
