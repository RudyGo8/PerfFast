"""cross review menu admin only

Revision ID: 20261211_cross_menu_admin_only
Revises: cccd876cb2a7
Create Date: 2026-12-11 19:10:00.000000

跨部门互评是预留模块，仅系统管理员可见；把菜单权限切到独立配置权限并移除业务角色授权。
"""
from typing import Sequence, Union

from alembic import op


revision: str = "20261211_cross_menu_admin_only"
down_revision: Union[str, None] = "cccd876cb2a7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        "UPDATE sys_menu SET permission = 'module_perf:review:cross-config' "
        "WHERE route_name = 'ModulePerfCrossReview'"
    )
    op.execute(
        "DELETE FROM sys_role_menus WHERE menu_id IN "
        "(SELECT id FROM sys_menu WHERE route_name = 'ModulePerfCrossReview')"
    )


def downgrade() -> None:
    op.execute(
        "UPDATE sys_menu SET permission = 'module_perf:review:query' "
        "WHERE route_name = 'ModulePerfCrossReview'"
    )
