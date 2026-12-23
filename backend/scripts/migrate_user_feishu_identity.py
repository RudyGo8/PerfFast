"""历史人员飞书身份迁移脚本。

默认只读预演，输出差异报告；显式 `--apply` 才在事务内写入 `sys_user` 身份字段，并先生成原值备份。
只按 employee_no 与数仓精确对账（旧账号缺少工号时仅允许纯数字 username == job_number 的精确历史约定），
不修改密码、角色、管理员标识或业务权限。
"""

from __future__ import annotations

import argparse
import asyncio
import json

import app.api.v1.routers  # noqa: F401
from app.modules.system.auth.feishu_oauth_service import fetch_feishu_open_id
from app.modules.system.user.identity_migration import IdentityMigrationService


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="PerfFast 历史人员飞书身份迁移（默认 dry-run）")
    parser.add_argument("--apply", action="store_true", help="显式提交迁移（默认仅预演）")
    parser.add_argument("--tenant-key", default=None, help="覆盖 USER_SYNC_TENANT_KEY / 唯一可信租户")
    parser.add_argument("--backup-file", default=None, help="原值备份 JSON 路径（默认 /tmp/perffast_identity_migration_backup_*.json）")
    parser.add_argument(
        "--verify-open-id",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="调用飞书通讯录接口核验 user_id → open_id（默认开启；失败时记录告警不阻断身份迁移）",
    )
    return parser.parse_args()


async def _run() -> int:
    args = _parse_args()
    service = IdentityMigrationService(
        tenant_key=args.tenant_key,
        open_id_resolver=fetch_feishu_open_id if args.verify_open_id else None,
    )
    report = await service.run(apply=args.apply, backup_file=args.backup_file)
    print(json.dumps(report.to_dict(), ensure_ascii=False, indent=2))
    if report.status == "failed":
        return 1
    if args.apply and report.consistency.get("pending_after", 0):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(_run()))
