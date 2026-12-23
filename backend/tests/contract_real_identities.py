"""真实库身份发现：26H2 周期、人员映射与职责持有人（不新建账号）。

供 `AI_INTEGRATION_PG=1` 的经营合约验收用例复用：挑选一个本期无合约、且有战略承接的
26H2 部门，取其真实的被考核人 / 分管EMT / 签约甲方 / 人力BP / 总裁办运营。
COO、CEO、财务在多数环境缺少角色绑定，由用例在**当前事务内临时绑定**需求指定的真实
人员（孔繁斌 / 于锋 / 财务中心负责人），事务回滚后不留痕；找不到人则跳过，不造账号。
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config.setting import settings
from app.core.base_schema import AuthSchema, CoreUserSchema
from app.modules.perf.contract.model import ContractModel
from app.modules.perf.org_mapping.model import PeriodRoleGrantModel
from app.modules.perf.org_mapping.schema import STRICT_PERIOD_CODE
from app.modules.perf.period.model import PeriodModel
from app.modules.perf.strategy.model import StrategyL2DeptModel, StrategyL2Model
from app.modules.perf.strategy.strategy_service import contract_strategy_rows
from app.modules.system.dept.model import DeptModel
from app.modules.system.role.model import RoleModel
from app.modules.system.user.model import UserModel, UserRolesModel


class RealIdentityUnavailable(RuntimeError):
    """真实库缺少验收所需的部门/人员映射，用例应跳过而不是造数据。"""


@dataclass
class RealActors:
    dept_id: int
    period_id: int
    strategy_count: int
    users: dict[str, tuple[int, str]]

    def auth(self, key: str, *, kind: str = "role", dept_id: int | None = None) -> AuthSchema:
        user_id, name = self.users[key]
        return AuthSchema(
            user=CoreUserSchema(id=user_id, name=name, dept_id=dept_id),
            identity={"kind": kind, "role_code": key, "dept_id": dept_id if kind == "dept" else None},
        )


@asynccontextmanager
async def opened_real_db(*, dept_name: str | None = None, require_strategy: bool = True) -> AsyncIterator[tuple[AsyncSession, RealActors]]:
    """打开真实库的单个事务：发现身份、临时绑定缺失角色，退出时统一回滚。

    `dept_name` 为空时按 26H2 映射自动挑选「有战略承接且本期无合约」的部门；
    传入部门名称时固定用该部门（它可能已有合约，由用例在事务内自行处理）。
    """
    engine = create_async_engine(settings.ASYNC_DB_URI)
    maker = async_sessionmaker(engine, expire_on_commit=False)
    async with maker() as db:
        await db.begin()
        try:
            from app.common.enums import RET
            from app.core.exceptions import CustomException
            from app.modules.perf.contract.workflow import require_contract_workflow

            try:
                await require_contract_workflow(db)
            except CustomException as exc:
                if exc.code == RET.CONFLICT.code:
                    raise RealIdentityUnavailable("真实库未发布经营合约审批流程（先执行 scripts.seed_workflows --apply）") from exc
                raise
            actors = (
                await discover_real_actors(db)
                if dept_name is None
                else await discover_dept_actors(db, dept_name, require_strategy=require_strategy)
            )
            for role_code in ("coo", "ceo"):
                await bind_role(db, role_code, actors.users[role_code][0])
            finance = actors.users.get("finance")
            if finance and finance[0]:
                await bind_role(db, "finance", finance[0])
            yield db, actors
        finally:
            await db.rollback()
    await engine.dispose()


async def _role_holder(db: AsyncSession, code: str) -> tuple[int, str] | None:
    row = (
        await db.execute(
            select(UserModel.id, UserModel.name)
            .select_from(UserModel)
            .join(UserRolesModel, UserRolesModel.user_id == UserModel.id)
            .join(RoleModel, RoleModel.id == UserRolesModel.role_id)
            .where(
                RoleModel.code == code,
                RoleModel.is_deleted.is_(False),  # noqa: E712
                UserModel.status == 0,
                UserModel.is_deleted.is_(False),  # noqa: E712
            )
            .order_by(UserModel.id)
            .limit(1)
        )
    ).first()
    return (row.id, row.name or "") if row else None


async def _user_by_username(db: AsyncSession, username: str) -> tuple[int, str] | None:
    row = (
        await db.execute(
            select(UserModel.id, UserModel.name).where(
                UserModel.username == username,
                UserModel.status == 0,
                UserModel.is_deleted.is_(False),  # noqa: E712
            )
        )
    ).first()
    return (row.id, row.name or "") if row else None


async def bind_role(db: AsyncSession, role_code: str, user_id: int) -> None:
    """在当前事务内临时绑定角色（回滚后失效），用于补齐环境缺失的 COO/CEO/财务持有人。"""
    role_id = await db.scalar(
        select(RoleModel.id).where(RoleModel.code == role_code, RoleModel.is_deleted.is_(False))  # noqa: E712
    )
    if role_id is None:
        raise RealIdentityUnavailable(f"角色缺失：{role_code}")
    exists = await db.scalar(select(UserRolesModel.user_id).where(UserRolesModel.user_id == user_id, UserRolesModel.role_id == role_id))
    if exists is None:
        db.add(UserRolesModel(user_id=user_id, role_id=role_id))
        await db.flush()


async def discover_real_actors(db: AsyncSession) -> RealActors:
    """按 26H2 映射挑选部门与人员；缺失即抛错，由用例转成 skip。"""
    period_id = await _enabled_period_id(db)
    rows = (
        await db.execute(
            select(RoleModel.duty_code, PeriodRoleGrantModel.dept_id, UserModel.id, UserModel.name)
            .select_from(PeriodRoleGrantModel)
            .join(RoleModel, RoleModel.id == PeriodRoleGrantModel.role_id)
            .join(UserModel, UserModel.id == PeriodRoleGrantModel.user_id)
            .where(
                PeriodRoleGrantModel.period_id == period_id,
                RoleModel.duty_code.in_(("dept_head", "emt", "contract_party_a", "hrbp")),
                RoleModel.is_deleted.is_(False),  # noqa: E712
                UserModel.status == 0,
                UserModel.is_deleted.is_(False),  # noqa: E712
            )
        )
    ).all()
    by_dept: dict[int, dict[str, tuple[int, str]]] = {}
    for duty, dept_id, user_id, name in rows:
        by_dept.setdefault(dept_id, {})[duty] = (user_id, name or "")

    contracted = set(
        (
            await db.execute(
                select(ContractModel.dept_id).where(
                    ContractModel.period_id == period_id,
                    ContractModel.is_deleted.is_(False),  # noqa: E712
                )
            )
        )
        .scalars()
        .all()
    )
    strategy_depts = set(
        (
            await db.execute(
                select(StrategyL2DeptModel.dept_id).where(
                    StrategyL2DeptModel.relation == "contract",
                    StrategyL2DeptModel.is_deleted.is_(False),  # noqa: E712
                )
            )
        )
        .scalars()
        .all()
    ) | set(
        (
            await db.execute(
                select(StrategyL2Model.dept_id).where(
                    StrategyL2Model.dept_id.is_not(None),
                    StrategyL2Model.status == "active",
                    StrategyL2Model.is_deleted.is_(False),  # noqa: E712
                )
            )
        )
        .scalars()
        .all()
    )

    candidates = sorted(dept_id for dept_id, duties in by_dept.items() if {"dept_head", "emt", "contract_party_a"} <= duties.keys() and dept_id not in contracted and dept_id in strategy_depts)
    if not candidates:
        raise RealIdentityUnavailable("没有可用于验收的 26H2 部门（需有战略承接且本期无合约）")

    return await _actors_for_dept(db, candidates[0], period_id)


async def discover_dept_actors(db: AsyncSession, dept_name: str, *, require_strategy: bool = True) -> RealActors:
    """固定部门（例如 AI创新中心）的真实编制身份；该部门允许已有合约。"""
    period_id = await _enabled_period_id(db)
    dept_id = await db.scalar(
        select(DeptModel.id).where(
            DeptModel.name == dept_name,
            DeptModel.is_deleted.is_(False),  # noqa: E712
        )
    )
    if dept_id is None:
        raise RealIdentityUnavailable(f"真实库缺少部门：{dept_name}")
    return await _actors_for_dept(db, dept_id, period_id, require_strategy=require_strategy)


async def _enabled_period_id(db: AsyncSession) -> int:
    period_id = await db.scalar(
        select(PeriodModel.id).where(
            PeriodModel.period_code == STRICT_PERIOD_CODE,
            PeriodModel.status == 0,
            PeriodModel.is_deleted.is_(False),  # noqa: E712
        )
    )
    if period_id is None:
        raise RealIdentityUnavailable("真实库缺少启用的 26H2 周期")
    return period_id


async def _actors_for_dept(db: AsyncSession, dept_id: int, period_id: int, *, require_strategy: bool = True) -> RealActors:
    """按部门读取周期责任人与各职能角色持有人；缺失即抛错，由用例转成 skip。"""
    rows = (
        await db.execute(
            select(RoleModel.duty_code, UserModel.id, UserModel.name)
            .select_from(PeriodRoleGrantModel)
            .join(RoleModel, RoleModel.id == PeriodRoleGrantModel.role_id)
            .join(UserModel, UserModel.id == PeriodRoleGrantModel.user_id)
            .where(
                PeriodRoleGrantModel.period_id == period_id,
                PeriodRoleGrantModel.dept_id == dept_id,
                RoleModel.duty_code.in_(("dept_head", "emt", "contract_party_a", "hrbp")),
                RoleModel.is_deleted.is_(False),  # noqa: E712
                UserModel.status == 0,
                UserModel.is_deleted.is_(False),  # noqa: E712
            )
        )
    ).all()
    by_duty = {duty: (user_id, name or "") for duty, user_id, name in rows}
    missing = {"dept_head", "emt", "contract_party_a"} - by_duty.keys()
    if missing:
        raise RealIdentityUnavailable(f"部门 {dept_id} 缺少 26H2 责任人：{'、'.join(sorted(missing))}")

    users: dict[str, tuple[int, str]] = {
        "dept_head": by_duty["dept_head"],
        "emt": by_duty["emt"],
        # 签约甲方与分管 EMT 是同一人的独立角色身份（26H2 映射两者同人）
        "contract_party_a": by_duty["contract_party_a"],
        "hrbp": by_duty.get("hrbp", (0, "")),
        "president_office_ops": await _role_holder(db, "president_office_ops") or (0, ""),
        "coo": await _role_holder(db, "coo") or await _user_by_username(db, "2") or (0, ""),
        "ceo": await _role_holder(db, "ceo") or await _user_by_username(db, "1") or (0, ""),
        "finance": await _role_holder(db, "finance") or (0, ""),
        "strategy_admin": await _role_holder(db, "strategy_admin") or (0, ""),
    }
    for key in ("president_office_ops", "coo", "ceo"):
        if not users[key][0]:
            raise RealIdentityUnavailable(f"真实库缺少 {key} 持有人")
    if not users["hrbp"][0]:
        users.pop("hrbp")

    dept = await db.get(DeptModel, dept_id)
    period = await db.get(PeriodModel, period_id)
    year = period.start_date.year if period and period.start_date else None
    strategy_count = len((await db.execute(contract_strategy_rows(dept_id, dept.name, year))).all())
    if require_strategy and strategy_count == 0:
        raise RealIdentityUnavailable(f"{dept.name} 没有战略承接行")

    return RealActors(dept_id=dept_id, period_id=period_id, strategy_count=strategy_count, users=users)
