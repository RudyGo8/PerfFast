"""人员主数据同步 CLI（数仓 → sys_user）。默认只读预演，`--apply` 才写入。

复用 UserSyncService 与定时任务相同的分布式锁；支持 full / incremental / single / batch。
"""

from __future__ import annotations

import argparse
import asyncio
import json

from redis.asyncio import Redis

import app.api.v1.routers  # noqa: F401
from app.config.setting import settings
from app.modules.system.user.user_sync_service import UserSyncService, run_user_sync_with_lock


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="PerfFast 人员主数据同步（默认 dry-run）")
    parser.add_argument("--mode", choices=["full", "incremental", "single", "batch"], default="incremental", help="同步模式")
    parser.add_argument("--employee-no", action="append", default=[], help="single/batch 模式工号，可重复传入或逗号分隔")
    parser.add_argument("--apply", action="store_true", help="显式提交写入（默认仅预演）")
    parser.add_argument("--no-lock", action="store_true", help="跳过 Redis 分布式锁（仅排障时使用）")
    return parser.parse_args()


async def _run() -> int:
    args = _parse_args()
    employee_nos = [item.strip() for value in args.employee_no for item in value.split(",") if item.strip()]
    redis = None if args.no_lock else Redis.from_url(settings.REDIS_URI, decode_responses=True)
    try:
        report = await run_user_sync_with_lock(
            UserSyncService(),
            mode=args.mode,
            employee_nos=employee_nos or None,
            dry_run=not args.apply,
            trigger="cli",
            redis=redis,
        )
    finally:
        if redis is not None:
            await redis.aclose()
    if report is None:
        print(json.dumps({"status": "skipped", "reason": "同步任务正在其他实例执行，未获取到分布式锁"}, ensure_ascii=False))
        return 2
    print(json.dumps(report.to_dict(), ensure_ascii=False, indent=2))
    return 0 if report.status == "success" else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(_run()))
