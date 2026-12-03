"""Remove workflow grants from administration and assistant-editing duties."""

import sqlalchemy as sa
from alembic import op

revision = "20261203_phase1_action_grants"
down_revision = "20261203_phase1_roles"
branch_labels = None
depends_on = None

WORKFLOW_GRANTS = {
    "system_admin": (
        "contract:edit", "contract:submit", "contract:approve", "contract:sign",
        "index:submit", "index:approve",
        "review:save", "review:submit", "review:launch", "review:approve",
        "review:reject", "review:edit", "review:calibrate", "review:recalculate",
        "review:archive", "review:present", "review:cross",
    ),
    "editor": (
        "contract:submit", "contract:approve", "contract:sign", "demand:status",
        "review:submit", "review:launch", "review:approve", "review:reject", "review:cross",
    ),
}


def upgrade() -> None:
    revoke = sa.text("""
        DELETE FROM sys_role_menus
        WHERE role_id IN (SELECT id FROM sys_role WHERE duty_code = :duty)
          AND menu_id IN (SELECT id FROM sys_menu WHERE permission IN :permissions)
    """).bindparams(sa.bindparam("permissions", expanding=True))
    for duty, permissions in WORKFLOW_GRANTS.items():
        op.execute(revoke.bindparams(duty=duty, permissions=[f"module_perf:{value}" for value in permissions]))


def downgrade() -> None:
    raise RuntimeError("Restore or reconcile the original role grants from the pre-Phase 1 backup.")
