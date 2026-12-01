"""绩效工作台 · 业务聚合。

工作台一次返回欢迎区、KPI、快捷入口、待办与流程进度 5 个区块。查询全部集中在本文件：
`get_dashboard` 内用 `asyncio.gather` 并发执行互不依赖的查询，待办查询依赖角色码，放在
gather 之后执行，避免按行循环查询（N+1）。

并发说明：SQLAlchemy `AsyncSession` 不支持同一会话并发执行，gather 中除角色码查询外的
只读查询各自使用独立会话（同一 engine），请求会话只承担角色码查询与待办查询，避免共享
连接导致的并发状态错误。

数据源：
- 待办 / 待我审批：`biz_approval_instance` + `biz_approval_node`，只取实例当前待处理节点；
- 流程进度：`合约审批` 取 `biz_approval_instance`（该表无 period_id，反映全部合约审批的总体状态），
  其余阶段取 `biz_schedule` 当前周期任务状态；没有数据源的阶段一律标 `pending`，不臆造进度；
- 合约数：`biz_contract` 当前周期内非草稿合约数（按角色部门范围过滤）；
- 待评分：`biz_score_review` 当前周期内未 `finalized` 的记录数（同范围过滤）。
  两者都按真实表统计；当前周期无数据时返回 0 而不是假值（旧系统此处是硬编码 mock，见看板 §3.1 D9）。
"""

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any, Final

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import RET
from app.core.base_schema import AuthSchema
from app.core.exceptions import CustomException
from app.modules.perf.approval.model import ApprovalInstanceModel, ApprovalNodeModel
from app.modules.perf.constants import (
    APPROVAL_APPROVED,
    APPROVAL_PENDING,
    MODULE_CONTRACT,
    NODE_PENDING,
    SCHEDULE_COMPLETED,
    SCHEDULE_IN_PROGRESS,
)
from app.modules.perf.contract.model import ContractModel
from app.modules.perf.index.model import IndexChangeModel
from app.modules.perf.org.scope import get_user_role_codes, resolve_scope_dept_ids
from app.modules.perf.period.model import PeriodModel, ScheduleModel
from app.modules.perf.review.model import ScoreReviewModel
from app.modules.system.dept.model import DeptModel
from app.modules.system.role.model import RoleModel

from .dashboard_schema import (
    DashboardOutSchema,
    KpiItemSchema,
    ProcessStageSchema,
    ProcessStatus,
    QuickLinkSchema,
    TodoItemSchema,
    TodoListSchema,
    WelcomeSchema,
)

# 工作台只展示前 5 条待办，完整列表走 GET /perf/todos
DASHBOARD_TODO_LIMIT: Final = 5

# 快捷入口固定 8 项，顺序与旧系统工作台一致；实际返回按登录人权限过滤
QUICK_LINKS: Final[tuple[tuple[str, str, str], ...]] = (
    ("经营合约", "/contract/my", "module_perf:contract:query"),
    ("指标自评", "/review/self", "module_perf:review:query"),
    ("得分评审", "/review/score", "module_perf:review:query"),
    ("季度跟踪", "/strategy/tracking", "module_perf:strategy:query"),
    ("数据合集", "/ops/data-collection", "module_perf:demand:query"),
    ("编辑者授权", "/ops/editor-auth", "module_perf:editor_auth:query"),
    ("指标库", "/index/library", "module_perf:index:query"),
    ("战略地图", "/strategy/map", "module_perf:strategy:query"),
)

# 6 阶段固定；关键字用于把 biz_schedule.phase 归并到阶段。
# `合约审批` 的 keywords 为 None：审批实例没有 period_id，单独按审批实例状态推导。
PROCESS_STAGES: Final[tuple[tuple[str, str, tuple[str, ...] | None], ...]] = (
    ("target_setting", "目标制定", ("目标制定",)),
    ("contract_approval", "合约审批", None),
    ("contract_signing", "合约签署", ("签约", "签署")),
    ("self_evaluation", "指标自评", ("自评",)),
    ("score_review", "得分评审", ("评审", "得分")),
    ("perf_summary", "绩效汇总", ("汇总",)),
)

# 审批业务类型 → 前端处理页面；未登记类型回落到工作台
TODO_PATH_BY_TYPE: Final[dict[str, str]] = {
    "contract": "/contract/approval",
    "index_change": "/index/change-approval",
    "review": "/review/score",
}
DEFAULT_TODO_PATH: Final = "/dashboard"

# 业务模块待办：各业务模块自维护审批状态，未接入通用审批引擎（`biz_approval_*` 无写入方），
# 因此工作台必须直接聚合业务表，否则「待我审批 / 我的待办」恒为 0。
CONTRACT_TODO_STATUS_BY_ROLE: Final[dict[str, str]] = {
    "president_office_ops": "pending_review",
    "emt": "pending_emt",
    "coo": "pending_coo",
    "ceo": "pending_ceo",
}
INDEX_TODO_STATUS_BY_ROLE: Final[dict[str, str]] = {
    "president_office_ops": "pending_ops",
    "emt": "pending_emt",
    "coo": "pending_coo",
}
SCORE_TODO_STATUS_BY_ROLE: Final[dict[str, str]] = {
    "emt": "pending_emt",
    "coo": "pending_coo",
}


def _derive_process_status(statuses: list[str]) -> ProcessStatus:
    """由阶段下所有排期任务状态推导阶段状态。

    - 无排期任务：pending（无数据源）
    - 全部 completed：done
    - 存在 completed / in_progress：current（阶段已开始但未全部完成）
    - 其余（全部 not_started）：pending
    """
    if not statuses:
        return "pending"
    if all(status == SCHEDULE_COMPLETED for status in statuses):
        return "done"
    if any(status in (SCHEDULE_COMPLETED, SCHEDULE_IN_PROGRESS) for status in statuses):
        return "current"
    return "pending"


def _derive_approval_status(statuses: list[str]) -> ProcessStatus:
    """由合约审批实例状态推导「合约审批」阶段状态。

    审批实例没有 period_id，无法按周期过滤；这里反映全部合约审批的总体状态：
    存在 pending → current；全部 approved → done；无实例或只剩驳回/撤回 → pending。
    """
    if not statuses:
        return "pending"
    if any(status == APPROVAL_PENDING for status in statuses):
        return "current"
    if all(status == APPROVAL_APPROVED for status in statuses):
        return "done"
    return "pending"


def _build_process(schedule_rows: list[tuple[str, str]], contract_approval_status: ProcessStatus) -> list[ProcessStageSchema]:
    """按数据源归并阶段状态，生成固定顺序的 6 阶段进度。"""
    process: list[ProcessStageSchema] = []
    for code, name, keywords in PROCESS_STAGES:
        if keywords is None:
            status = contract_approval_status
        else:
            statuses = [status for phase, status in schedule_rows if any(keyword in (phase or "") for keyword in keywords)]
            status = _derive_process_status(statuses)
        process.append(ProcessStageSchema(code=code, name=name, status=status))
    return process


class DashboardService:
    """绩效工作台服务：聚合 5 区块数据与待办列表。"""

    def __init__(self, auth: AuthSchema, db: AsyncSession) -> None:
        self.auth = auth
        self.db = db

    async def get_dashboard(self) -> DashboardOutSchema:
        """组装工作台 5 个区块（KPI / 快捷入口 / 待办 / 流程进度 / 欢迎区）。"""
        self._require_user_id()

        # 角色码是待办查询的入参，与部门、周期、排期、合约审批状态一起先并发取回；待办紧随其后执行。
        # 除角色码查询外，其余查询各自使用独立会话，避免同一 AsyncSession 并发执行。
        read_bind = self.db.bind
        role_codes, dept_name, (period_id, period_code, period_name), schedule_rows, contract_approval_statuses = await asyncio.gather(
            get_user_role_codes(self.auth, self.db),
            self._fetch(read_bind, self._load_dept_name, self.auth.user.dept_id),
            self._fetch(read_bind, self._load_current_period),
            self._fetch(read_bind, self._load_schedule_statuses),
            self._fetch(read_bind, self._load_contract_approval_statuses),
        )
        (
            role_names,
            (todo_total, todo_items),
            contract_count,
            pending_score_count,
        ) = await asyncio.gather(
            self._fetch(read_bind, self._load_role_names, role_codes),
            self._load_todos(self.db, limit=DASHBOARD_TODO_LIMIT, role_codes=role_codes),
            self._fetch(read_bind, self._load_contract_count, period_id),
            self._fetch(read_bind, self._load_pending_score_count, period_id),
        )

        # 当前只有审批待办一种类型，待我审批与我的待办取同一总数；
        # 后续接入自评、签约等待办后，我的待办按全部类型汇总，待我审批只保留审批子集。
        kpis = [
            KpiItemSchema(key="pending_review", label="待我审批", value=todo_total, unit=""),
            KpiItemSchema(key="my_todos", label="我的待办", value=todo_total, unit=""),
            KpiItemSchema(key="contract_count", label="本周期合约数", value=contract_count, unit=""),
            KpiItemSchema(key="pending_score", label="待评分", value=pending_score_count, unit=""),
        ]

        return DashboardOutSchema(
            welcome=WelcomeSchema(
                name=self.auth.user.name or "",
                role_names=role_names,
                dept_name=dept_name,
                period_code=period_code,
                period_name=period_name,
            ),
            kpis=kpis,
            quick_links=self._build_quick_links(),
            todos=TodoListSchema(total=todo_total, items=todo_items),
            process=_build_process(schedule_rows, _derive_approval_status(contract_approval_statuses)),
        )

    async def get_todos(self, limit: int) -> TodoListSchema:
        """当前用户待办列表；`total` 为未截断总数，`limit` 只截断明细。"""
        self._require_user_id()
        role_codes = await get_user_role_codes(self.auth, self.db)
        total, items = await self._load_todos(self.db, limit=limit, role_codes=role_codes)
        return TodoListSchema(total=total, items=items)

    async def _fetch(self, bind: Any, operation: Callable[..., Awaitable[Any]], *args: Any) -> Any:
        """在独立会话中执行只读查询（同一 AsyncSession 不支持并发 execute）。"""
        async with AsyncSession(bind=bind) as session:
            return await operation(session, *args)

    def _require_user_id(self) -> int:
        """取当前登录人 ID，未登录直接抛 401 业务异常。"""
        user = self.auth.user
        if not user or not user.id:
            raise CustomException(msg="未登录", code=RET.UNAUTHORIZED.code)
        return user.id

    def _build_quick_links(self) -> list[QuickLinkSchema]:
        """按 `auth.permissions` 过滤快捷入口；超管与通配权限放行全部。"""
        permissions = set(self.auth.permissions or [])
        allow_all = bool(self.auth.user and self.auth.user.is_superuser) or "*" in permissions or "*:*:*" in permissions
        return [QuickLinkSchema(title=title, path=path, perm=perm) for title, path, perm in QUICK_LINKS if allow_all or perm in permissions]

    async def _load_dept_name(self, db: AsyncSession, dept_id: int | None) -> str:
        """按部门 ID 取部门名称；无部门或部门已删除时返回空串。"""
        if not dept_id:
            return ""
        stmt = select(DeptModel.name).where(DeptModel.id == dept_id, DeptModel.is_deleted.is_(False))
        return (await db.execute(stmt)).scalar_one_or_none() or ""

    async def _load_role_names(self, db: AsyncSession, role_codes: set[str]) -> list[str]:
        """把角色码映射为 `sys_role.name`，查不到时回退角色码。"""
        if not role_codes:
            return []
        stmt = select(RoleModel.code, RoleModel.name).where(RoleModel.code.in_(role_codes), RoleModel.status == 0)
        name_by_code = {row.code: row.name for row in (await db.execute(stmt)).all()}
        return [name_by_code.get(code, code) for code in sorted(role_codes)]

    async def _load_current_period(self, db: AsyncSession) -> tuple[int | None, str, str]:
        """取 `is_current=true` 的周期 id/编码/名称；未配置当前周期时返回 (None, "", "")。"""
        stmt = select(PeriodModel.id, PeriodModel.period_code, PeriodModel.name).where(PeriodModel.is_current.is_(True), PeriodModel.is_deleted.is_(False)).order_by(PeriodModel.id.desc()).limit(1)
        row = (await db.execute(stmt)).first()
        return (row.id, row.period_code, row.name) if row else (None, "", "")

    async def _load_contract_count(self, db: AsyncSession, period_id: int | None) -> int:
        """当前周期内非草稿合约数（按角色部门范围过滤；无当前周期返回 0）。"""
        if period_id is None:
            return 0
        scope = await resolve_scope_dept_ids(self.auth, db)
        if scope is not None and not scope:
            return 0
        stmt = select(func.count()).select_from(ContractModel).where(
            ContractModel.period_id == period_id,
            ContractModel.is_deleted.is_(False),
            ContractModel.approval_status != "draft",
        )
        if scope is not None:
            stmt = stmt.where(ContractModel.dept_id.in_(scope))
        return int(await db.scalar(stmt) or 0)

    async def _load_pending_score_count(self, db: AsyncSession, period_id: int | None) -> int:
        """当前周期内未 finalized 的得分评审数（按角色部门范围过滤；无当前周期返回 0）。"""
        if period_id is None:
            return 0
        scope = await resolve_scope_dept_ids(self.auth, db)
        if scope is not None and not scope:
            return 0
        stmt = select(func.count()).select_from(ScoreReviewModel).where(
            ScoreReviewModel.period_id == period_id,
            ScoreReviewModel.is_deleted.is_(False),
            ScoreReviewModel.status != "finalized",
        )
        if scope is not None:
            stmt = stmt.where(ScoreReviewModel.dept_id.in_(scope))
        return int(await db.scalar(stmt) or 0)

    async def _load_schedule_statuses(self, db: AsyncSession) -> list[tuple[str, str]]:
        """取当前周期全部排期任务的 `(phase, status)`，供流程阶段归并。"""
        stmt = (
            select(ScheduleModel.phase, ScheduleModel.status)
            .join(PeriodModel, PeriodModel.id == ScheduleModel.period_id)
            .where(
                PeriodModel.is_current.is_(True),
                PeriodModel.is_deleted.is_(False),
                ScheduleModel.is_deleted.is_(False),
            )
        )
        rows = (await db.execute(stmt)).all()
        return [(row.phase, row.status) for row in rows]

    async def _load_contract_approval_statuses(self, db: AsyncSession) -> list[str]:
        """取全部合约审批实例状态，供「合约审批」阶段推导；只查必要列。"""
        stmt = select(ApprovalInstanceModel.status).where(
            ApprovalInstanceModel.biz_type == MODULE_CONTRACT,
            ApprovalInstanceModel.is_deleted.is_(False),
        )
        return list((await db.execute(stmt)).scalars().all())

    async def _load_todos(self, db: AsyncSession, *, limit: int, role_codes: set[str]) -> tuple[int, list[TodoItemSchema]]:
        """待办聚合：通用引擎待办 + 各业务模块待办。

        业务模块（合约审批 / 指标变更 / 得分评审）都有自己的状态机，从不写 `biz_approval_*`，
        所以只查引擎表会恒为 0。这里把两类来源合并，按剩余名额截断明细、总数相加。
        """
        user_id = self._require_user_id()
        engine_total, engine_items = await self._load_engine_todos(db, limit=limit, role_codes=role_codes)
        biz_total, biz_items = await self._load_business_todos(db, limit=limit, role_codes=role_codes, user_id=user_id)
        items = [*engine_items, *biz_items][:limit]
        return engine_total + biz_total, items

    async def _load_business_todos(
        self, db: AsyncSession, *, limit: int, role_codes: set[str], user_id: int
    ) -> tuple[int, list[TodoItemSchema]]:
        """业务模块待办明细与总数（合约审批 / 指标变更 / 得分评审）。"""
        items: list[TodoItemSchema] = []
        total = 0

        contract_statuses = [status for role, status in CONTRACT_TODO_STATUS_BY_ROLE.items() if role in role_codes]
        if contract_statuses:
            conditions = [ContractModel.approval_status.in_(contract_statuses), ContractModel.is_deleted.is_(False)]
            # EMT 只能看到自己分管的合约（与 contract_service._assert_node_role 口径一致）
            if "emt" in role_codes:
                conditions.append(or_(ContractModel.approval_status != "pending_emt", ContractModel.emt_id == user_id))
            total += int((await db.execute(select(func.count()).select_from(ContractModel).where(*conditions))).scalar() or 0)
            rows = (
                await db.execute(
                    select(ContractModel.id, ContractModel.dept_name).where(*conditions).order_by(ContractModel.id.asc()).limit(limit)
                )
            ).all()
            items += [
                TodoItemSchema(type="contract", title=f"{row.dept_name} 经营合约审批", biz_id=row.id, path=TODO_PATH_BY_TYPE["contract"], deadline=None)
                for row in rows
            ]

        index_statuses = [status for role, status in INDEX_TODO_STATUS_BY_ROLE.items() if role in role_codes]
        if index_statuses:
            conditions = [IndexChangeModel.status.in_(index_statuses), IndexChangeModel.is_deleted.is_(False)]
            total += int((await db.execute(select(func.count()).select_from(IndexChangeModel).where(*conditions))).scalar() or 0)
            rows = (
                await db.execute(
                    select(IndexChangeModel.id, IndexChangeModel.index_name, IndexChangeModel.change_type)
                    .where(*conditions)
                    .order_by(IndexChangeModel.id.asc())
                    .limit(limit)
                )
            ).all()
            items += [
                TodoItemSchema(
                    type="index_change",
                    title=f"指标{row.change_type}审批：{row.index_name or '未命名指标'}",
                    biz_id=row.id,
                    path=TODO_PATH_BY_TYPE["index_change"],
                    deadline=None,
                )
                for row in rows
            ]

        score_statuses = [status for role, status in SCORE_TODO_STATUS_BY_ROLE.items() if role in role_codes]
        if score_statuses:
            conditions = [ScoreReviewModel.status.in_(score_statuses), ScoreReviewModel.is_deleted.is_(False)]
            total += int((await db.execute(select(func.count()).select_from(ScoreReviewModel).where(*conditions))).scalar() or 0)
            rows = (
                await db.execute(
                    select(ScoreReviewModel.id, ScoreReviewModel.dept_name).where(*conditions).order_by(ScoreReviewModel.id.asc()).limit(limit)
                )
            ).all()
            items += [
                TodoItemSchema(type="review", title=f"{row.dept_name} 得分评审", biz_id=row.id, path=TODO_PATH_BY_TYPE["review"], deadline=None)
                for row in rows
            ]

        return total, items

    async def _load_engine_todos(self, db: AsyncSession, *, limit: int, role_codes: set[str]) -> tuple[int, list[TodoItemSchema]]:
        """当前用户待处理审批节点。

        可见口径与审批引擎一致：指定审批人=本人，或节点审批角色命中本人角色。
        用 `count() over()` 一次查询同时拿总数与明细，避免再做一次 count 查询。
        """
        user_id = self._require_user_id()
        matched = ApprovalNodeModel.assignee_id == user_id
        if role_codes:
            matched = or_(matched, ApprovalNodeModel.approver_role.in_(role_codes))

        stmt = (
            select(
                ApprovalInstanceModel.biz_type,
                ApprovalInstanceModel.biz_id,
                ApprovalInstanceModel.biz_title,
                ApprovalNodeModel.node_name,
                ApprovalNodeModel.node_code,
                func.count().over().label("total"),
            )
            .join(
                ApprovalNodeModel,
                and_(
                    ApprovalNodeModel.instance_id == ApprovalInstanceModel.id,
                    ApprovalNodeModel.seq == ApprovalInstanceModel.current_seq,
                ),
            )
            .where(
                ApprovalInstanceModel.status == APPROVAL_PENDING,
                ApprovalInstanceModel.is_deleted.is_(False),
                ApprovalNodeModel.status == NODE_PENDING,
                ApprovalNodeModel.is_deleted.is_(False),
                matched,
            )
            .order_by(ApprovalInstanceModel.submitted_at.asc(), ApprovalInstanceModel.id.asc())
            .limit(limit)
        )
        rows = (await db.execute(stmt)).all()
        total = int(rows[0].total) if rows else 0
        items = [
            TodoItemSchema(
                type=row.biz_type,
                title=row.biz_title or row.node_name or row.node_code or f"{row.biz_type}#{row.biz_id}",
                biz_id=row.biz_id,
                path=TODO_PATH_BY_TYPE.get(row.biz_type, DEFAULT_TODO_PATH),
                deadline=None,
            )
            for row in rows
        ]
        return total, items
