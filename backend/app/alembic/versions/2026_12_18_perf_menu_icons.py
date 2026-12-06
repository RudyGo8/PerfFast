"""补齐业务模块二级菜单图标。

种子只对空库生效，存量库的二级菜单 icon 仍为空，侧栏里这些菜单没有图标。
本迁移按 route_name 写入图标，路由、组件与权限标识全部保持不变。
"""

import sqlalchemy as sa
from alembic import op

revision = "20261218_perf_menu_icons"
down_revision = "20261218_drop_agno"
branch_labels = None
depends_on = None

# (route_name, 图标)
MENU_ICONS = (
    ("ModulePerfUser", "ri:user-line"),
    ("ModulePerfOrg", "ri:organization-chart"),
    ("ModulePerfStrategyDashboard", "ri:dashboard-2-line"),
    ("ModulePerfStrategyMap", "ri:treasure-map-line"),
    ("ModulePerfQuarterlyTracking", "ri:calendar-todo-line"),
    ("ModulePerfStrategyManagement", "ri:lightbulb-line"),
    ("ModulePerfIndexManagement", "ri:file-add-line"),
    ("ModulePerfIndexLibrary", "ri:database-line"),
    ("ModulePerfIndexChangeApproval", "ri:file-check-line"),
    ("ModulePerfPendingIndexLibrary", "ri:inbox-line"),
    ("ModulePerfContractTarget", "ri:target-line"),
    ("ModulePerfContractApproval", "ri:shield-check-line"),
    ("ModulePerfPendingSign", "ri:quill-pen-line"),
    ("ModulePerfMyContract", "ri:file-user-line"),
    ("ModulePerfContractSummary", "ri:table-line"),
    ("ModulePerfCrossReview", "ri:user-shared-line"),
    ("ModulePerfSelfEvaluation", "ri:edit-line"),
    ("ModulePerfInitialReview", "ri:file-search-line"),
    ("ModulePerfScoreReview", "ri:equalizer-line"),
    ("ModulePerfPresentationScore", "ri:slideshow-line"),
    ("ModulePerfPerfSummary", "ri:file-chart-line"),
    ("ModulePerfAssessmentSchedule", "ri:calendar-schedule-line"),
    ("ModulePerfEditorAuth", "ri:user-star-line"),
    ("ModulePerfDataCollection", "ri:stack-line"),
)


def _apply(*, reverse: bool = False) -> None:
    menu = sa.table(
        "sys_menu",
        sa.column("route_name", sa.String()),
        sa.column("icon", sa.String()),
        sa.column("is_deleted", sa.Boolean()),
    )
    for route, icon in MENU_ICONS:
        op.execute(menu.update().where(menu.c.route_name == route, menu.c.is_deleted.is_(False)).values(icon=None if reverse else icon))


def upgrade() -> None:
    _apply()


def downgrade() -> None:
    _apply(reverse=True)
