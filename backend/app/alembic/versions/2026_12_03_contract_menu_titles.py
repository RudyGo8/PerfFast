"""更新经营合约菜单名称，并保留现有路由和授权。"""

import sqlalchemy as sa
from alembic import op

revision = "20261203_contract_menu_titles"
down_revision = "20261203_index_v5"
branch_labels = None
depends_on = None

TITLES = (
    ("ModulePerfContract", "经营合约制定", "经营合约编制"),
    ("ModulePerfContractTarget", "经营合约目标制定", "目标制定", "经营合约制定"),
    ("ModulePerfContractApproval", "经营合约审批", "合约审核", "目标制定"),
    ("ModulePerfPendingSign", "待签约", "合约签署"),
)


def _rename_titles(*, reverse: bool = False) -> None:
    menu = sa.table(
        "sys_menu",
        sa.column("route_name", sa.String()),
        sa.column("name", sa.String()),
        sa.column("title", sa.String()),
        sa.column("is_deleted", sa.Boolean()),
    )
    for route, old, new, *intermediate in TITLES:
        target = old if reverse else new
        accepted_titles = (old, new, *intermediate)
        op.execute(
            menu.update()
            .where(
                menu.c.route_name == route,
                menu.c.is_deleted.is_(False),
                menu.c.name.in_(accepted_titles),
                menu.c.title.in_(accepted_titles),
            )
            .values(name=target, title=target)
        )


def upgrade() -> None:
    _rename_titles()


def downgrade() -> None:
    _rename_titles(reverse=True)
