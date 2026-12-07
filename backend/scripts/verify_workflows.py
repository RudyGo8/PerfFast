"""只读校验标准业务流程是否可运行（部署激活时执行）。

对每个标准流程检查：定义存在且启用、恰有一个已发布版本、文档校验通过、
节点处理人可解析。USER 处理人按目标库账号检查；ROLE 处理人检查启用持有人；
PERIOD_ROLE 检查当前考核周期的部门授权，并列出缺少授权的部门（提示，不阻断）。
"""

from __future__ import annotations

import argparse
import asyncio
import os

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import async_db_session, create_async_engine_and_session
from app.modules.perf.approval.model import WorkflowDefinitionModel, WorkflowVersionModel
from app.modules.perf.approval.workflow_constants import (
    DEFINITION_ENABLED,
    HANDLER_DEPT_ROLE,
    HANDLER_PERIOD_ROLE,
    HANDLER_ROLE,
    HANDLER_USER,
    VERSION_PUBLISHED,
)
from app.modules.perf.approval.workflow_schema import WorkflowDefinitionDocument
from app.modules.perf.approval.workflow_validation import validate_definition
from app.modules.perf.constants import PERIOD_MAPPED_ROLES
from app.modules.perf.contract.workflow import CONTRACT_WORKFLOW_CODE, contract_chain_issues
from app.modules.perf.org_mapping.model import PeriodRoleGrantModel
from app.modules.perf.period.model import PeriodModel
from app.modules.system.dept.model import DeptModel
from app.modules.system.menu.model import MenuModel  # noqa: F401  RoleModel 关系映射依赖
from app.modules.system.position.model import PositionModel  # noqa: F401  UserModel 关系映射依赖
from app.modules.system.role.model import RoleModel
from app.modules.system.user.model import UserModel, UserRolesModel
from scripts.workflow_templates import STANDARD_CODES


async def _active_role(db: AsyncSession, code: str) -> RoleModel | None:
    return await db.scalar(
        select(RoleModel).where(
            RoleModel.code == code,
            RoleModel.status == 0,
            RoleModel.is_deleted.is_(False),  # noqa: E712
        )
    )


async def _active_users(db: AsyncSession, user_ids: list[int]) -> set[int]:
    if not user_ids:
        return set()
    return set(
        (
            await db.execute(
                select(UserModel.id).where(
                    UserModel.id.in_(user_ids),
                    UserModel.status == 0,
                    UserModel.is_deleted.is_(False),  # noqa: E712
                )
            )
        ).scalars()
    )


async def _role_holders(db: AsyncSession, role_id: int) -> list[int]:
    return list(
        (
            await db.execute(
                select(UserModel.id)
                .join(UserRolesModel, UserRolesModel.user_id == UserModel.id)
                .where(
                    UserRolesModel.role_id == role_id,
                    UserModel.status == 0,
                    UserModel.is_deleted.is_(False),  # noqa: E712
                )
            )
        ).scalars()
    )


async def _period_holder_depts(db: AsyncSession, period_id: int, role_id: int) -> set[int]:
    return set(
        (
            await db.execute(
                select(PeriodRoleGrantModel.dept_id)
                .join(UserModel, UserModel.id == PeriodRoleGrantModel.user_id)
                .where(
                    PeriodRoleGrantModel.period_id == period_id,
                    PeriodRoleGrantModel.role_id == role_id,
                    UserModel.status == 0,
                    UserModel.is_deleted.is_(False),  # noqa: E712
                )
            )
        ).scalars()
    )


async def _check_handlers(
    db: AsyncSession,
    document: WorkflowDefinitionDocument,
    *,
    period_id: int | None,
    warnings: list[str],
) -> list[str]:
    failures: list[str] = []
    for node in document.nodes:
        rule = node.handler
        if rule is None:
            continue
        label = f"{node.key}（{node.name}）"
        if rule.mode == HANDLER_USER:
            missing = sorted(set(rule.user_ids) - await _active_users(db, rule.user_ids))
            if missing:
                failures.append(f"{label} 指定人员不可用：{missing}")
        elif rule.mode in (HANDLER_ROLE, HANDLER_DEPT_ROLE, HANDLER_PERIOD_ROLE):
            for code in rule.role_codes:
                role = await _active_role(db, code)
                if role is None:
                    failures.append(f"{label} 角色不存在或已停用：{code}")
                    continue
                duty = role.duty_code or role.code
                if rule.mode == HANDLER_ROLE:
                    if duty in PERIOD_MAPPED_ROLES:
                        failures.append(f"{label} 角色 {code} 必须按周期/部门解析，不能按角色全员解析")
                    elif not await _role_holders(db, role.id):
                        failures.append(f"{label} 角色 {code} 没有启用中的处理人")
                elif rule.mode == HANDLER_PERIOD_ROLE and duty not in PERIOD_MAPPED_ROLES:
                    failures.append(f"{label} 角色 {code} 不在考核周期人员映射范围内")
                elif rule.mode == HANDLER_DEPT_ROLE and duty not in PERIOD_MAPPED_ROLES:
                    continue  # 部门域授权按实例部门在运行期解析，这里无法预判具体部门
                elif period_id is None:
                    failures.append(f"{label} 没有当前考核周期，无法解析角色 {code}")
                else:
                    depts = await _period_holder_depts(db, period_id, role.id)
                    if not depts:
                        failures.append(f"{label} 角色 {code} 在当前周期没有任何部门授权")
                    else:
                        all_depts = set(
                            (
                                await db.execute(select(DeptModel.id).where(DeptModel.is_deleted.is_(False)))  # noqa: E712
                            ).scalars()
                        )
                        missing_depts = sorted(all_depts - depts)
                        if missing_depts:
                            warnings.append(f"{label} 角色 {code} 缺部门授权：{missing_depts}")
    return failures


async def _check_definition(db: AsyncSession, code: str, *, period_id: int | None) -> tuple[list[str], list[str]]:
    failures: list[str] = []
    warnings: list[str] = []
    definition = await db.scalar(
        select(WorkflowDefinitionModel).where(
            WorkflowDefinitionModel.code == code,
            WorkflowDefinitionModel.is_deleted.is_(False),  # noqa: E712
        )
    )
    if definition is None:
        return [f"{code} 定义不存在"], warnings
    if definition.status != DEFINITION_ENABLED:
        failures.append(f"{code} 定义未启用（status={definition.status}）")
    versions = list(
        (
            await db.execute(
                select(WorkflowVersionModel).where(
                    WorkflowVersionModel.definition_id == definition.id,
                    WorkflowVersionModel.status == VERSION_PUBLISHED,
                    WorkflowVersionModel.is_deleted.is_(False),  # noqa: E712
                )
            )
        ).scalars()
    )
    if len(versions) != 1:
        failures.append(f"{code} 已发布版本数量为 {len(versions)}，应为 1")
        return failures, warnings
    version = versions[0]
    if version.version_slot != VERSION_PUBLISHED:
        failures.append(f"{code} v{version.version_no} 未占用发布槽位")
    try:
        document = WorkflowDefinitionDocument.model_validate(version.definition_json or {})
    except ValidationError as exc:
        failures.append(f"{code} v{version.version_no} 文档无法解析：{exc.errors()[0]['msg']}")
        return failures, warnings
    document_failures, warnings = await _check_document(db, code, document, period_id=period_id)
    return [*failures, *document_failures], warnings


async def _check_document(db: AsyncSession, code: str, document: WorkflowDefinitionDocument, *, period_id: int | None) -> tuple[list[str], list[str]]:
    failures: list[str] = []
    warnings: list[str] = []
    result = validate_definition(document)
    if not result.publishable:
        failures.extend(f"{code} 文档校验失败：{issue.message}" for issue in result.issues)
    if code == CONTRACT_WORKFLOW_CODE:
        failures.extend(f"{code} 偏离已确认审批链：{issue}" for issue in contract_chain_issues(document))
    failures.extend(await _check_handlers(db, document, period_id=period_id, warnings=warnings))
    return failures, warnings


async def verify_definitions(db: AsyncSession, *, planned: dict[str, WorkflowDefinitionDocument] | None = None) -> int:
    """在调用方的事务中检查已发布定义，或用 dry-run 计划覆盖尚未发布的文档。"""
    period_id = await db.scalar(
        select(PeriodModel.id).where(PeriodModel.is_current.is_(True), PeriodModel.is_deleted.is_(False))
    )
    if period_id is None:
        period_id = await db.scalar(
            select(PeriodModel.id).where(PeriodModel.status == 0, PeriodModel.is_deleted.is_(False))
        )
    failed = 0
    for code in STANDARD_CODES:
        if planned is not None and code in planned:
            failures, warnings = await _check_document(db, code, planned[code], period_id=period_id)
        else:
            failures, warnings = await _check_definition(db, code, period_id=period_id)
        if failures:
            failed += 1
            print(f"[fail] {code}")
            for message in failures:
                print(f"       {message}")
        else:
            print(f"[ok]   {code}")
        for message in warnings:
            print(f"[warn] {message}")
    print(f"\n标准流程 {len(STANDARD_CODES)} 个，失败 {failed} 个")
    return int(failed > 0)


async def run(target_url: str | None = None) -> int:
    from app.config.setting import settings

    engine, session_factory = create_async_engine_and_session(target_url) if target_url else (None, async_db_session)
    if engine is not None:
        print(f"目标库：{engine.url.host or '本地'}/{engine.url.database}")
    else:
        print(f"目标库：{settings.DATABASE_HOST}:{settings.DATABASE_PORT}/{settings.DATABASE_NAME}")
    try:
        async with session_factory() as db:
            return await verify_definitions(db)
    finally:
        if engine is not None:
            await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description="只读校验标准业务流程是否可运行")
    parser.add_argument(
        "--target-url",
        default=os.getenv("PERFFAST_TARGET_URL"),
        help="目标库 SQLAlchemy 异步连接串；缺省用 app.config.settings",
    )
    args = parser.parse_args()
    raise SystemExit(asyncio.run(run(target_url=args.target_url)))


if __name__ == "__main__":
    main()
