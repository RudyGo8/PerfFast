"""运营管理：考核排期菜单权限恢复为周期查询。

菜单权限同时是「周期查询」接口的授权来源（`module_perf:period:query`），
改成 `module_perf:schedule:query` 会让总裁办运营等角色丢失周期列表权限（403）。
菜单可见性已由角色授权收紧（`20261212_p6_ops_menu_grants`），这里恢复原权限。
"""

import sqlalchemy as sa
from alembic import op

revision = "20261212_p6_ops_menu_restore"
# 接在并行会话的迁移链尾之后（该链已包含运营菜单的授权迁移），避免再分出一个分支头
down_revision = "20261225_p4_code_backfill"
branch_labels = None
depends_on = None

menu = sa.table(
    "sys_menu",
    sa.column("id", sa.Integer),
    sa.column("route_name", sa.String()),
    sa.column("permission", sa.String()),
)


def upgrade() -> None:
    op.execute(
        menu.update()
        .where(
            menu.c.route_name == "ModulePerfAssessmentSchedule",
            menu.c.permission == "module_perf:schedule:query",
        )
        .values(permission="module_perf:period:query")
    )


def downgrade() -> None:
    op.execute(
        menu.update()
        .where(
            menu.c.route_name == "ModulePerfAssessmentSchedule",
            menu.c.permission == "module_perf:period:query",
        )
        .values(permission="module_perf:schedule:query")
    )
