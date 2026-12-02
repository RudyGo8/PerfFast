"""Management menu reconciliation tests."""

from scripts.sync_management_menus import build_plan, menu_specs


def snapshot():
    rows = []
    ids = {}
    for index, spec in enumerate(menu_specs(hide_legacy=False, enable_sensitive=False), 1):
        ids[spec.key] = index
        rows.append(
            {
                "id": index,
                "parent_id": ids.get(spec.source_parent),
                "is_deleted": False,
                **spec.values,
                "status": 1 if spec.key[0] in {"System", "User"} else spec.values["status"],
            }
        )
    return rows, ids


def test_plan_moves_existing_perf_leaf_and_removes_only_known_user_grants():
    rows, ids = snapshot()
    roles = {"USER": 7, "system_admin": 9, "president_office_ops": 11}
    former = (
        (7, ids[("User", "module_system:user:update")]),
        (7, ids[("ModulePerfDashboard",)]),
        (11, ids[("ModulePerfFeishu",)]),
    )
    plan = build_plan(rows, roles, set(former), menu_specs(hide_legacy=True, enable_sensitive=False))
    moved = next(item for item in plan["menus"] if item["id"] == ids[("ModulePerfFeishu",)])
    assert moved["after"]["parent_id"] == ids[("System",)]
    assert moved["after"]["route_path"] == "/perf-system/feishu-dept"
    assert (7, ids[("User", "module_system:user:update")]) in plan["remove"]
    assert (7, ids[("ModulePerfDashboard",)]) not in plan["remove"]
    assert (11, ids[("System",)]) in plan["add"]


def test_plan_has_no_changes_after_reconciliation():
    rows, _ = snapshot()
    roles = {"USER": 7, "system_admin": 9}
    specs = menu_specs(hide_legacy=False, enable_sensitive=False)
    first = build_plan(rows, roles, set(), specs)
    by_id = {row["id"]: row for row in rows}
    for change in first["menus"]:
        by_id[change["id"]].update(change["after"])
    assert build_plan(rows, roles, set(first["add"]), specs) == {"menus": [], "add": [], "remove": []}


def test_default_reconciliation_preserves_business_only_fallback_after_reparenting():
    rows, ids = snapshot()
    roles = {"USER": 7, "system_admin": 9}
    for route in ("ModulePerfUser", "ModulePerfOrg"):
        next(row for row in rows if row["id"] == ids[(route,)])["hidden"] = True
    grants = {(9, ids[("ModulePerfUser",)]), (9, ids[("ModulePerfOrg",)])}

    plan = build_plan(rows, roles, grants, menu_specs())

    for route in ("ModulePerfUser", "ModulePerfOrg"):
        change = next(item for item in plan["menus"] if item["id"] == ids[(route,)])
        assert change["after"]["hidden"] is False
        assert change["after"]["parent_id"] == ids[("System",)]
        assert change["after"]["route_path"] == change["before"]["route_path"]
    assert plan["add"] == [(9, ids[("System",)])]
    assert plan["remove"] == []
