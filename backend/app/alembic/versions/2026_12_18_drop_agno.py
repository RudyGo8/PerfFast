"""移除 Agno 运行时表与依赖 Agno 的 AI 对话菜单。

Agno 已从依赖与代码中删除，其运行时表不再被任何代码读写，这里直接丢弃；
同时下线「智能问答」「会话记录」两个子菜单及其按钮（父级「AI 助手」保留，
知识库、RAG、模型配置、Prompt 模板入口不受影响）。

表数据与菜单记录均不可恢复，降级为空操作。
"""

import sqlalchemy as sa
from alembic import op

revision = "20261218_drop_agno"
down_revision = "20261217_data_center"
branch_labels = None
depends_on = None

# Agno 2.5.8 在运行期自建的表，按依赖关系从子到父列举
AGNO_TABLES = (
    "agno_approvals",
    "agno_eval_runs",
    "agno_schedule_runs",
    "agno_schedules",
    "agno_knowledge",
    "agno_learnings",
    "agno_memories",
    "agno_metrics",
    "agno_sessions",
    "agno_schema_versions",
)

# 依赖 Agno 的入口：菜单组件路径 + 该模块的权限前缀（按钮一并命中）
REMOVED_COMPONENTS = ("module_ai/chat/index", "module_ai/memory/index")
REMOVED_PERMISSION_PREFIX = "module_sop:chat:%"


def upgrade() -> None:
    cascade = " CASCADE" if op.get_bind().dialect.name == "postgresql" else ""
    for table in AGNO_TABLES:
        op.execute(f"DROP TABLE IF EXISTS {table}{cascade}")

    menu = sa.table(
        "sys_menu",
        sa.column("id", sa.Integer),
        sa.column("component_path", sa.String()),
        sa.column("permission", sa.String()),
        sa.column("redirect", sa.String()),
        sa.column("route_name", sa.String()),
    )
    role_menu = sa.table(
        "sys_role_menus",
        sa.column("role_id", sa.Integer),
        sa.column("menu_id", sa.Integer),
    )
    # parent_id 外键为 SET NULL，按钮不显式删除只会变成孤儿节点，故按权限前缀一并清理
    removed_ids = sa.select(menu.c.id).where(
        sa.or_(
            menu.c.component_path.in_(REMOVED_COMPONENTS),
            menu.c.permission.like(REMOVED_PERMISSION_PREFIX),
        )
    )
    op.execute(sa.delete(role_menu).where(role_menu.c.menu_id.in_(removed_ids)))
    op.execute(sa.delete(menu).where(menu.c.id.in_(removed_ids)))

    # 父级目录的 redirect 指向已下线的对话页，改到保留下来的首个子页
    op.execute(
        sa.update(menu)
        .where(menu.c.route_name == "AiAssistant", menu.c.redirect == "/ai-assistant/chat")
        .values(redirect="/ai-assistant/knowledge")
    )


def downgrade() -> None:
    """表数据的删除不可逆；如需恢复 AI 对话能力，需重新引入依赖并重跑迁移与种子数据。"""
