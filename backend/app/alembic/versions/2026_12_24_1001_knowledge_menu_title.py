"""P11.1：向量知识库菜单更名为制度知识库。

页面本身仍是 ``module_ai/rag/index`` 与 ``AiRag`` 路由（KeepAlive 依赖 route_name，
不做变更），只更新菜单名称、显示标题与描述，让菜单语义与制度知识库一致。
"""

import sqlalchemy as sa
from alembic import op

revision = "20261224_knowledge_menu_title"
down_revision = "75e5958a46ab"
branch_labels = None
depends_on = None

OLD_NAME = "向量知识库"
NEW_NAME = "制度知识库"
OLD_DESCRIPTION = "pgvector 向量知识库：文本入库、混合检索、来源引用"
NEW_DESCRIPTION = "制度原文入库、条款检索与版本治理（按权限过滤，只引用现行有效制度）"


def _update_names(*, reverse: bool = False) -> None:
    menu = sa.table(
        "sys_menu",
        sa.column("route_name", sa.String()),
        sa.column("name", sa.String()),
        sa.column("title", sa.String()),
        sa.column("description", sa.String()),
        sa.column("is_deleted", sa.Boolean()),
    )
    source, target = (NEW_NAME, OLD_NAME) if reverse else (OLD_NAME, NEW_NAME)
    source_desc, target_desc = (NEW_DESCRIPTION, OLD_DESCRIPTION) if reverse else (OLD_DESCRIPTION, NEW_DESCRIPTION)
    op.execute(
        menu.update()
        .where(
            menu.c.route_name == "AiRag",
            menu.c.is_deleted.is_(False),
            menu.c.name == source,
            menu.c.title == source,
        )
        .values(name=target, title=target, description=target_desc)
    )


def upgrade() -> None:
    _update_names()


def downgrade() -> None:
    _update_names(reverse=True)
