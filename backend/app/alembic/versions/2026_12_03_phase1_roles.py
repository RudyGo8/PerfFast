"""Add missing responsibility roles and restrict legacy USER grants."""

from datetime import UTC, date, datetime
from uuid import uuid4

import sqlalchemy as sa
from alembic import op

revision = "20261203_phase1_roles"
down_revision = "20261203_review_menu_titles"
branch_labels = None
depends_on = None

ROLE_GRANTS = (
    ("index_collab", "指标协同管理", "module_perf:index:query"),
    ("finance", "财务角色", "module_perf:demand:query"),
    ("strategy_admin", "战略管理角色", "module_perf:strategy:query"),
)


def upgrade() -> None:
    now = datetime.now(UTC)
    for order, (code, name, permission) in enumerate(ROLE_GRANTS, start=94):
        op.execute(sa.text("""
            INSERT INTO sys_role
                (code, name, "order", status, data_scope, duty_code, system_scope_enabled,
                 uuid, is_deleted, created_time, updated_time)
            SELECT :code, :name, :role_order, 0, 1, :code, false, :uuid, false, :now, :now
            WHERE NOT EXISTS (SELECT 1 FROM sys_role WHERE code = :code)
        """).bindparams(code=code, name=name, role_order=order, uuid=str(uuid4()), now=now))
        _grant(code, permission)
        _grant(code, "module_perf:dashboard:query")
        _grant(code, "module_perf:period:query")

    op.execute(sa.text("""
        DELETE FROM sys_role_menus WHERE role_id = (SELECT id FROM sys_role WHERE code = 'USER')
        AND menu_id IN (
            SELECT id FROM sys_menu WHERE
                (permission LIKE 'module_perf:%' AND permission <> 'module_perf:dashboard:query')
                OR permission LIKE 'module_system:user:%' OR permission LIKE 'module_system:role:%'
        )
    """))
    _grant("USER", "module_perf:dashboard:query")

    op.execute(sa.text("""
        INSERT INTO biz_period
            (period_code, name, start_date, end_date, is_current, status, uuid,
             is_deleted, created_time, updated_time)
        SELECT '26H2', '2026年下半年', :start_date, :end_date, false, 0, :uuid, false, :now, :now
        WHERE NOT EXISTS (SELECT 1 FROM biz_period WHERE period_code = '26H2')
    """).bindparams(start_date=date(2026, 7, 1), end_date=date(2026, 12, 31), uuid=str(uuid4()), now=now))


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


def downgrade() -> None:
    # The prior role assignments were environment-specific. Only the pre-upgrade
    # database backup can restore them without guessing or removing later work.
    raise RuntimeError("Restore the pre-Phase 1 database backup to a separate database and verify before switching.")
