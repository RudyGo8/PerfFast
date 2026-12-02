"""绩效工作台 · 业务聚合。

一次请求内只使用**请求级会话顺序查询**，不再用 `asyncio.gather` 为每个子查询新建会话：
旧实现一次工作台请求最多占用 6 条连接，20 个并发用户即可打满连接池（10+20）并触发
`pool_timeout`。现在每请求最多 1 条连接，并发上限由连接池容量直接兜住。

同一请求内的部门范围解析（`resolve_scope_dept_ids`）会查角色与授权表，按
`(module, period)` 记忆化，避免同一请求重复解析。

数据源与口径：
- 考核部门 / 组织类型 / 体系：`biz_dept_profile` + `sys_dept`（考核部门主数据，周期无关）；
- 合约数 / 指标明细 / 签署率 / 签订趋势：`biz_contract` + `biz_contract_target`，按当前周期过滤；
- 考核完成率：`biz_perf_summary` 中已 `calibrated/archived` 的部门数 ÷ 考核部门数；
- 近期排期 / 逾期：`biz_schedule` 当前周期未完成任务；
- 待办：通用审批引擎 + 合约/指标变更/得分评审三张业务表（按角色映射节点状态）。
无数据一律返回 0 或空列表，不用假值填充。
"""

from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Final
from zoneinfo import ZoneInfo

from sqlalchemy import Row, and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import RET
from app.config.setting import settings
from app.core.base_schema import AuthSchema
from app.core.exceptions import CustomException
from app.modules.perf.approval.model import ApprovalInstanceModel, ApprovalNodeModel
from app.modules.perf.constants import (
    APPROVAL_PENDING,
    MODULE_CONTRACT,
    NODE_PENDING,
    ROLE_SYSTEM_ADMIN,
    SCHEDULE_COMPLETED,
    SCHEDULE_IN_PROGRESS,
)
from app.modules.perf.contract.contract_service import (
    IN_APPROVAL_STATUSES,
    SIGN_BOTH,
    SIGN_INITIATED,
    SIGN_PARTY_B,
    SIGN_UNSIGNED,
    STATUS_CEO_APPROVED,
    STATUS_DRAFT,
)
from app.modules.perf.contract.model import ContractModel, ContractTargetModel
from app.modules.perf.index.model import IndexChangeModel
from app.modules.perf.org.model import DeptProfileModel, UserRoleDeptModel
from app.modules.perf.org.scope import get_user_role_codes, resolve_scope_dept_ids
from app.modules.perf.period.model import PeriodModel, ScheduleModel
from app.modules.perf.review.model import PerfSummaryModel, ScoreReviewModel, SelfEvalModel
from app.modules.perf.review.schema import SELF_EVAL_EDITABLE_STATUSES
from app.modules.perf.review.service import ReviewService
from app.modules.system.dept.model import DeptModel
from app.modules.system.role.model import RoleModel

from .dashboard_schema import (
    ContractItemSchema,
    CountByNameSchema,
    DashboardCycleStageSchema,
    DashboardOutSchema,
    ProcessStatus,
    ScheduleItemSchema,
    TodoItemSchema,
    TodoListSchema,
    WelcomeSchema,
    WorkbenchAdminSchema,
    WorkbenchPersonalSchema,
    WorkbenchSchema,
    WorkbenchSummarySchema,
)

# 工作台只展示前 5 条待办，完整列表走 GET /perf/todos
DASHBOARD_TODO_LIMIT: Final = 5
# 近期排期/我的合约的展示条数
DASHBOARD_ITEM_LIMIT: Final = 5

# 审批业务类型 → 前端处理页面；未登记类型回落到工作台
TODO_PATH_BY_TYPE: Final[dict[str, str]] = {
    "contract": "/contract/approval",
    "index_change": "/index/change-approval",
    "review": "/review/score",
}
DEFAULT_TODO_PATH: Final = "/dashboard"

# 业务模块（合约 / 指标变更 / 得分评审）自维护状态机、从不写通用审批引擎，其待办只走业务表聚合。
# 引擎查询排除这些类型，使引擎与业务两条路径按类型互斥，避免同一业务对象被重复计数。
BUSINESS_TODO_TYPES: Final[frozenset[str]] = frozenset(TODO_PATH_BY_TYPE)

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

# 考核完成：绩效汇总进入校准完成/归档，才视为该部门本期考核已出结果。
COMPLETED_SUMMARY_STATUSES: Final[tuple[str, ...]] = ("calibrated", "archived")

# 工作台周期进度固定 5 阶段（与 workbench.cycle 的前端文案一一对应）
CYCLE_STAGES: Final[tuple[tuple[str, str, tuple[str, ...]], ...]] = (
    ("target_setting", "目标制定", ("目标制定",)),
    ("contract_approval", "审批", ("审批",)),
    ("contract_signing", "签约", ("签约", "签署")),
    ("supervision", "过程监督", ("过程跟踪", "过程监督")),
    ("evaluation", "考核评价", ("自评", "评审", "汇总", "考核评价")),
)


@dataclass(slots=True)
class _WorkbenchContext:
    """工作台一次请求内共享的只读聚合结果，避免同一数据重复查询。"""

    period_id: int | None
    contract_scope: list[int] | None
    is_admin: bool
    can_contract: bool
    can_review: bool
    can_schedule: bool
    can_dept: bool
    contracts: Sequence[Row]
    schedule: Sequence[Row]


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


class DashboardService:
    """绩效工作台服务：聚合欢迎区、待办与角色化工作台数据。"""

    def __init__(self, auth: AuthSchema, db: AsyncSession) -> None:
        self.auth = auth
        self.db = db
        self._scope_cache: dict[tuple[str | None, int | None], list[int] | None] = {}

    async def get_dashboard(self) -> DashboardOutSchema:
        """组装工作台：欢迎区、待办与当前身份的数据视图。"""
        self._require_user_id()
        role_codes = await get_user_role_codes(self.auth, self.db)
        dept_name = await self._load_dept_name(self.auth.user.dept_id)
        period_id, period_code, period_name = await self._load_current_period()
        role_names = await self._load_role_names(role_codes)
        workbench = await self._load_workbench(period_id, period_code, role_codes)
        todo_total, todo_items = await self._load_todos(limit=DASHBOARD_TODO_LIMIT, role_codes=role_codes)

        return DashboardOutSchema(
            welcome=WelcomeSchema(
                name=self.auth.user.name or "",
                role_names=role_names,
                dept_name=dept_name,
                period_code=period_code,
                period_name=period_name,
            ),
            todos=TodoListSchema(total=todo_total, items=todo_items),
            workbench=workbench,
        )

    async def _load_workbench(self, period_id: int | None, period_code: str, role_codes: set[str]) -> WorkbenchSchema:
        user = self.auth.user
        is_admin = user.is_superuser or ROLE_SYSTEM_ADMIN in role_codes
        result = WorkbenchSchema(audience="admin" if is_admin else "personal")
        permissions = set(self.auth.permissions or [])

        contract_scope = await self._scope(MODULE_CONTRACT, period_id)
        if not is_admin:
            # 用户端展示身份可操作的部门；会话身份仍以服务端为准。
            grants = await self.db.scalars(select(UserRoleDeptModel.dept_id).where(UserRoleDeptModel.user_id == user.id))
            department_ids = set(contract_scope or ()) | set(grants)
            if user.dept_id:
                department_ids.add(user.dept_id)
            if department_ids:
                result.departments = list(
                    (
                        await self.db.scalars(
                            select(DeptModel.name).where(DeptModel.id.in_(department_ids), DeptModel.is_deleted.is_(False)).order_by(DeptModel.name)
                        )
                    ).all()
                )

        context = _WorkbenchContext(
            period_id=period_id,
            contract_scope=contract_scope,
            is_admin=is_admin,
            can_contract=user.is_superuser or "module_perf:contract:query" in permissions,
            can_review=user.is_superuser or "module_perf:review:query" in permissions,
            can_schedule=user.is_superuser or "module_perf:schedule:query" in permissions,
            can_dept=user.is_superuser or "module_perf:dept:query" in permissions,
            contracts=[],
            schedule=[],
        )
        if period_id is None:
            return result
        if context.can_contract:
            context.contracts = await self._load_contracts(period_id, contract_scope, is_admin)
        if context.can_schedule:
            context.schedule = await self._load_schedule(period_id)

        result.cycle = self._workbench_cycle(context.schedule, context.contracts)
        if is_admin:
            result.admin = await self._build_admin(context)
        else:
            result.personal = await self._build_personal(context, period_code, role_codes)
        return result

    async def _build_admin(self, context: _WorkbenchContext) -> WorkbenchAdminSchema:
        admin = WorkbenchAdminSchema()
        summary = WorkbenchSummarySchema()
        if context.can_dept:
            departments, dept_types, dept_systems = await self._load_dept_distribution(await self._scope(None, context.period_id))
            summary.assessment_departments = departments
            admin.dept_types = dept_types
            admin.dept_systems = dept_systems
        if context.can_contract:
            summary.contracts = len(context.contracts)
            summary.signed_contracts = sum(row.sign_status == SIGN_BOTH for row in context.contracts)
            admin.pending_contract_approvals = sum(row.approval_status in IN_APPROVAL_STATUSES for row in context.contracts)
            admin.target_types = await self._load_target_types([row.id for row in context.contracts])
            summary.contract_targets = sum(item.value for item in admin.target_types)
            admin.signed_by_day = self._signed_by_day(context.contracts)
        if context.can_schedule:
            today = datetime.now(ZoneInfo(settings.TIMEZONE)).date()
            admin.overdue_schedule = sum(bool(row.end_date and row.end_date < today and row.status != SCHEDULE_COMPLETED) for row in context.schedule)
            admin.upcoming_schedule = self._upcoming_schedule(context.schedule, None)
        if context.can_review:
            summary.completed_assessments = await self._load_completed_assessments(context.period_id, await self._scope(None, context.period_id))
            statuses = await self._load_review_status(context.period_id, await self._scope(None, context.period_id))
            admin.rejected_reviews = statuses.get("rejected", 0)
        if context.can_dept or context.can_contract or context.can_review:
            admin.summary = summary
        return admin

    async def _build_personal(self, context: _WorkbenchContext, period_code: str, role_codes: set[str]) -> WorkbenchPersonalSchema:
        personal = WorkbenchPersonalSchema()
        user = self.auth.user
        if context.can_contract:
            personal.contracts = len(context.contracts)
            personal.pending_sign = sum(
                (row.sign_status == SIGN_INITIATED and row.party_b_id == user.id) or (row.sign_status == SIGN_PARTY_B and row.party_a_id == user.id)
                for row in context.contracts
            )
            personal.contract_items = [
                ContractItemSchema(
                    id=row.id,
                    dept_name=row.dept_name,
                    approval_status=row.approval_status,
                    sign_status=row.sign_status,
                    signed_time=row.signed_time,
                    updated_time=row.updated_time,
                )
                for row in context.contracts[:DASHBOARD_ITEM_LIMIT]
            ]
        if context.can_schedule:
            personal.upcoming_schedule = self._upcoming_schedule(context.schedule, role_codes)
        if context.can_review and user.dept_id:
            await self._load_personal_review(context.period_id, period_code, user.dept_id, personal)
        return personal

    async def _load_personal_review(self, period_id: int, period_code: str, dept_id: int, personal: WorkbenchPersonalSchema) -> None:
        # 自评页已经统一裁剪部门权限，并合并合约指标与已保存的自评。
        try:
            evaluation = await ReviewService(self.auth, self.db).list_self_eval(period_code, dept_id)
        except CustomException as exc:
            if exc.code != RET.FORBIDDEN.code:
                raise
            return
        if evaluation.dept_id != dept_id:
            return

        items = [item for group in evaluation.groups for item in group.items]
        personal.pending_evaluation = sum(item.status in SELF_EVAL_EDITABLE_STATUSES for item in items)
        personal.attainment = self._distribution(item.progress_grade for item in items if item.id is not None and (item.status != "draft" or item.progress_grade != "not_started"))
        history = (
            await self.db.execute(
                select(
                    PeriodModel.period_code,
                    func.count().label("total"),
                    func.count().filter(SelfEvalModel.progress_grade.in_(("completed", "exceeded"))).label("reached"),
                )
                .join(SelfEvalModel, SelfEvalModel.period_id == PeriodModel.id)
                .where(
                    PeriodModel.is_deleted.is_(False),
                    PeriodModel.end_date.is_not(None),
                    PeriodModel.end_date <= select(PeriodModel.end_date).where(PeriodModel.id == period_id).scalar_subquery(),
                    SelfEvalModel.dept_id == dept_id,
                    SelfEvalModel.is_deleted.is_(False),
                    or_(SelfEvalModel.status != "draft", SelfEvalModel.progress_grade != "not_started"),
                )
                .group_by(PeriodModel.id, PeriodModel.period_code, PeriodModel.end_date)
                .order_by(PeriodModel.end_date, PeriodModel.id)
            )
        ).all()
        personal.attainment_history = [CountByNameSchema(name=row.period_code, value=round(row.reached * 100 / row.total)) for row in history]

    @staticmethod
    def _distribution(values: Iterable[str]) -> list[CountByNameSchema]:
        return [CountByNameSchema(name=name, value=count) for name, count in sorted(Counter(values).items())]

    @staticmethod
    def _signed_by_day(contracts: Sequence[Row]) -> list[CountByNameSchema]:
        """按双签完成日累计签订数；无签订时间的历史行不参与趋势。"""
        timezone = ZoneInfo(settings.TIMEZONE)
        signed_days: Counter[str] = Counter(
            row.signed_time.astimezone(timezone).date().isoformat() for row in contracts if row.sign_status == SIGN_BOTH and row.signed_time
        )
        return [CountByNameSchema(name=day, value=count) for day, count in sorted(signed_days.items())]

    @staticmethod
    def _workbench_cycle(schedule: Sequence[Row], contracts: Sequence[Row]) -> list[DashboardCycleStageSchema]:
        result: list[DashboardCycleStageSchema] = []
        for code, name, keywords in CYCLE_STAGES:
            rows = [row for row in schedule if any(keyword in row.phase for keyword in keywords)]
            if code == "target_setting":
                rows = [row for row in rows if not any(term in row.task_name for term in ("审批", "初审"))]
            elif code == "contract_approval":
                rows += [row for row in schedule if "审批" not in row.phase and "目标制定" in row.phase and any(term in row.task_name for term in ("审批", "初审"))]
            status = _derive_process_status([row.status for row in rows])
            available = bool(rows)
            if code == "contract_approval":
                approvals = [row.approval_status for row in contracts if row.approval_status != STATUS_DRAFT]
                available = available or bool(approvals)
                if any(value in IN_APPROVAL_STATUSES for value in approvals):
                    status = "current"
                elif approvals and all(value == STATUS_CEO_APPROVED for value in approvals):
                    status = "done"
            if code == "contract_signing":
                signing = [row.sign_status for row in contracts if row.approval_status == STATUS_CEO_APPROVED or row.sign_status != SIGN_UNSIGNED]
                available = available or bool(signing)
                if signing:
                    if all(value == SIGN_BOTH for value in signing):
                        status = "done"
                    elif any(value != SIGN_UNSIGNED for value in signing):
                        status = "current"
                    else:
                        status = "pending"
            result.append(
                DashboardCycleStageSchema(
                    code=code,
                    name=name,
                    status=status,
                    available=available,
                    deadline=max((row.end_date for row in rows if row.end_date), default=None),
                )
            )
        return result

    async def get_todos(self, limit: int) -> TodoListSchema:
        """当前用户待办列表；`total` 为未截断总数，`limit` 只截断明细。"""
        self._require_user_id()
        role_codes = await get_user_role_codes(self.auth, self.db)
        total, items = await self._load_todos(limit=limit, role_codes=role_codes)
        return TodoListSchema(total=total, items=items)

    def _require_user_id(self) -> int:
        """取当前登录人 ID，未登录直接抛 401 业务异常。"""
        user = self.auth.user
        if not user or not user.id:
            raise CustomException(msg="未登录", code=RET.UNAUTHORIZED.code)
        return user.id

    async def _scope(self, module: str | None, period_id: int | None) -> list[int] | None:
        """按 `(module, period)` 记忆化部门范围，避免同一请求重复解析角色/授权表。"""
        key = (module, period_id)
        if key not in self._scope_cache:
            self._scope_cache[key] = await resolve_scope_dept_ids(self.auth, self.db, module, period_id)
        return self._scope_cache[key]

    async def _load_dept_name(self, dept_id: int | None) -> str:
        """按部门 ID 取部门名称；无部门或部门已删除时返回空串。"""
        if not dept_id:
            return ""
        stmt = select(DeptModel.name).where(DeptModel.id == dept_id, DeptModel.is_deleted.is_(False))
        return (await self.db.execute(stmt)).scalar_one_or_none() or ""

    async def _load_role_names(self, role_codes: set[str]) -> list[str]:
        """把角色码映射为 `sys_role.name`，查不到时回退角色码。"""
        if not role_codes:
            return []
        stmt = select(RoleModel.code, RoleModel.name).where(RoleModel.code.in_(role_codes), RoleModel.status == 0)
        name_by_code = {row.code: row.name for row in (await self.db.execute(stmt)).all()}
        return [name_by_code.get(code, code) for code in sorted(role_codes)]

    async def _load_current_period(self) -> tuple[int | None, str, str]:
        """取 `is_current=true` 的周期 id/编码/名称；未配置当前周期时返回 (None, "", "")。"""
        stmt = select(PeriodModel.id, PeriodModel.period_code, PeriodModel.name).where(PeriodModel.is_current.is_(True), PeriodModel.is_deleted.is_(False)).order_by(PeriodModel.id.desc()).limit(1)
        row = (await self.db.execute(stmt)).first()
        return (row.id, row.period_code, row.name) if row else (None, "", "")

    async def _load_contracts(self, period_id: int, scope: list[int] | None, is_admin: bool) -> Sequence[Row]:
        """当前周期合约（含草稿，与合约总表同口径）；非管理员额外放行本人作为甲/乙方的合约。"""
        stmt = select(
            ContractModel.id,
            ContractModel.dept_id,
            ContractModel.dept_name,
            ContractModel.approval_status,
            ContractModel.sign_status,
            ContractModel.signed_time,
            ContractModel.updated_time,
            ContractModel.party_a_id,
            ContractModel.party_b_id,
        ).where(ContractModel.period_id == period_id, ContractModel.is_deleted.is_(False))
        if scope is not None:
            access = ContractModel.dept_id.in_(scope)
            if not is_admin:
                user_id = self.auth.user.id
                access = or_(access, ContractModel.party_a_id == user_id, ContractModel.party_b_id == user_id)
            stmt = stmt.where(access)
        stmt = stmt.order_by(ContractModel.updated_time.desc(), ContractModel.id.desc())
        return (await self.db.execute(stmt)).all()

    async def _load_target_types(self, contract_ids: list[int]) -> list[CountByNameSchema]:
        """按指标类型数据库聚合；无合约时直接返回空，不发起全表扫描。"""
        if not contract_ids:
            return []
        stmt = (
            select(ContractTargetModel.index_type, func.count().label("total"))
            .where(ContractTargetModel.contract_id.in_(contract_ids), ContractTargetModel.is_deleted.is_(False))
            .group_by(ContractTargetModel.index_type)
            .order_by(func.count().desc(), ContractTargetModel.index_type.asc())
        )
        rows = (await self.db.execute(stmt)).all()
        return [CountByNameSchema(name=(row.index_type or "").strip(), value=int(row.total)) for row in rows]

    async def _load_dept_distribution(self, scope: list[int] | None) -> tuple[int, list[CountByNameSchema], list[CountByNameSchema]]:
        """考核部门总数 + 组织类型分布 + 体系分布（数据库 GROUP BY，一次查询取回三种口径）。"""
        stmt = (
            select(DeptProfileModel.dept_type, DeptProfileModel.system_name, func.count().label("total"))
            .join(DeptModel, DeptModel.id == DeptProfileModel.dept_id)
            .where(DeptProfileModel.is_deleted.is_(False), DeptModel.is_deleted.is_(False))
            .group_by(DeptProfileModel.dept_type, DeptProfileModel.system_name)
        )
        if scope is not None:
            stmt = stmt.where(DeptProfileModel.dept_id.in_(scope))
        rows = (await self.db.execute(stmt)).all()
        total = sum(int(row.total) for row in rows)
        types = Counter()
        systems = Counter()
        for row in rows:
            types[row.dept_type or ""] += int(row.total)
            systems[row.system_name or ""] += int(row.total)
        return total, self._counter_rows(types), self._counter_rows(systems)

    async def _load_completed_assessments(self, period_id: int, scope: list[int] | None) -> int:
        stmt = select(func.count(func.distinct(PerfSummaryModel.dept_id))).where(
            PerfSummaryModel.period_id == period_id,
            PerfSummaryModel.is_deleted.is_(False),
            PerfSummaryModel.status.in_(COMPLETED_SUMMARY_STATUSES),
        )
        if scope is not None:
            stmt = stmt.where(PerfSummaryModel.dept_id.in_(scope))
        return int(await self.db.scalar(stmt) or 0)

    async def _load_review_status(self, period_id: int, scope: list[int] | None) -> dict[str, int]:
        stmt = select(ScoreReviewModel.status, func.count().label("total")).where(
            ScoreReviewModel.period_id == period_id,
            ScoreReviewModel.is_deleted.is_(False),
        )
        if scope is not None:
            stmt = stmt.where(ScoreReviewModel.dept_id.in_(scope))
        rows = (await self.db.execute(stmt.group_by(ScoreReviewModel.status))).all()
        return {row.status: int(row.total) for row in rows}

    async def _load_schedule(self, period_id: int) -> Sequence[Row]:
        """当前周期全部排期任务；流程进度、逾期统计与近期排期共用一次查询结果。"""
        stmt = (
            select(
                ScheduleModel.id,
                ScheduleModel.phase,
                ScheduleModel.task_name,
                ScheduleModel.status,
                ScheduleModel.start_date,
                ScheduleModel.end_date,
                ScheduleModel.owner_role,
            )
            .where(ScheduleModel.period_id == period_id, ScheduleModel.is_deleted.is_(False))
            .order_by(ScheduleModel.sort_order.asc(), ScheduleModel.id.asc())
        )
        return (await self.db.execute(stmt)).all()

    @staticmethod
    def _upcoming_schedule(schedule: Sequence[Row], role_codes: set[str] | None) -> list[ScheduleItemSchema]:
        """未完成任务按截止日期升序取前 N 条；用户端优先取与本人角色相关的任务。

        若本人角色与任何排期责任角色都不相交（如签约甲方、人力BP），回落到全部排期，
        避免把「公司排期」误判为无权限。
        """
        rows = [row for row in schedule if row.status != SCHEDULE_COMPLETED]
        if role_codes:
            owners = {row.owner_role for row in rows if row.owner_role}
            if owners & role_codes:
                rows = [row for row in rows if not row.owner_role or row.owner_role in role_codes]
        rows.sort(key=lambda row: (row.end_date is None, row.end_date or row.start_date or date.max, row.id))
        return [
            ScheduleItemSchema(
                id=row.id,
                phase=row.phase,
                task_name=row.task_name,
                status=row.status,
                start_date=row.start_date,
                end_date=row.end_date,
                owner_role=row.owner_role,
            )
            for row in rows[:DASHBOARD_ITEM_LIMIT]
        ]

    @staticmethod
    def _counter_rows(counter: Counter[str]) -> list[CountByNameSchema]:
        return [CountByNameSchema(name=name, value=value) for name, value in sorted(counter.items(), key=lambda item: (-item[1], item[0]))]

    async def _load_todos(self, *, limit: int, role_codes: set[str]) -> tuple[int, list[TodoItemSchema]]:
        """待办聚合：通用引擎待办 + 各业务模块待办。

        业务模块（合约审批 / 指标变更 / 得分评审）都有自己的状态机，从不写 `biz_approval_*`，
        所以只查引擎表会恒为 0。引擎查询已排除 `BUSINESS_TODO_TYPES`，两条路径按类型互斥，
        总数相加不会重复计数；明细按剩余名额截断。
        """
        user_id = self._require_user_id()
        engine_total, engine_items = await self._load_engine_todos(limit=limit, role_codes=role_codes)
        biz_total, biz_items = await self._load_business_todos(limit=limit, role_codes=role_codes, user_id=user_id)
        items = [*engine_items, *biz_items][:limit]
        return engine_total + biz_total, items

    async def _load_business_todos(self, *, limit: int, role_codes: set[str], user_id: int) -> tuple[int, list[TodoItemSchema]]:
        """业务模块待办明细与总数（合约审批 / 指标变更 / 得分评审）。

        每类用 `count() over()` 一次取回总数与明细，替代原来的 count + 明细两次查询。
        """
        items: list[TodoItemSchema] = []
        total = 0

        contract_statuses = [status for role, status in CONTRACT_TODO_STATUS_BY_ROLE.items() if role in role_codes]
        if contract_statuses:
            conditions = [ContractModel.approval_status.in_(contract_statuses), ContractModel.is_deleted.is_(False)]
            # EMT 只能看到自己分管的合约（与 contract_service._assert_node_role 口径一致）
            if "emt" in role_codes:
                conditions.append(or_(ContractModel.approval_status != "pending_emt", ContractModel.emt_id == user_id))
            rows = (
                await self.db.execute(
                    select(ContractModel.id, ContractModel.dept_name, func.count().over().label("total"))
                    .where(*conditions)
                    .order_by(ContractModel.id.asc())
                    .limit(limit)
                )
            ).all()
            total += int(rows[0].total) if rows else 0
            items += [TodoItemSchema(type="contract", title=f"{row.dept_name} 经营合约审批", biz_id=row.id, path=TODO_PATH_BY_TYPE["contract"], deadline=None) for row in rows]

        index_statuses = [status for role, status in INDEX_TODO_STATUS_BY_ROLE.items() if role in role_codes]
        if index_statuses:
            conditions = [IndexChangeModel.status.in_(index_statuses), IndexChangeModel.is_deleted.is_(False)]
            rows = (
                await self.db.execute(
                    select(IndexChangeModel.id, IndexChangeModel.index_name, IndexChangeModel.change_type, func.count().over().label("total"))
                    .where(*conditions)
                    .order_by(IndexChangeModel.id.asc())
                    .limit(limit)
                )
            ).all()
            total += int(rows[0].total) if rows else 0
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
            rows = (
                await self.db.execute(
                    select(ScoreReviewModel.id, ScoreReviewModel.dept_name, func.count().over().label("total"))
                    .where(*conditions)
                    .order_by(ScoreReviewModel.id.asc())
                    .limit(limit)
                )
            ).all()
            total += int(rows[0].total) if rows else 0
            items += [TodoItemSchema(type="review", title=f"{row.dept_name} 得分评审", biz_id=row.id, path=TODO_PATH_BY_TYPE["review"], deadline=None) for row in rows]

        return total, items

    async def _load_engine_todos(self, *, limit: int, role_codes: set[str]) -> tuple[int, list[TodoItemSchema]]:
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
                ApprovalInstanceModel.biz_type.not_in(BUSINESS_TODO_TYPES),
                ApprovalNodeModel.status == NODE_PENDING,
                ApprovalNodeModel.is_deleted.is_(False),
                matched,
            )
            .order_by(ApprovalInstanceModel.submitted_at.asc(), ApprovalInstanceModel.id.asc())
            .limit(limit)
        )
        rows = (await self.db.execute(stmt)).all()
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
