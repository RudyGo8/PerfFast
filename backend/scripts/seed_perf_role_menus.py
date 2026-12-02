"""按业务角色码授予绩效菜单权限：`sql/sys_role_menus_perf.json` → `sys_role_menus`。

种子只写 `role_code` + `permission`，运行时解析为库内 `role_id`/`menu_id`，**禁止数字 id 绑定**
（历史上数字 id 漂移曾把 `module_system:user:delete` 误授给 EMT）。授予页面权限时会自动补齐
父级目录，否则前端菜单树拿不到页面节点。

幂等：已存在的 `(role_id, menu_id)` 跳过；只增不删，不覆盖手工授予。

启动时 `app/scripts/initialize.py` 会用同一份解析逻辑补齐授权，但只针对**零授权的角色**，
以免把管理员手工收回的权限重新授予。本脚本按 pair 增量补齐，用于给已有授权的角色补新增权限码。

用法（默认 dry-run，只打印将要写入的行）：
    cd backend
    DATABASE_NAME=perf_fast_etl uv run python -m scripts.seed_perf_role_menus
    DATABASE_NAME=perf_fast_etl uv run python -m scripts.seed_perf_role_menus --apply

注意：`DATABASE_NAME` 必须指向目标库；脚本只读 settings，不自行改库名。
"""

import argparse
import asyncio
import json
from pathlib import Path
from typing import Any

from sqlalchemy import select

from app.config.setting import settings
from app.core.base_model import MappedBase
from app.core.database import async_db_session
from app.modules.system.role.model import RoleMenusModel, RoleModel
from app.scripts.initialize import InitializeData
from app.utils.import_util import ImportUtil

# 导入全部模型：RoleModel 的关系映射引用 DeptModel/UserModel，缺一即 configure_mappers 失败
ImportUtil.find_models(MappedBase)

SEED_FILE = Path(__file__).resolve().parent.parent / "sql" / "sys_role_menus_perf.json"


def load_grants() -> list[dict[str, str]]:
    """读取种子文件；兼容纯列表与带说明的对象两种形态。"""
    payload: Any = json.loads(SEED_FILE.read_text(encoding="utf-8"))
    grants = payload.get("grants") if isinstance(payload, dict) else payload
    if not isinstance(grants, list):
        raise SystemExit(f"种子格式错误：{SEED_FILE} 缺少 grants 列表")
    return grants


async def run(apply: bool) -> int:
    grants = load_grants()

    async with async_db_session() as db:
        granted_menus_by_role, unknown = await InitializeData.resolve_role_menu_grants(db, grants)
        code_by_id = dict((await db.execute(select(RoleModel.id, RoleModel.code))).all())
        existing = {(row[0], row[1]) for row in (await db.execute(select(RoleMenusModel.role_id, RoleMenusModel.menu_id))).all()}

    if unknown:
        print(f"❌ 未解析的角色码或权限码：{sorted(unknown)}")
        return 1

    pending = [
        (role_id, menu_id)
        for role_id, menu_ids in sorted(granted_menus_by_role.items())
        for menu_id in sorted(menu_ids)
        if (role_id, menu_id) not in existing
    ]

    print(f"目标库：{settings.DATABASE_TYPE} {settings.DATABASE_HOST}:{settings.DATABASE_PORT}/{settings.DATABASE_NAME}")
    for role_id in sorted(granted_menus_by_role):
        print(
            f"  {code_by_id[role_id]:<22} 菜单行（含父级）{len(granted_menus_by_role[role_id]):>3}，"
            f"待新增 {sum(1 for role, _ in pending if role == role_id):>3}"
        )
    print(f"合计待新增 {len(pending)} 行（库内已存在的 (role_id, menu_id) 自动跳过）")

    if not apply:
        print("dry-run：未写入。加 --apply 执行写入。")
        return 0

    async with async_db_session() as db:
        db.add_all([RoleMenusModel(role_id=role_id, menu_id=menu_id) for role_id, menu_id in pending])
        await db.commit()
    print(f"✅ 已写入 {len(pending)} 行到 sys_role_menus")
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="按业务角色码授予绩效菜单权限（默认 dry-run）")
    parser.add_argument("--apply", action="store_true", help="写入 sys_role_menus；缺省只打印")
    args = parser.parse_args()
    raise SystemExit(asyncio.run(run(apply=args.apply)))


if __name__ == "__main__":
    main()
