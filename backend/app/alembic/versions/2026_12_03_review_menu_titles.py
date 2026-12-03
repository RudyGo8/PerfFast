"""重命名经营合约评价二级菜单，并把跨部门互评调整到首位。

种子改动只对空库生效，存量库（含生产）靠本迁移对齐；路由、组件与权限标识全部保持不变。
"""

import sqlalchemy as sa
from alembic import op

revision = "20261203_review_menu_titles"
down_revision = "20261203_editor_period"
branch_labels = None
depends_on = None

# (route_name, 旧名, 新名, 旧排序, 新排序)
MENUS = (
    ("ModulePerfCrossReview", "跨部门互评", "跨部门互评", 6, 1),
    ("ModulePerfSelfEvaluation", "指标自评", "完成情况录入", 1, 2),
    ("ModulePerfInitialReview", "指标初评", "经营合约初审", 2, 3),
    ("ModulePerfScoreReview", "得分评审", "经营合约校准", 3, 4),
    ("ModulePerfPresentationScore", "述职打分", "述职情况汇总", 4, 5),
    ("ModulePerfPerfSummary", "绩效汇总", "组织绩效汇总", 5, 6),
)

# 目录默认跳转随首个子菜单走
REDIRECT = ("ModulePerfReview", "/review/self", "/review/cross")


def _apply(*, reverse: bool = False) -> None:
    menu = sa.table(
        "sys_menu",
        sa.column("route_name", sa.String()),
        sa.column("name", sa.String()),
        sa.column("title", sa.String()),
        sa.column("order", sa.Integer()),
        sa.column("redirect", sa.String()),
        sa.column("is_deleted", sa.Boolean()),
    )
    for route, old, new, old_order, new_order in MENUS:
        target, target_order = (old, old_order) if reverse else (new, new_order)
        op.execute(
            menu.update()
            .where(
                menu.c.route_name == route,
                menu.c.is_deleted.is_(False),
                menu.c.name.in_((old, new)),
                menu.c.title.in_((old, new)),
            )
            .values(name=target, title=target, order=target_order)
        )

    route, old_redirect, new_redirect = REDIRECT
    target_redirect = old_redirect if reverse else new_redirect
    op.execute(
        menu.update()
        .where(
            menu.c.route_name == route,
            menu.c.is_deleted.is_(False),
            menu.c.redirect.in_((old_redirect, new_redirect)),
        )
        .values(redirect=target_redirect)
    )


def upgrade() -> None:
    _apply()


def downgrade() -> None:
    _apply(reverse=True)
