"""按业务角色码授予绩效菜单权限：`sql/sys_role_menus_perf.json` → `sys_role_menus`。

种子只写 `role_code` + `permission`，运行时解析为库内 `role_id`/`menu_id`，**禁止数字 id 绑定**
（历史上数字 id 漂移曾把 `module_system:user:delete` 误授给 EMT）。授予页面权限时会自动补齐
父级目录，否则前端菜单树拿不到页面节点。

幂等：已存在的 `(role_id, menu_id)` 跳过；只增不删，不覆盖手工授予。

用法（默认 dry-run，只打印将要写入的行）：
    cd backend
    DATABASE_NAME=perf_fast_etl uv run python -m scripts.seed_perf_role_menus
    DATABASE_NAME=perf_fast_etl uv run python -m scripts.seed_perf_role_menus --apply

注意：`DATABASE_NAME` 必须指向目标库；脚本只读 settings，不自行改库名。
"""

import argparse
import asyncio
import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from sqlalchemy import select

from app.config.setting import settings
from app.core.base_model import MappedBase
from app.core.database import async_db_session
from app.modules.system.menu.model import MenuModel
from app.modules.system.role.model import RoleMenusModel, RoleModel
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
        role_map = dict((await db.execute(select(RoleModel.code, RoleModel.id))).all())
        menu_rows = (await db.execute(select(MenuModel.id, MenuModel.permission, MenuModel.parent_id))).all()

    menu_parent = {row[0]: row[2] for row in menu_rows}
    menus_by_permission: dict[str, set[int]] = defaultdict(set)
    for menu_id, permission, _parent_id in menu_rows:
        if permission:
            menus_by_permission[permission].add(menu_id)

    unknown_roles: set[str] = set()
    unknown_permissions: set[str] = set()
    granted_menus_by_role: dict[int, set[int]] = defaultdict(set)
    permission_count_by_role: Counter[str] = Counter()

    def resolve_permission(permission: str) -> set[int]:
        if permission.endswith(":*"):
            prefix = permission[:-1]
            return {menu_id for perm, ids in menus_by_permission.items() if perm.startswith(prefix) for menu_id in ids}
        return menus_by_permission.get(permission, set())

    for item in grants:
        role_code = str(item.get("role_code") or "")
        permission = str(item.get("permission") or "")
        role_id = role_map.get(role_code)
        if role_id is None:
            unknown_roles.add(role_code)
            continue
        if not permission:
            unknown_permissions.add(role_code)
            continue
        menu_ids = resolve_permission(permission)
        if not menu_ids:
            unknown_permissions.add(permission)
            continue
        granted_menus_by_role[role_id].update(menu_ids)
        permission_count_by_role[role_code] += len(menu_ids)

    if unknown_roles or unknown_permissions:
        print(f"❌ 未解析的角色码：{sorted(unknown_roles)}")
        print(f"❌ 未解析的权限码：{sorted(unknown_permissions)}")
        return 1

    # 补齐父级目录：前端菜单树需要父节点才能挂上页面
    for menu_ids in granted_menus_by_role.values():
        for menu_id in list(menu_ids):
            parent_id = menu_parent.get(menu_id)
            while parent_id is not None:
                menu_ids.add(parent_id)
                parent_id = menu_parent.get(parent_id)

    async with async_db_session() as db:
        existing = {
            (row[0], row[1])
            for row in (await db.execute(select(RoleMenusModel.role_id, RoleMenusModel.menu_id))).all()
        }

    pending = [
        (role_id, menu_id)
        for role_id, menu_ids in sorted(granted_menus_by_role.items())
        for menu_id in sorted(menu_ids)
        if (role_id, menu_id) not in existing
    ]

    code_by_id = {role_id: code for code, role_id in role_map.items()}
    print(f"目标库：{settings.DATABASE_TYPE} {settings.DATABASE_HOST}:{settings.DATABASE_PORT}/{settings.DATABASE_NAME}")
    for role_id in sorted(granted_menus_by_role):
        code = code_by_id[role_id]
        print(
            f"  {code:<22} 权限节点 {permission_count_by_role[code]:>3}，"
            f"菜单行（含父级）{len(granted_menus_by_role[role_id]):>3}，"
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
