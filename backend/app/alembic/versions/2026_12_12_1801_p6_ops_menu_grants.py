"""运营管理：考核排期菜单对五个角色隐藏。

菜单可见性按角色授权（`sys_role_menus`）判定，只改权限码不会让菜单消失。
本迁移收回「考核排期」菜单在下列五个角色上的授权，与原型可见性矩阵一致：

- index_collab（指标协同管理人员）
- finance（财务）
- hrbp（人力BP）
- strategy_admin（战略管理）
- contract_party_a（签约甲方）

其余角色的授权不动。降级不恢复：需要恢复的角色由管理员在「角色管理」里重新勾选。
"""

import sqlalchemy as sa
from alembic import op

revision = "20261212_p6_ops_menu_grants"
down_revision = "20261212_p6_ops_menu"
branch_labels = None
depends_on = None

SCHEDULE_ROUTE = "ModulePerfAssessmentSchedule"
HIDDEN_ROLES = ("index_collab", "finance", "hrbp", "strategy_admin", "contract_party_a")

menu = sa.table("sys_menu", sa.column("id", sa.Integer), sa.column("route_name", sa.String()))
role = sa.table("sys_role", sa.column("id", sa.Integer), sa.column("code", sa.String()))
role_menu = sa.table("sys_role_menus", sa.column("role_id", sa.Integer), sa.column("menu_id", sa.Integer))


def upgrade() -> None:
    bind = op.get_bind()
    schedule_menu_id = bind.execute(sa.select(menu.c.id).where(menu.c.route_name == SCHEDULE_ROUTE)).scalar()
    if schedule_menu_id is None:
        return
    role_ids = list(bind.execute(sa.select(role.c.id).where(role.c.code.in_(HIDDEN_ROLES))).scalars())
    if not role_ids:
        return
    op.execute(
        role_menu.delete().where(role_menu.c.menu_id == schedule_menu_id, role_menu.c.role_id.in_(role_ids))
    )


def downgrade() -> None:
    pass
