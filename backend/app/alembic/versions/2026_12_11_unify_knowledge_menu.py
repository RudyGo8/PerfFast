"""将知识库菜单统一到知识库管理，保留原 RAG 菜单与操作权限的角色关联。"""

import sqlalchemy as sa
from alembic import op

revision = "20261211_unify_knowledge_menu"
down_revision = "f8bdee4b365d"
branch_labels = None
depends_on = None

MENU = sa.table(
    "sys_menu",
    sa.column("route_name", sa.String()),
    sa.column("route_path", sa.String()),
    sa.column("component_path", sa.String()),
    sa.column("permission", sa.String()),
    sa.column("name", sa.String()),
    sa.column("title", sa.String()),
    sa.column("description", sa.Text()),
    sa.column("icon", sa.String()),
    sa.column("order", sa.Integer()),
    sa.column("status", sa.Integer()),
    sa.column("is_deleted", sa.Boolean()),
)


def _update_legacy(*, archive: bool) -> None:
    source, target = ("AiKnowledge", "AiKnowledgeLegacy") if archive else ("AiKnowledgeLegacy", "AiKnowledge")
    op.execute(
        MENU.update()
        .where(
            MENU.c.route_name == source,
            MENU.c.permission == "module_sop:document:query",
            MENU.c.is_deleted.is_(not archive),
        )
        .values(route_name=target, is_deleted=archive)
    )


def _update_active(*, unified: bool) -> None:
    source, target = ("AiRag", "AiKnowledge") if unified else ("AiKnowledge", "AiRag")
    path = "knowledge" if unified else "rag"
    name = "知识库管理" if unified else "制度知识库"
    description = "知识库文档管理" if unified else "制度原文入库、条款检索与版本治理（按权限过滤，只引用现行有效制度）"
    status = {"status": 0} if unified else {}
    op.execute(
        MENU.update()
        .where(
            MENU.c.route_name == source,
            MENU.c.permission == "module_ai:rag:query",
            MENU.c.is_deleted.is_(False),
        )
        .values(
            route_name=target,
            route_path=path,
            component_path=f"module_ai/{path}/index",
            name=name,
            title=name,
            description=description,
            icon="ri:book-open-line" if unified else "ri:database-2-line",
            order=3 if unified else 4,
            **status,
        )
    )


def upgrade() -> None:
    _update_legacy(archive=True)
    _update_active(unified=True)


def downgrade() -> None:
    _update_active(unified=False)
    _update_legacy(archive=False)
