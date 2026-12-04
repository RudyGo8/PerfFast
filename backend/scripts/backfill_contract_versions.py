"""为历史已签约合约补齐冻结版本快照（幂等）。

P5.1 起签约时写入 `biz_contract_version`，自评/评分优先读快照，不再依赖可变目标行。
本脚本给上线前已 `both_signed` 的合约补一份与当前目标一致的 V1；已有版本行的合约
只校正 `version_no` 指针，不重复写快照。

用法：
    cd backend && uv run python -m scripts.backfill_contract_versions --dry-run
    cd backend && uv run python -m scripts.backfill_contract_versions --apply
"""

from __future__ import annotations

import argparse
import asyncio

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.api.v1.routers  # noqa: F401  SQLAlchemy 关系映射
from app.config.setting import settings
from app.core.base_schema import AuthSchema, CoreUserSchema
from app.modules.perf.contract.contract_service import ContractService
from app.modules.system.user.model import UserModel


async def _actor(db) -> AuthSchema:
    user = await db.scalar(
        select(UserModel).where(
            UserModel.username == "super",
            UserModel.status == 0,
            UserModel.is_deleted.is_(False),  # noqa: E712
        )
    )
    if user is None:
        raise SystemExit("未找到可用的操作人（super）")
    return AuthSchema(user=CoreUserSchema(id=user.id, name=user.name))


async def _run(apply: bool) -> None:
    engine = create_async_engine(settings.ASYNC_DB_URI)
    maker = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with maker() as db:
            auth = await _actor(db)
            service = ContractService(auth, db)
            count = await service.backfill_signed_versions(dry_run=not apply)
            if apply:
                await db.commit()
            print(f"[{'apply' if apply else 'dry-run'}] 待补齐历史签约合约：{count}")
    finally:
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description="补齐历史已签约合约的版本快照")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--dry-run", action="store_true", help="只统计（默认）")
    group.add_argument("--apply", action="store_true", help="实际写入数据库")
    args = parser.parse_args()
    asyncio.run(_run(apply=args.apply))


if __name__ == "__main__":
    main()
