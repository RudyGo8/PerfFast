"""按发布时的菜单种子修复已有导航记录的图标。"""

import sqlalchemy as sa
from alembic import op

revision = "20261206_menu_icon_reconcile"
down_revision = "20261206_strategy_year_backfill"
branch_labels = None
depends_on = None

# 固定本次发布的 route_name 与图标映射，避免未来的种子改动改变迁移结果。
MENU_ICONS = {
    "AiAgent": "ri:chat-smile-3-line",
    "AiAgentSessions": "ri:history-line",
    "AiAgentTasks": "ri:task-line",
    "AiAssistant": "ri:robot-line",
    "AiKnowledge": "ri:book-open-line",
    "AiModel": "ri:settings-4-line",
    "AiPrompt": "ri:code-s-slash-line",
    "AiRag": "ri:database-2-line",
    "AppAttendance": "ri:time-line",
    "AppColleague": "ri:user-heart-line",
    "AppHome": "ri:home-4-line",
    "AppMessage": "ri:message-3-line",
    "AppMine": "ri:user-line",
    "Cronjob": "ri:timer-line",
    "Dept": "ri:node-tree",
    "Dict": "ri:book-2-line",
    "Docs": "ri:plug-line",
    "GenCode": "ri:code-s-slash-line",
    "Generator": "ri:code-s-slash-line",
    "Job": "ri:line-chart-line",
    "Log": "ri:focus-3-line",
    "Menu": "ri:menu-line",
    "ModulePerfAssessmentSchedule": "ri:calendar-schedule-line",
    "ModulePerfAudit": "ri:file-search-line",
    "ModulePerfContract": "ri:file-paper-2-line",
    "ModulePerfContractApproval": "ri:shield-check-line",
    "ModulePerfContractSummary": "ri:table-line",
    "ModulePerfContractTarget": "ri:target-line",
    "ModulePerfCrossReview": "ri:user-shared-line",
    "ModulePerfDashboard": "ri:dashboard-line",
    "ModulePerfDataCenter": "ri:database-2-line",
    "ModulePerfDataCollection": "ri:stack-line",
    "ModulePerfDataQuality": "ri:shield-check-line",
    "ModulePerfDataSnapshot": "ri:archive-drawer-line",
    "ModulePerfDataSource": "ri:links-line",
    "ModulePerfDataSync": "ri:refresh-line",
    "ModulePerfEditorAuth": "ri:user-star-line",
    "ModulePerfFeishu": "ri:organization-chart",
    "ModulePerfFieldPerm": "ri:file-shield-2-line",
    "ModulePerfIndex": "ri:bar-chart-grouped-line",
    "ModulePerfIndexChangeApproval": "ri:file-check-line",
    "ModulePerfIndexLibrary": "ri:database-line",
    "ModulePerfIndexManagement": "ri:file-add-line",
    "ModulePerfInitialReview": "ri:file-search-line",
    "ModulePerfMyContract": "ri:file-user-line",
    "ModulePerfOps": "ri:settings-3-line",
    "ModulePerfOrg": "ri:organization-chart",
    "ModulePerfPendingIndexLibrary": "ri:inbox-line",
    "ModulePerfPendingSign": "ri:quill-pen-line",
    "ModulePerfPerfSummary": "ri:file-chart-line",
    "ModulePerfPresentationScore": "ri:slideshow-line",
    "ModulePerfQuarterlyTracking": "ri:calendar-todo-line",
    "ModulePerfReview": "ri:medal-line",
    "ModulePerfScoreReview": "ri:equalizer-line",
    "ModulePerfSelfEvaluation": "ri:edit-line",
    "ModulePerfStrategy": "ri:road-map-line",
    "ModulePerfStrategyDashboard": "ri:dashboard-2-line",
    "ModulePerfStrategyManagement": "ri:lightbulb-line",
    "ModulePerfStrategyMap": "ri:treasure-map-line",
    "ModulePerfSystem": "ri:shield-user-line",
    "ModulePerfUser": "ri:user-line",
    "ModulePerfWorkflow": "ri:flow-chart",
    "ModulePerfWorkflowDesigner": "ri:flow-chart",
    "ModulePerfWorkflowInbox": "ri:inbox-archive-line",
    "ModuleTicket": "ri:feedback-line",
    "ModuleVersion": "ri:git-branch-line",
    "Monitor": "ri:computer-line",
    "MonitorCache": "ri:timer-flash-line",
    "MonitorOnline": "ri:customer-service-2-line",
    "MonitorServer": "ri:dashboard-3-line",
    "Node": "ri:mail-send-line",
    "Notice": "ri:notification-3-line",
    "Params": "ri:settings-3-line",
    "Position": "ri:map-pin-line",
    "Role": "ri:admin-line",
    "Storage": "ri:cloud-line",
    "Swagger": "ri:file-text-line",
    "System": "ri:settings-2-line",
    "Task": "ri:tools-line",
    "User": "ri:user-line",
    "WorkflowBrowse": "ri:folder-open-line",
    "WorkflowFlow": "ri:git-branch-line",
    "WorkflowNode": "ri:hard-drive-3-line",
    "WorkflowTransfer": "ri:swap-box-line",
}


def upgrade() -> None:
    menu = sa.table(
        "sys_menu",
        sa.column("route_name", sa.String()),
        sa.column("type", sa.Integer()),
        sa.column("icon", sa.String()),
        sa.column("is_deleted", sa.Boolean()),
    )
    expected = sa.case(MENU_ICONS, value=menu.c.route_name)
    op.execute(
        menu.update()
        .where(
            menu.c.route_name.in_(MENU_ICONS),
            menu.c.type.in_((1, 2, 4)),
            menu.c.is_deleted.is_(False),
            menu.c.icon.is_distinct_from(expected),
        )
        .values(icon=expected)
    )


def downgrade() -> None:
    # 原图标可能因环境而异。保留修复后的值，避免降级时清空已有图标。
    pass
