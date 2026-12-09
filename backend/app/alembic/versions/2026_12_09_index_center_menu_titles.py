"""更新指标中心、指标管理及指标审批中心的菜单名称。"""

import sqlalchemy as sa
from alembic import op

revision = "20261209_index_menu_titles"
down_revision = "20261208_revoke_editor_review"
branch_labels = None
depends_on = None

# 路由名、旧菜单名称、旧显示标题、新名称与标题
MENU_TITLES = (
    ("ModulePerfIndex", "指标管理", "指标管理", "指标中心"),
    ("ModulePerfIndexManagement", "指标管理", "指标申请", "指标管理"),
    ("ModulePerfIndexChangeApproval", "指标变更审批", "指标审批", "指标审批中心"),
)


def _update_titles(*, reverse: bool = False) -> None:
    menu = sa.table(
        "sys_menu",
        sa.column("route_name", sa.String()),
        sa.column("name", sa.String()),
        sa.column("title", sa.String()),
        sa.column("is_deleted", sa.Boolean()),
    )
    for route_name, old_name, old_title, new_title in MENU_TITLES:
        source_name, source_title = (new_title, new_title) if reverse else (old_name, old_title)
        target_name, target_title = (old_name, old_title) if reverse else (new_title, new_title)
        op.execute(
            menu.update()
            .where(
                menu.c.route_name == route_name,
                menu.c.is_deleted.is_(False),
                menu.c.name == source_name,
                menu.c.title == source_title,
            )
            .values(name=target_name, title=target_title)
        )


def upgrade() -> None:
    _update_titles()


def downgrade() -> None:
    _update_titles(reverse=True)
