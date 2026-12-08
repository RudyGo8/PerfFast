"""1207 评审：收回辅助编辑者对指标审批中心的访问权限。

角色矩阵要求「其余角色（…辅助编辑者…）不可见」，而 `editor` 此前被授予
`module_perf:index:review`（审批中心页面与 change 接口的唯一把门权限）。
仅删除这一条 (role_id, menu_id) 绑定，不动其它指标权限。

Revision ID: 20261208_revoke_editor_index_review
Revises: 2832585c34b3
"""

import sqlalchemy as sa
from alembic import op

revision = "20261208_revoke_editor_review"
down_revision = "2832585c34b3"
branch_labels = None
depends_on = None

ROLE_CODE = "editor"
ROUTE_NAME = "ModulePerfIndexChangeApproval"


def _binding(connection: sa.Connection) -> tuple[int, int] | None:
    role_id = connection.execute(
        sa.text("SELECT id FROM sys_role WHERE code = :code AND NOT is_deleted"),
        {"code": ROLE_CODE},
    ).scalar()
    menu_id = connection.execute(
        sa.text("SELECT id FROM sys_menu WHERE route_name = :route AND NOT is_deleted"),
        {"route": ROUTE_NAME},
    ).scalar()
    if role_id is None or menu_id is None:
        return None
    return int(role_id), int(menu_id)


def upgrade() -> None:
    connection = op.get_bind()
    binding = _binding(connection)
    if binding is None:
        return
    connection.execute(
        sa.text("DELETE FROM sys_role_menus WHERE role_id = :role_id AND menu_id = :menu_id"),
        {"role_id": binding[0], "menu_id": binding[1]},
    )


def downgrade() -> None:
    connection = op.get_bind()
    binding = _binding(connection)
    if binding is None:
        return
    exists = connection.execute(
        sa.text("SELECT 1 FROM sys_role_menus WHERE role_id = :role_id AND menu_id = :menu_id"),
        {"role_id": binding[0], "menu_id": binding[1]},
    ).first()
    if exists is None:
        connection.execute(
            sa.text("INSERT INTO sys_role_menus (role_id, menu_id) VALUES (:role_id, :menu_id)"),
            {"role_id": binding[0], "menu_id": binding[1]},
        )
