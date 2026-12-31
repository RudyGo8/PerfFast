"""绩效工作台 · 业务聚合。

工作台一次返回欢迎区、KPI、快捷入口、待办与流程进度 5 个区块。查询全部集中在本文件，
统一在请求会话（`self.db`）上顺序执行：`AsyncSession` 不支持并发执行，而每个 `gather`
分支各开独立会话会让单个工作台请求同时占用十余条数据库连接，并发时先耗尽连接池、
再互相等待。顺序执行把这些连接压回一条，单条查询仍是毫秒级，总延迟反而更稳。

治理点：
- 角色码、部门范围、周期授权在同一请求内被多处复用，由 `scope` 的请求级缓存命中；
- 合约数与待评分用一条语句的两个标量子查询取回；
- 业务待办（合约 / 指标变更 / 得分评审）用 `count() over()` 一条语句同时取总数与明细。

数据源：
- 待办 / 待我审批：`biz_approval_instance` + `biz_approval_node`，只取实例当前待处理节点；
- 流程进度：`合约审批` 取 `biz_approval_instance`（该表无 period_id，反映全部合约审批的总体状态），
  其余阶段取 `biz_schedule` 当前周期任务状态；没有数据源的阶段一律标 `pending`，不臆造进度；
- 合约数：`biz_contract` 当前周期内全部合约数（含草稿，与合约总表同口径，按 MODULE_CONTRACT 范围过滤）；
- 待评分：`biz_score_review` 当前周期内未 `finalized` 的记录数（同范围过滤）。
  两者都按真实表统计；当前周期无数据时返回 0 而不是假值（旧系统此处是硬编码 mock，见看板 §3.1 D9）。
- 评价完成率：`biz_perf_summary` 当前周期、当前身份可见范围内的部门行，
  状态属于 `EVALUATED_SUMMARY_STATUSES` 记为已生效（与智析概览共用同一查询与计数）。
"""

from collections import Counter
from collections.abc import Iterable, Sequence
from datetime import date, datetime
from typing import Final
from zoneinfo import ZoneInfo

from sqlalchemy import Row, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import RET
from app.config.setting import settings
from app.core.admin import has_admin_privilege
from app.core.base_schema import AuthSchema
from app.core.exceptions import CustomException
from app.modules.perf.analytics_ai.context import load_summary_rows, status_counts
from app.modules.perf.approval.model import ApprovalInstanceModel
from app.modules.perf.constants import (
    APPROVAL_APPROVED,
    APPROVAL_PENDING,
    MODULE_CONTRACT,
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
from app.modules.perf.inbox.constants import KIND_TODO
from app.modules.perf.inbox.service import InboxService
from app.modules.perf.org.scope import get_user_role_codes, resolve_scope_dept_ids
from app.modules.perf.period.model import PeriodModel, ScheduleModel
from app.modules.perf.review.model import ScoreReviewModel, SelfEvalModel
from app.modules.perf.review.schema import SELF_EVAL_EDITABLE_STATUSES
from app.modules.perf.review.service import ReviewService
from app.modules.system.dept.model import DeptModel
from app.modules.system.role.model import RoleModel

from .dashboard_schema import (
    CountByNameSchema,
    DashboardCycleStageSchema,
    DashboardOutSchema,
    DeptSigningSchema,
    KpiItemSchema,
    ProcessStageSchema,
    ProcessStatus,
    QuickLinkSchema,
    TodoItemSchema,
    TodoListSchema,
    WelcomeSchema,
    WorkbenchAdminSchema,
    WorkbenchPersonalSchema,
    WorkbenchSchema,
)

# 工作台只展示前 5 条待办，完整列表走 GET /perf/todos
DASHBOARD_TODO_LIMIT: Final = 5

# 快捷入口固定 8 项，顺序与旧系统工作台一致；实际返回按登录人权限过滤
QUICK_LINKS: Final[tuple[tuple[str, str, str], ...]] = (
    ("经营合约", "/contract/my", "module_perf:contract:query"),
    ("指标自评", "/review/self", "module_perf:review:query"),
    ("得分评审", "/review/score", "module_perf:review:query"),
    ("季度监控", "/strategy/tracking", "module_perf:strategy:query"),
    ("数据合集", "/ops/data-collection", "module_perf:demand:query"),
    ("编辑者授权", "/ops/editor-auth", "module_perf:editor_auth:query"),
    ("战略指标库", "/index/library", "module_perf:index:query"),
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

# 未登记详情页的待办（引擎实例等）回落到工作台
DEFAULT_TODO_PATH: Final = "/dashboard"


def _schedule_overdue(row: Row, today: date) -> bool:
    return bool(
        row.end_date and row.end_date < today and row.status != SCHEDULE_COMPLETED
    )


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


def _build_process(
    schedule_rows: list[tuple[str, str]], contract_approval_status: ProcessStatus
) -> list[ProcessStageSchema]:
    """按数据源归并阶段状态，生成固定顺序的 6 阶段进度。"""
    process: list[ProcessStageSchema] = []
    for code, name, keywords in PROCESS_STAGES:
        if keywords is None:
            status = contract_approval_status
        else:
            statuses = [
                status
                for phase, status in schedule_rows
                if any(keyword in (phase or "") for keyword in keywords)
            ]
            status = _derive_process_status(statuses)
        process.append(ProcessStageSchema(code=code, name=name, status=status))
    return process


def workbench_brief(period: str, kpis: list[KpiItemSchema]) -> str:
    """工作台与助手共用同一组授权 KPI，空值不计为零。"""
    values = {row.key: row.value for row in kpis}
    lines = []
    for row in kpis:
        if row.value is None:
            continue
        value = round(row.value, 1)
        lines.append(f"{row.label} {value:g}{row.unit}")
    answer = (
        (f"{period}｜" if period else "")
        + ("，".join(lines) or "暂无工作台数据")
        + "。"
    )
    if values.get("pending_review"):
        answer += "请优先处理待审批事项。"
    elif values.get("overdue"):
        answer += "请在工作排期中核对逾期任务。"
    elif values.get("my_todos"):
        answer += "请查看我的待办。"
    elif values.get("signing_rate") is not None and values["signing_rate"] < 100:
        answer += "可在合约总表查看未签约部门。"
    return answer


class DashboardService:
    """绩效工作台服务：聚合 5 区块数据与待办列表。"""

    def __init__(self, auth: AuthSchema, db: AsyncSession) -> None:
        self.auth = auth
        self.db = db

    async def get_dashboard(self) -> DashboardOutSchema:
        """组装工作台 5 个区块（KPI / 快捷入口 / 待办 / 流程进度 / 欢迎区）。"""
        self._require_user_id()

        # 全部只读查询都落在请求会话上顺序执行：同一 AsyncSession 不支持并发，
        # 而按查询各开一条会话会让单个请求占用十余条连接，20 并发时直接打满连接池。
        role_codes = await get_user_role_codes(self.auth, self.db)
        dept_name = await self._load_dept_name(self.db, self.auth.user.dept_id)
        period_id, period_code, period_name = await self._load_current_period(self.db)
        schedule_rows = await self._load_schedule_statuses(self.db)
        contract_approval_statuses = await self._load_contract_approval_statuses(
            self.db
        )
        role_names = await self._load_role_names(self.db, role_codes)
        inbox = InboxService(self.auth, self.db, role_codes=role_codes)
        todo_total, todo_items = await self._load_todos(
            inbox, limit=DASHBOARD_TODO_LIMIT
        )
        # 待我审批只取审批引擎子集；我的待办含业务表投影的全部个人待办。
        pending_review = await inbox.count_approval_todo()
        workbench = await self._load_workbench(
            self.db, period_id, period_code, role_codes
        )
        overdue, signing_rate, evaluation_rate = self._kpi_from_workbench(workbench)

        kpis = [
            KpiItemSchema(
                key="my_todos", label="我的待办", value=todo_total, unit="项"
            ),
            KpiItemSchema(
                key="pending_review", label="待我审批", value=pending_review, unit="项"
            ),
            KpiItemSchema(key="overdue", label="逾期任务", value=overdue, unit="项"),
            KpiItemSchema(
                key="signing_rate", label="合约签约率", value=signing_rate, unit="%"
            ),
            KpiItemSchema(
                key="evaluation_rate",
                label="评价完成率",
                value=evaluation_rate,
                unit="%",
            ),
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
            brief=workbench_brief(period_code or "", kpis),
            quick_links=self._build_quick_links(),
            todos=TodoListSchema(total=todo_total, items=todo_items),
            process=_build_process(
                schedule_rows, _derive_approval_status(contract_approval_statuses)
            ),
            workbench=workbench,
        )

    async def _load_workbench(
        self,
        db: AsyncSession,
        period_id: int | None,
        period_code: str,
        role_codes: set[str],
    ) -> WorkbenchSchema:
        user = self.auth.user
        is_admin = has_admin_privilege(self.auth)
        result = WorkbenchSchema(audience="admin" if is_admin else "personal")
        scope = await resolve_scope_dept_ids(self.auth, db, MODULE_CONTRACT, period_id)
        if not is_admin:
            # 仅展示已获授权的部门；会话身份仍以服务端为准。
            department_ids = set(scope or ())
            if user.dept_id:
                department_ids.add(user.dept_id)
            if department_ids:
                result.departments = list(
                    (
                        await db.scalars(
                            select(DeptModel.name)
                            .where(
                                DeptModel.id.in_(department_ids),
                                DeptModel.is_deleted.is_(False),
                            )
                            .order_by(DeptModel.name)
                        )
                    ).all()
                )
        if period_id is None:
            return result

        permissions = set(self.auth.permissions)
        can_contract = is_admin or "module_perf:contract:query" in permissions
        can_review = is_admin or "module_perf:review:query" in permissions
        contract_conditions = [
            ContractModel.period_id == period_id,
            ContractModel.is_deleted.is_(False),
        ]
        can_schedule = is_admin or "module_perf:schedule:query" in permissions
        schedule_rows = (
            (
                await db.execute(
                    select(
                        ScheduleModel.phase,
                        ScheduleModel.task_name,
                        ScheduleModel.status,
                        ScheduleModel.end_date,
                    ).where(
                        ScheduleModel.period_id == period_id,
                        ScheduleModel.is_deleted.is_(False),
                    )
                )
            ).all()
            if can_schedule
            else []
        )
        contracts = []
        if can_contract:
            query = select(
                ContractModel.id,
                ContractModel.dept_id,
                ContractModel.dept_name,
                ContractModel.approval_status,
                ContractModel.sign_status,
                ContractModel.signed_time,
                ContractModel.party_a_id,
                ContractModel.party_b_id,
            ).where(*contract_conditions)
            if scope is not None:
                dept_access = ContractModel.dept_id.in_(scope)
                if not is_admin:
                    dept_access = or_(
                        dept_access,
                        ContractModel.party_a_id == user.id,
                        ContractModel.party_b_id == user.id,
                    )
                query = query.where(dept_access)
            contracts = (await db.execute(query)).all()
        today = datetime.now(ZoneInfo(settings.TIMEZONE)).date()
        result.cycle = self._workbench_cycle(schedule_rows, contracts, today=today)
        if is_admin:
            result.admin = WorkbenchAdminSchema(
                overdue_schedule=(
                    sum(_schedule_overdue(row, today) for row in schedule_rows)
                    if can_schedule
                    else None
                ),
            )
            if can_contract:
                result.admin.contract_status = self._distribution(
                    row.approval_status for row in contracts
                )
                result.admin.pending_contract_approvals = sum(
                    row.approval_status in IN_APPROVAL_STATUSES for row in contracts
                )
                by_dept: dict[int, DeptSigningSchema] = {}
                signed_days: Counter[str] = Counter()
                for row in contracts:
                    dept = by_dept.setdefault(
                        row.dept_id,
                        DeptSigningSchema(
                            dept_id=row.dept_id, name=row.dept_name, signed=0, total=0
                        ),
                    )
                    dept.total += 1
                    if row.sign_status == SIGN_BOTH:
                        dept.signed += 1
                        if row.signed_time:
                            signed_days[
                                row.signed_time.astimezone(ZoneInfo(settings.TIMEZONE))
                                .date()
                                .isoformat()
                            ] += 1
                result.admin.dept_signing = sorted(
                    by_dept.values(),
                    key=lambda row: (-row.signed / row.total, row.name, row.dept_id),
                )
                result.admin.signed_by_day = [
                    CountByNameSchema(name=day, value=count)
                    for day, count in sorted(signed_days.items())
                ]
                target_types = await db.scalars(
                    select(ContractTargetModel.index_type).where(
                        ContractTargetModel.contract_id.in_(
                            [row.id for row in contracts]
                        ),
                        ContractTargetModel.is_deleted.is_(False),
                    )
                )
                result.admin.target_types = self._distribution(
                    value.strip() if value else "" for value in target_types
                )
            if can_review:
                review_scope = await resolve_scope_dept_ids(
                    self.auth, db, period_id=period_id
                )
                query = select(ScoreReviewModel.status).where(
                    ScoreReviewModel.period_id == period_id,
                    ScoreReviewModel.is_deleted.is_(False),
                )
                if review_scope is not None:
                    query = query.where(ScoreReviewModel.dept_id.in_(review_scope))
                result.admin.score_status = self._distribution(await db.scalars(query))
                counts = status_counts(
                    await load_summary_rows(self.auth, db, period_id=period_id)
                )
                result.admin.evaluation_total = counts.total
                result.admin.evaluation_effective = counts.effective
            return result

        result.personal = WorkbenchPersonalSchema()
        if can_contract:
            result.personal.contracts = len(contracts)
            result.personal.pending_sign = sum(
                (row.sign_status == SIGN_INITIATED and row.party_b_id == user.id)
                or (row.sign_status == SIGN_PARTY_B and row.party_a_id == user.id)
                for row in contracts
            )
        if can_review and user.dept_id:
            await self._load_personal_review(
                db, period_id, period_code, user.dept_id, result.personal
            )
        return result

    async def _load_personal_review(
        self,
        db: AsyncSession,
        period_id: int,
        period_code: str,
        dept_id: int,
        personal: WorkbenchPersonalSchema,
    ) -> None:
        # 自评页已经统一裁剪部门权限，并合并合约指标与已保存的自评。
        try:
            evaluation = await ReviewService(self.auth, db).list_self_eval(
                period_code, dept_id
            )
        except CustomException as exc:
            if exc.code != RET.FORBIDDEN.code:
                raise
            return
        if evaluation.dept_id != dept_id:
            return

        items = [item for group in evaluation.groups for item in group.items]
        personal.pending_evaluation = sum(
            item.status in SELF_EVAL_EDITABLE_STATUSES for item in items
        )
        personal.attainment = self._distribution(
            item.progress_grade
            for item in items
            if item.id is not None
            and (item.status != "draft" or item.progress_grade != "not_started")
        )
        history = (
            await db.execute(
                select(
                    PeriodModel.period_code,
                    func.count().label("total"),
                    func.count()
                    .filter(SelfEvalModel.progress_grade.in_(("completed", "exceeded")))
                    .label("reached"),
                )
                .join(SelfEvalModel, SelfEvalModel.period_id == PeriodModel.id)
                .where(
                    PeriodModel.is_deleted.is_(False),
                    PeriodModel.end_date.is_not(None),
                    PeriodModel.end_date
                    <= select(PeriodModel.end_date)
                    .where(PeriodModel.id == period_id)
                    .scalar_subquery(),
                    SelfEvalModel.dept_id == dept_id,
                    SelfEvalModel.is_deleted.is_(False),
                    or_(
                        SelfEvalModel.status != "draft",
                        SelfEvalModel.progress_grade != "not_started",
                    ),
                )
                .group_by(PeriodModel.id, PeriodModel.period_code, PeriodModel.end_date)
                .order_by(PeriodModel.end_date, PeriodModel.id)
            )
        ).all()
        personal.attainment_history = [
            CountByNameSchema(
                name=row.period_code, value=round(row.reached * 100 / row.total)
            )
            for row in history
        ]

    @staticmethod
    def _distribution(values: Iterable[str]) -> list[CountByNameSchema]:
        return [
            CountByNameSchema(name=name, value=count)
            for name, count in sorted(Counter(values).items())
        ]

    @staticmethod
    def _workbench_cycle(
        schedule_rows: Sequence[Row],
        contracts: Sequence[Row],
        *,
        today: date | None = None,
    ) -> list[DashboardCycleStageSchema]:
        today = today or datetime.now(ZoneInfo(settings.TIMEZONE)).date()
        stages = (
            ("target_setting", "目标制定", ("目标制定",)),
            ("contract_approval", "审批", ("审批",)),
            ("contract_signing", "签约", ("签约", "签署")),
            ("supervision", "过程监督", ("过程跟踪", "过程监督")),
            ("evaluation", "考核评价", ("自评", "评审", "汇总", "考核评价")),
        )
        result: list[DashboardCycleStageSchema] = []
        for code, name, keywords in stages:
            rows = [
                row
                for row in schedule_rows
                if any(keyword in row.phase for keyword in keywords)
            ]
            if code == "target_setting":
                rows = [
                    row
                    for row in rows
                    if not any(term in row.task_name for term in ("审批", "初审"))
                ]
            elif code == "contract_approval":
                rows += [
                    row
                    for row in schedule_rows
                    if "审批" not in row.phase
                    and "目标制定" in row.phase
                    and any(term in row.task_name for term in ("审批", "初审"))
                ]
            status = _derive_process_status([row.status for row in rows])
            completed = sum(row.status == SCHEDULE_COMPLETED for row in rows)
            total = len(rows)
            if code == "contract_approval":
                approvals = [
                    row.approval_status
                    for row in contracts
                    if row.approval_status != STATUS_DRAFT
                ]
                # 合约状态覆盖排期进度时，分子与分母同步切到同一批合约。
                if approvals:
                    approved = approvals.count(STATUS_CEO_APPROVED)
                    in_review = any(
                        value in IN_APPROVAL_STATUSES for value in approvals
                    )
                    if in_review or approved == len(approvals) or not rows:
                        completed, total = approved, len(approvals)
                    if in_review:
                        status = "current"
                    elif approved == len(approvals):
                        status = "done"
            if code == "contract_signing":
                signing = [
                    row.sign_status
                    for row in contracts
                    if row.approval_status == STATUS_CEO_APPROVED
                    or row.sign_status != SIGN_UNSIGNED
                ]
                if signing:
                    completed, total = signing.count(SIGN_BOTH), len(signing)
                    if completed == total:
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
                    available=total > 0,
                    completed_count=completed,
                    total_count=total,
                    overdue=status != "done"
                    and any(_schedule_overdue(row, today) for row in rows),
                    deadline=max(
                        (row.end_date for row in rows if row.end_date), default=None
                    ),
                )
            )
        return result

    async def get_todos(self, limit: int) -> TodoListSchema:
        """当前用户待办列表；`total` 为未截断总数，`limit` 只截断明细。"""
        self._require_user_id()
        role_codes = await get_user_role_codes(self.auth, self.db)
        inbox = InboxService(self.auth, self.db, role_codes=role_codes)
        total, items = await self._load_todos(inbox, limit=limit)
        return TodoListSchema(total=total, items=items)

    def _require_user_id(self) -> int:
        """取当前登录人 ID，未登录直接抛 401 业务异常。"""
        user = self.auth.user
        if not user or not user.id:
            raise CustomException(msg="未登录", code=RET.UNAUTHORIZED.code)
        return user.id

    def _build_quick_links(self) -> list[QuickLinkSchema]:
        """按 `auth.permissions` 过滤快捷入口；超管与通配权限放行全部。"""
        permissions = set(self.auth.permissions or [])
        allow_all = (
            has_admin_privilege(self.auth)
            or "*" in permissions
            or "*:*:*" in permissions
        )
        return [
            QuickLinkSchema(title=title, path=path, perm=perm)
            for title, path, perm in QUICK_LINKS
            if allow_all or perm in permissions
        ]

    async def _load_dept_name(self, db: AsyncSession, dept_id: int | None) -> str:
        """按部门 ID 取部门名称；无部门或部门已删除时返回空串。"""
        if not dept_id:
            return ""
        stmt = select(DeptModel.name).where(
            DeptModel.id == dept_id, DeptModel.is_deleted.is_(False)
        )
        return (await db.execute(stmt)).scalar_one_or_none() or ""

    async def _load_role_names(
        self, db: AsyncSession, role_codes: set[str]
    ) -> list[str]:
        """把角色码映射为 `sys_role.name`，查不到时回退角色码。"""
        if not role_codes:
            return []
        stmt = select(RoleModel.code, RoleModel.name).where(
            RoleModel.code.in_(role_codes), RoleModel.status == 0
        )
        name_by_code = {row.code: row.name for row in (await db.execute(stmt)).all()}
        return [name_by_code.get(code, code) for code in sorted(role_codes)]

    async def _load_current_period(
        self, db: AsyncSession
    ) -> tuple[int | None, str, str]:
        """取 `is_current=true` 的周期 id/编码/名称；未配置当前周期时返回 (None, "", "")。"""
        stmt = (
            select(PeriodModel.id, PeriodModel.period_code, PeriodModel.name)
            .where(PeriodModel.is_current.is_(True), PeriodModel.is_deleted.is_(False))
            .order_by(PeriodModel.id.desc())
            .limit(1)
        )
        row = (await db.execute(stmt)).first()
        return (row.id, row.period_code, row.name) if row else (None, "", "")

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

    async def _load_todos(
        self, inbox: InboxService, *, limit: int
    ) -> tuple[int, list[TodoItemSchema]]:
        """待办统一走 `perf/inbox`：与待办中心列表使用同一查询构造与权限口径。

        业务模块（合约审批 / 合约签署 / 指标变更 / 得分评审）由业务适配器投影，
        通用引擎由引擎来源投影，已接入引擎的单据按实例和任务计数。
        总数取未截断值，明细只取前 `limit` 条。
        """
        page = await inbox.page(KIND_TODO, page_no=1, page_size=limit)
        items = [
            TodoItemSchema(
                type=item.biz_type,
                title=item.title,
                biz_id=item.biz_id,
                path=item.detail_path or DEFAULT_TODO_PATH,
                deadline=None,
                biz_type_label=item.biz_type_label,
                dept_name=item.dept_name or "",
                status_label=item.status_label,
                submitted_at=item.submitted_at,
                category="approval" if item.instance_id is not None else "other",
            )
            for item in page.items
        ]
        return page.total, items

    @staticmethod
    def _kpi_from_workbench(
        workbench: WorkbenchSchema,
    ) -> tuple[int | None, float | None, float | None]:
        """从工作台统计派生「逾期任务」「合约签约率」「评价完成率」；无统计口径时返回 None。

        签约率按当前身份可见的签约范围合计计算（已签约 / 合约数），与部门签约进度图同源；
        评价完成率 = 已生效部门 / 本周期纳入统计的部门，与智析概览同源；
        没有该口径（个人视图或未授权）时不臆造数值。
        """
        stats = workbench.admin
        if stats is None:
            return None, None, None
        signing = stats.dept_signing
        rate: float | None = None
        if signing is not None:
            total = sum(row.total for row in signing)
            signed = sum(row.signed for row in signing)
            rate = round(signed * 100 / total, 1) if total else 0.0
        evaluation: float | None = None
        if stats.evaluation_total:
            evaluation = round(
                (stats.evaluation_effective or 0) * 100 / stats.evaluation_total, 1
            )
        return stats.overdue_schedule, rate, evaluation
