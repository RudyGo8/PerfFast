"""Final role simplification: keep SUPER_ADMIN plus 12 business roles.

删除 ADMIN / USER / system_admin 三个冗余角色，停用 admin / user 两个冗余内置账号，
只保留超级管理员（显示名「管理员」）。历史审计、部门与周期责任授权不动。
"""

from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op

revision = "20261203_final_roles"
down_revision = "20261203_phase1_action_grants"
branch_labels = None
depends_on = None

REMOVED_ROLE_FILTER = "code IN ('ADMIN', 'USER', 'system_admin')"
REMOVED_ROLE_IDS = f"SELECT id FROM sys_role WHERE {REMOVED_ROLE_FILTER}"


def upgrade() -> None:
    now = datetime.now(UTC)
    bind = op.get_bind()

    bind.execute(sa.text("""
        UPDATE sys_role
        SET name = '管理员',
            description = '平台唯一管理角色，拥有系统管理权限',
            updated_time = :now
        WHERE code = 'SUPER_ADMIN'
    """).bindparams(now=now))

    # 先清关联，再软删除角色：角色行保留给历史审计引用。
    for statement in (
        f"DELETE FROM sys_role_menus WHERE role_id IN ({REMOVED_ROLE_IDS})",
        f"DELETE FROM sys_user_roles WHERE role_id IN ({REMOVED_ROLE_IDS})",
        f"DELETE FROM sys_role_depts WHERE role_id IN ({REMOVED_ROLE_IDS})",
        f"DELETE FROM biz_user_role_dept WHERE role_id IN ({REMOVED_ROLE_IDS})",
        "DELETE FROM biz_field_permission WHERE target_type = 'role' "
        "AND target_value IN ('ADMIN', 'USER', 'system_admin')",
    ):
        bind.execute(sa.text(statement))

    bind.execute(sa.text(f"""
        UPDATE sys_role
        SET is_deleted = true, status = 1, deleted_time = :now, updated_time = :now
        WHERE {REMOVED_ROLE_FILTER} AND is_deleted = false
    """).bindparams(now=now))

    # 停用冗余内置账号；不把任何人提升为超级管理员。
    bind.execute(sa.text("""
        UPDATE sys_user
        SET status = 1,
            is_superuser = false,
            auth_revision = auth_revision + 1,
            updated_time = :now
        WHERE username IN ('admin', 'user') AND is_deleted = false
    """).bindparams(now=now))


def downgrade() -> None:
    # 被删除的角色菜单/用户授权与账号启停状态随环境而异，无法无损还原；
    # 需要回滚时从迁移前备份恢复独立库并核对后再切换。
    raise RuntimeError("Restore the pre-migration backup to a separate database and verify before switching.")
