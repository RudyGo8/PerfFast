"""为统一角色补充绩效职责与系统数据范围配置。"""

import sqlalchemy as sa
from alembic import op

revision = "20261203_unified_role_config"
down_revision = "20261203_contract_menu_titles"
branch_labels = None
depends_on = None

# 固定记录迁移前的职责编码，后续新增职责不会改变历史回填结果。
LEGACY_DUTIES = (
    "dept_head",
    "editor",
    "emt",
    "coo",
    "ceo",
    "president_office_ops",
    "system_admin",
    "data_provider",
    "hrbp",
    "contract_party_a",
    "index_collab",
    "finance",
    "strategy_admin",
)


roles = sa.table(
    "sys_role",
    sa.column("code", sa.String()),
    sa.column("duty_code", sa.String()),
    sa.column("system_scope_enabled", sa.Boolean()),
)


def upgrade() -> None:
    op.add_column("sys_role", sa.Column("duty_code", sa.String(64), nullable=True, comment="绩效职责编码"))
    op.add_column(
        "sys_role",
        sa.Column(
            "system_scope_enabled",
            sa.Boolean(),
            server_default=sa.true(),
            nullable=False,
            comment="是否启用系统数据范围",
        ),
    )
    op.execute(
        roles.update()
        .where(roles.c.code.in_(LEGACY_DUTIES))
        .values(duty_code=roles.c.code, system_scope_enabled=False)
    )


def downgrade() -> None:
    legacy = roles.c.code.in_(LEGACY_DUTIES)
    changed = sa.or_(
        sa.and_(legacy, sa.or_(roles.c.duty_code.is_distinct_from(roles.c.code), roles.c.system_scope_enabled.is_(True))),
        sa.and_(~legacy, sa.or_(roles.c.duty_code.is_not(None), roles.c.system_scope_enabled.is_(False))),
    )
    if op.get_bind().scalar(sa.select(1).select_from(roles).where(changed).limit(1)):
        raise RuntimeError("存在旧版本无法保留的统一角色配置，无法安全回退")
    op.drop_column("sys_role", "system_scope_enabled")
    op.drop_column("sys_role", "duty_code")
