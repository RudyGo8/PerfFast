"""仅为总裁办运营补齐系统用户列表查询授权，保留已有角色配置。"""

import sqlalchemy as sa
from alembic import op

revision = "20261230_ops_user_query"
down_revision = "20261223_user_feishu_sync"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(sa.text("""
        INSERT INTO sys_role_menus (role_id, menu_id)
        SELECT r.id, m.id
        FROM sys_role r CROSS JOIN sys_menu m
        WHERE r.code = 'president_office_ops' AND r.duty_code = 'president_office_ops'
          AND r.is_deleted = false AND m.is_deleted = false
          AND (m.route_name = 'System' OR m.permission = 'module_system:user:query')
          AND NOT EXISTS (
              SELECT 1 FROM sys_role_menus old WHERE old.role_id = r.id AND old.menu_id = m.id
          )
    """))


def downgrade() -> None:
    # 无法区分管理员原有授权与迁移补齐的记录，回退时保留。
    pass
