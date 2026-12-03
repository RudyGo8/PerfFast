"""公共工作流集成：合并历史迁移、挂载设计器、保存布局及通知。"""

from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "20261209_workflow_integration"
down_revision = ("20261208_workflow_inbox", "6c0247ae85a1")
branch_labels = None
depends_on = None

QUERY = "module_perf:workflow:query"
ACTIONS = ("module_perf:workflow:edit", "module_perf:workflow:publish", "module_perf:workflow:manage")


def _configure_designer(bind, *, mounted: bool) -> None:
    root_id = bind.scalar(sa.text("SELECT id FROM sys_menu WHERE route_name = 'ModulePerfWorkflow' AND NOT is_deleted"))
    page_id = bind.scalar(sa.text("SELECT id FROM sys_menu WHERE permission = :permission AND NOT is_deleted"), {"permission": QUERY})
    if root_id is None or page_id is None:
        return

    bind.execute(
        sa.text("""
            UPDATE sys_menu SET name = :title, title = :title, type = :type, icon = :icon,
                route_name = :route_name, route_path = :route_path, component_path = :component_path,
                description = :description, parent_id = :parent_id, updated_time = :now
            WHERE id = :page_id
        """),
        {
            "title": "流程设计器" if mounted else "查询流程定义",
            "type": 2 if mounted else 3,
            "icon": "ri:flow-chart" if mounted else None,
            "route_name": "ModulePerfWorkflowDesigner" if mounted else None,
            "route_path": "designer" if mounted else None,
            "component_path": "module_perf/workflow/index" if mounted else None,
            "description": "流程定义与版本设计" if mounted else "流程定义查询与校验",
            "parent_id": root_id,
            "page_id": page_id,
            "now": datetime.now(UTC),
        },
    )
    bind.execute(
        sa.text("UPDATE sys_menu SET parent_id = :parent_id WHERE permission IN :permissions AND NOT is_deleted").bindparams(sa.bindparam("permissions", expanding=True)),
        {"parent_id": page_id if mounted else root_id, "permissions": ACTIONS},
    )
    if mounted:
        # 存量待办授权可能只有页面本身。补齐其目录，不产生新业务权限。
        bind.execute(
            sa.text("""
                INSERT INTO sys_role_menus (role_id, menu_id)
                SELECT DISTINCT leaf_grant.role_id, :root_id
                FROM sys_role_menus AS leaf_grant
                JOIN sys_menu AS leaf ON leaf.id = leaf_grant.menu_id
                LEFT JOIN sys_role_menus AS root_grant
                  ON root_grant.role_id = leaf_grant.role_id AND root_grant.menu_id = :root_id
                WHERE leaf.parent_id = :root_id AND leaf.type = 2 AND NOT leaf.is_deleted
                  AND root_grant.role_id IS NULL
            """),
            {"root_id": root_id},
        )


def upgrade() -> None:
    op.add_column(
        "biz_workflow_version",
        sa.Column("layout_json", sa.JSON().with_variant(JSONB(), "postgresql"), nullable=True, comment="流程设计器节点布局"),
    )
    op.create_table(
        "biz_workflow_notification",
        sa.Column("outbox_id", sa.Integer(), sa.ForeignKey("biz_workflow_outbox.id", ondelete="CASCADE"), primary_key=True, nullable=False),
        sa.Column("recipient_id", sa.Integer(), sa.ForeignKey("sys_user.id", ondelete="CASCADE"), primary_key=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        comment="流程事件站内通知",
    )
    op.create_index("ix_biz_workflow_notification_recipient_id", "biz_workflow_notification", ["recipient_id"])
    _configure_designer(op.get_bind(), mounted=True)


def downgrade() -> None:
    _configure_designer(op.get_bind(), mounted=False)
    op.drop_table("biz_workflow_notification")
    with op.batch_alter_table("biz_workflow_version") as batch:
        batch.drop_column("layout_json")
