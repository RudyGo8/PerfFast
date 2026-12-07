"""Repair existing PerfFast management menus in place (PostgreSQL only).

Run from backend with `python -m scripts.sync_management_menus`. The default is
read-only. Apply requires a new --journal path. Preview the inverse with
--rollback <journal>, then add --apply to execute it. Production writes are
disabled. Keep a database backup independently of the change journal.
"""

import argparse
import asyncio
import json
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sqlalchemy import Connection, delete, insert, select, text, update
from sqlalchemy.orm import Session

from app.common.enums import EnvironmentEnum
from app.config.setting import settings
from app.core.database import async_db_session
from app.modules.system.menu.model import MenuModel
from app.modules.system.role.model import RoleMenusModel, RoleModel

SEED_FILE = Path(__file__).resolve().parents[1] / "sql" / "sys_menu.json"
NATIVE_ROOTS = {"System", "Monitor", "Swagger", "Generator", "Task"}
MOVED = {
    "ModulePerfUser": ("ModulePerfSystem",),
    "ModulePerfOrg": ("ModulePerfSystem",),
    "ModulePerfFieldPerm": ("ModulePerfSystem",),
    "ModulePerfFeishu": ("ModulePerfSystem",),
    "ModulePerfAudit": ("ModulePerfSystem",),
    "Dept": ("System",),
}
LEGACY_EQUIVALENTS = {"ModulePerfUser": "User"}
# 种子已清理的遗留空目录 `/perf-system`（见迁移 20261219_menu_legacy_cleanup）。
# 仍保留它的规格：20261202 迁移的回滚要把被移动的菜单挂回这里，缺了规格会直接报错。
LEGACY_ROOT = {
    "route_name": "ModulePerfSystem",
    "name": "系统管理",
    "title": "系统管理",
    "route_path": "/perf-system",
    "redirect": "/perf-system/user",
    "permission": None,
    "type": 1,
    "status": 0,
    "order": 8,
    "hidden": True,
    "children": [],
}
USER_REVOKE = {
    "User": ("create", "update", "delete", "patch", "export", "import", "download", "detail"),
    "Role": ("detail", "query", "permission"),
}
ROUTED_FIELDS = ("status", "order", "hidden", "name", "title", "route_path", "redirect")
MenuKey = tuple[str, ...]


@dataclass(frozen=True)
class MenuSpec:
    key: MenuKey
    parent: MenuKey | None
    source_parent: MenuKey | None
    values: dict[str, Any]


def menu_specs(
    hide_legacy: bool = False, enable_sensitive: bool = False, include_legacy_root: bool = False,
) -> list[MenuSpec]:
    """Build the reconciliation scope from the tracked canonical seed tree."""
    roots = json.loads(SEED_FILE.read_text(encoding="utf-8"))
    # 前向对账只认种子里的规范树；20261202 迁移的回滚要把菜单挂回已清理的 `/perf-system`，
    # 需要补上这条遗留规格，否则回滚在整理过的库上直接报错。
    if include_legacy_root and not any(menu.get("route_name") == LEGACY_ROOT["route_name"] for menu in roots):
        roots = [*roots, LEGACY_ROOT]
    specs: list[MenuSpec] = []

    def walk(
        menu: dict,
        parent: MenuKey | None = None,
        enabled: bool = False,
        include_buttons: bool = True,
    ) -> None:
        route_name = menu.get("route_name")
        if route_name:
            key = (route_name,)
            values = {field: menu.get(field) for field in ROUTED_FIELDS}
            if hide_legacy and route_name in LEGACY_EQUIVALENTS:
                values["hidden"] = True
        else:
            if parent is None or not menu["permission"]:
                raise ValueError(f"Unmatchable canonical menu row: {menu['name']}")
            key = (*parent, menu["permission"])
            values = {"status": menu["status"]}
        if enabled:
            values["status"] = 0

        values.update(route_name=route_name, permission=menu["permission"], type=menu["type"])
        specs.append(MenuSpec(key, parent, MOVED.get(route_name, parent), values))
        for child in menu.get("children", ()):
            if not include_buttons and child.get("type") == 3:
                continue
            walk(child, key, enabled, include_buttons)

    for menu in roots:
        route_name = menu["route_name"]
        if route_name in NATIVE_ROOTS:
            walk(menu, enabled=enable_sensitive and route_name in {"Generator", "Task"})
        elif route_name in {"ModulePerfSystem", "ModulePerfDashboard"}:
            # 这两个顶级目录没有受管子菜单（ModulePerfSystem 仅在 include_legacy_root 时出现）。
            walk({**menu, "children": []})
        elif route_name in {"ModulePerfOps", "ModulePerfDataCenter"}:
            # 运营管理/数据中心承载迁移后的业务菜单；按钮权限由各自模块负责，不在本脚本对账。
            walk(menu, include_buttons=False)
    return specs


def build_plan(
    rows: list[dict], role_ids: dict[str, int], grants: set[tuple[int, int]], specs: list[MenuSpec],
) -> dict:
    by_route = defaultdict(list)
    by_button = defaultdict(list)
    for row in rows:
        if row["is_deleted"]:
            continue
        if row["route_name"]:
            by_route[row["route_name"]].append(row)
        elif row["type"] == 3 and row["permission"]:
            by_button[(row["parent_id"], row["permission"])].append(row)

    matches: dict[MenuKey, dict] = {}
    for spec in specs:
        if len(spec.key) == 1:
            candidates = by_route[spec.key[0]]
        else:
            parent = matches[spec.key[:-1]]
            candidates = by_button[(parent["id"], spec.key[-1])]
        if len(candidates) != 1:
            raise ValueError(f"Expected one existing managed menu for {spec.key}, found {len(candidates)}")
        row = candidates[0]
        if row["type"] != spec.values["type"] or row["permission"] != spec.values["permission"]:
            raise ValueError(f"Menu identity changed: {spec.key}")
        matches[spec.key] = row

    menus = []
    for spec in specs:
        row = matches[spec.key]
        after = {**spec.values, "parent_id": matches[spec.parent]["id"] if spec.parent else None, "is_deleted": False}
        before = {field: row[field] for field in after}
        if before != after:
            menus.append({"id": row["id"], "before": before, "after": after})

    user_id = role_ids.get("USER")
    remove = {
        (user_id, matches[(route, f"module_system:{route.lower()}:{action}")]["id"])
        for route, actions in USER_REVOKE.items()
        for action in actions
    } & grants if user_id is not None else set()

    # 被移动菜单的角色需要同时拥有新的父级目录；目标父级以种子树为准。
    moved_parents = {
        matches[spec.key]["id"]: matches[spec.parent]["id"]
        for spec in specs
        if len(spec.key) == 1 and spec.key[0] in MOVED and spec.parent is not None
    }
    add = {
        (role_id, moved_parents[menu_id])
        for role_id, menu_id in grants
        if menu_id in moved_parents
    } - grants
    hidden_routes = {spec.key[0] for spec in specs if spec.values.get("hidden")}
    for fallback in LEGACY_EQUIVALENTS:
        if fallback in hidden_routes:
            assigned_roles = {role_id for role_id, menu_id in grants if menu_id == matches[(fallback,)]["id"]}
            if assigned_roles:
                raise ValueError(f"Cannot globally hide {fallback}: existing business menu grants {sorted(assigned_roles)}")

    if any(spec.key[0] in {"Task", "Generator"} and spec.values["status"] == 0 for spec in specs):
        # The superuser boolean supplies native management access without seed role links.
        sensitive_ids = {
            matches[spec.key]["id"] for spec in specs
            if spec.key[0] in {"Task", "Generator", "Cronjob", "Storage", "Job", "Node", "GenCode"}
            or spec.key[0].startswith("Workflow")
        }
        if any(menu_id in sensitive_ids for _, menu_id in grants):
            raise ValueError("Review and remove existing task/generator role grants before enabling these menus")

    return {"menus": menus, "add": sorted(add), "remove": sorted(remove)}


MENU = MenuModel.__table__
ROLE = RoleModel.__table__
LINK = RoleMenusModel.__table__
STATE_FIELDS = (*ROUTED_FIELDS, "id", "route_name", "parent_id", "permission", "type", "is_deleted")


def snapshot(db: Session | Connection) -> tuple[list[dict], dict[str, int], set[tuple[int, int]]]:
    """读取菜单/角色/授权快照。

    同步实现：本脚本经 `AsyncSession.run_sync` 调用，Alembic 数据迁移直接用 `op.get_bind()`
    调用，两条路径共用同一份读取口径，避免各自演化。
    """
    rows = db.execute(select(*(MENU.c[key] for key in STATE_FIELDS)).order_by(MENU.c.id)).mappings()
    roles = db.execute(select(ROLE.c.code, ROLE.c.id).where(ROLE.c.is_deleted.is_(False)))
    links = db.execute(select(LINK.c.role_id, LINK.c.menu_id))
    return [dict(row) for row in rows], dict(roles.tuples().all()), set(links.tuples().all())


def inverse_plan(journal: dict, rows: list[dict], grants: set[tuple[int, int]]) -> dict:
    """Compare the recorded write result before reversing any touched value."""
    current = {row["id"]: row for row in rows}
    changes = []
    for change in journal["menus"]:
        row = current.get(change["id"], {})
        observed = {field: row.get(field) for field in change["after"]}
        if observed == change["after"]:
            changes.append({"id": change["id"], "before": change["after"], "after": change["before"]})
        elif observed != change["before"]:
            raise ValueError(f"Menu ID {change['id']} changed since reconciliation")
    return {
        "menus": changes,
        "add": sorted({tuple(item) for item in journal["remove"]} - grants),
        "remove": sorted({tuple(item) for item in journal["add"]} & grants),
    }


def apply_plan(db: Session | Connection, plan: dict) -> None:
    """落盘计划。同步实现，脚本与 Alembic 迁移共用（见 `snapshot`）。"""
    for change in plan["menus"]:
        db.execute(update(MENU).where(MENU.c.id == change["id"]).values(**change["after"]))
    for role_id, menu_id in plan["remove"]:
        db.execute(delete(LINK).where(LINK.c.role_id == role_id, LINK.c.menu_id == menu_id))
    if plan["add"]:
        db.execute(insert(LINK), [{"role_id": role_id, "menu_id": menu_id} for role_id, menu_id in plan["add"]])


async def run(args: argparse.Namespace) -> None:
    if settings.DATABASE_TYPE != "postgres":
        raise ValueError("This reconciliation requires PostgreSQL")
    if args.apply and settings.ENVIRONMENT == EnvironmentEnum.PROD:
        raise ValueError("Production writes are disabled")
    async with async_db_session() as db, db.begin():
        if args.apply:
            await db.execute(text("SET LOCAL lock_timeout = '5s'"))
            await db.execute(text("LOCK TABLE sys_menu, sys_role, sys_role_menus IN SHARE ROW EXCLUSIVE MODE"))
        else:
            await db.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY"))
        name, schema, oid = (
            await db.execute(text("select current_database(), current_schema(), oid from pg_database where datname = current_database()"))
        ).one()
        target = {
            "host": settings.DATABASE_HOST, "port": settings.DATABASE_PORT,
            "database": name, "schema": schema, "database_oid": oid,
        }
        rows, roles, grants = await db.run_sync(snapshot)
        if args.rollback:
            journal = json.loads(args.rollback.read_text(encoding="utf-8"))
            if journal["version"] != 1 or journal["target"] != target:
                raise ValueError("The journal belongs to a different database or schema")
            if any(roles.get(code) != role_id for code, role_id in journal["roles"].items()):
                raise ValueError("Managed role IDs have changed since reconciliation")
            plan = inverse_plan(journal["plan"], rows, grants)
        else:
            plan = build_plan(rows, roles, grants, menu_specs(args.hide_legacy, args.enable_sensitive))
        print(json.dumps({"target": target, "apply": args.apply, **plan}, ensure_ascii=False, indent=2))
        if args.apply:
            if args.journal:
                touched_roles = {role_id for role_id, _ in plan["add"] + plan["remove"]}
                with args.journal.open("x", encoding="utf-8") as file:
                    json.dump(
                        {
                            "version": 1, "target": target, "plan": plan,
                            "roles": {code: role_id for code, role_id in roles.items() if role_id in touched_roles},
                        },
                        file, ensure_ascii=False, indent=2,
                    )
            await db.run_sync(lambda session: apply_plan(session, plan))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="write the transaction; default is dry-run")
    parser.add_argument("--journal", type=Path, help="new rollback journal path, required when applying")
    parser.add_argument("--rollback", type=Path, help="read the rollback journal instead of reconciling")
    parser.add_argument("--hide-legacy", action="store_true", help="hide fallback menus only if no role still needs them")
    parser.add_argument("--enable-sensitive", action="store_true", help="explicitly enable Task and Generator without additional grants")
    args = parser.parse_args()
    if args.rollback and (args.journal or args.hide_legacy or args.enable_sensitive):
        parser.error("--rollback cannot be combined with reconciliation options")
    if args.apply and not (args.rollback or args.journal):
        parser.error("--apply requires --journal or --rollback")
    if args.journal and not args.apply:
        parser.error("--journal requires --apply")
    asyncio.run(run(args))


if __name__ == "__main__":
    main()
