"""Alembic autogenerate 对账过滤器。

`env.py` 的自动迁移与启动自检（`scripts/initialize.py`）必须共用同一套规则，
否则同一份库结构会得出不同结论：库里的非模型表（apscheduler_jobs、alembic_version、
Agno 运行时表）会被误判成多余表。
"""

from typing import Any

from app.core.base_model import MappedBase, is_active_table


def include_name(name: str | None, type_: str, parent_names: dict[str, Any]) -> bool:
    """只对 MappedBase 中存在的表做 autogenerate 对比（仅作用于反射侧对象）。"""
    if type_ == "table":
        table = MappedBase.metadata.tables.get(parent_names["schema_qualified_table_name"])
        return table is not None and is_active_table(table)
    return True


def include_object(obj: Any, name: str | None, type_: str, reflected: bool, compare_to: Any) -> bool:
    """两侧都过滤未启用扩展的表，以及由代码生成插件单独管理的物理表。"""
    if type_ == "table" and not is_active_table(obj):
        return False
    if type_ == "table" and getattr(obj, "info", {}).get("generated_plugin"):
        return False
    return True
