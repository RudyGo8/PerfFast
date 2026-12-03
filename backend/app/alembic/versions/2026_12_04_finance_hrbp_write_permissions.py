"""授予财务/人力BP 在经营合约目标制定与指标自评中的受限写权限。

只放开四个可写字段与四个页面动作，指标类型/部门/状态仍由服务层强制校验：
- 财务：全部考核部门的财务指标（目标值、权重、完成值）；
- 人力BP：周期人员映射责任部门的团队管理指标（目标值、权重、完成值）。
"""

from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op

revision = "20261204_finance_hrbp_write"
down_revision = "20261203_final_roles"
branch_labels = None
depends_on = None

FIELD_GRANTS = (
    ("contract_target", ("yearTarget", "weight")),
    ("self_evaluation", ("selfEvalDesc", "itemScore")),
)

ROLE_GRANTS = {
    "finance": (
        "module_perf:contract:query",
        "module_perf:contract:edit",
        "module_perf:review:query",
        "module_perf:review:save",
    ),
    "hrbp": (
        "module_perf:contract:edit",
        "module_perf:review:save",
    ),
}


def _grant(code: str, permission: str) -> None:
    op.execute(sa.text("""
        WITH RECURSIVE menus(id, parent_id) AS (
            SELECT id, parent_id FROM sys_menu WHERE permission = :permission AND status = 0 AND NOT is_deleted
            UNION
            SELECT m.id, m.parent_id FROM sys_menu m JOIN menus child ON m.id = child.parent_id
            WHERE m.status = 0 AND NOT m.is_deleted
        )
        INSERT INTO sys_role_menus (role_id, menu_id)
        SELECT r.id, m.id FROM menus m CROSS JOIN sys_role r
        WHERE r.code = :code AND r.status = 0 AND NOT r.is_deleted
        ON CONFLICT (role_id, menu_id) DO NOTHING
    """).bindparams(code=code, permission=permission))


def upgrade() -> None:
    now = datetime.now(UTC)
    for object_code, field_codes in FIELD_GRANTS:
        statement = sa.text("""
            UPDATE biz_field_permission
            SET permission_level = 'edit', updated_time = :now
            WHERE object_code = :object_code
              AND field_code IN :field_codes
              AND target_type = 'role'
              AND target_value IN ('finance', 'hrbp')
              AND is_deleted = false
        """).bindparams(sa.bindparam("field_codes", expanding=True))
        op.execute(
            statement.bindparams(
                now=now,
                object_code=object_code,
                field_codes=list(field_codes),
            )
        )
    for code, permissions in ROLE_GRANTS.items():
        for permission in permissions:
            _grant(code, permission)


def downgrade() -> None:
    # 字段权限与菜单授权可能已被管理员按业务需要调整，无法无损回退；
    # 需要回滚时从迁移前备份恢复独立库并核对后再切换。
    raise RuntimeError("Restore the pre-migration backup to a separate database and verify before switching.")
