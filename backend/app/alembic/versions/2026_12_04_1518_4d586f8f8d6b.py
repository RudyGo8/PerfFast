"""strategy core annual relations and tracking history

Revision ID: 4d586f8f8d6b
Revises: 20261212_index_permissions
Create Date: 2026-12-04 15:18:11.959120

"""

from uuid import uuid4

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "4d586f8f8d6b"
down_revision: str = "20261212_index_permissions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "biz_strategy_tracking_revision",
        sa.Column("tracking_id", sa.Integer(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column(
            "snapshot",
            postgresql.JSONB(astext_type=sa.Text())
            .with_variant(sa.JSON(), "mysql")
            .with_variant(sa.JSON(), "sqlite"),
            nullable=False,
        ),
        sa.Column(
            "id", sa.Integer(), autoincrement=True, nullable=False, comment="主键ID"
        ),
        sa.Column(
            "uuid", sa.String(length=64), nullable=False, comment="UUID全局唯一标识"
        ),
        sa.Column(
            "is_deleted",
            sa.Boolean(),
            nullable=False,
            comment="是否已删除(0:未删除 1:已删除)",
        ),
        sa.Column(
            "created_time",
            sa.DateTime(timezone=True),
            nullable=False,
            comment="创建时间",
        ),
        sa.Column(
            "updated_time",
            sa.DateTime(timezone=True),
            nullable=False,
            comment="更新时间",
        ),
        sa.Column(
            "deleted_time",
            sa.DateTime(timezone=True),
            nullable=True,
            comment="删除时间",
        ),
        sa.Column("created_id", sa.Integer(), nullable=True, comment="创建人ID"),
        sa.Column("updated_id", sa.Integer(), nullable=True, comment="更新人ID"),
        sa.Column("deleted_id", sa.Integer(), nullable=True, comment="删除人ID"),
        sa.ForeignKeyConstraint(
            ["tracking_id"],
            ["biz_strategy_l1_tracking.id"],
            name=op.f(
                "fk_biz_strategy_tracking_revision_tracking_id_biz_strategy_l1_tracking"
            ),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_biz_strategy_tracking_revision")),
        sa.UniqueConstraint(
            "tracking_id", "revision", name="uq_strategy_tracking_revision"
        ),
        comment="战略季度监控历史版本",
    )
    with op.batch_alter_table(
        "biz_strategy_tracking_revision", schema=None
    ) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_biz_strategy_tracking_revision_created_id"),
            ["created_id"],
            unique=False,
        )
        batch_op.create_index(
            batch_op.f("ix_biz_strategy_tracking_revision_created_time"),
            ["created_time"],
            unique=False,
        )
        batch_op.create_index(
            batch_op.f("ix_biz_strategy_tracking_revision_deleted_id"),
            ["deleted_id"],
            unique=False,
        )
        batch_op.create_index(
            batch_op.f("ix_biz_strategy_tracking_revision_id"), ["id"], unique=False
        )
        batch_op.create_index(
            batch_op.f("ix_biz_strategy_tracking_revision_is_deleted"),
            ["is_deleted"],
            unique=False,
        )
        batch_op.create_index(
            batch_op.f("ix_biz_strategy_tracking_revision_updated_id"),
            ["updated_id"],
            unique=False,
        )
        batch_op.create_index(
            batch_op.f("ix_biz_strategy_tracking_revision_uuid"), ["uuid"], unique=True
        )

    with op.batch_alter_table("biz_strategy", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column(
                "year",
                sa.Integer(),
                nullable=True,
                comment="战略年度，待核实的历史行可为空",
            )
        )
        batch_op.create_check_constraint(
            batch_op.f("ck_biz_strategy_valid_year"), "year BETWEEN 1000 AND 9999"
        )
        batch_op.create_index(
            "ix_strategy_year_active_order",
            ["year", "is_deleted", "status", "sort_order", "id"],
            unique=False,
        )
        batch_op.create_index(
            "uq_strategy_year_name_active",
            ["year", "name"],
            unique=True,
            postgresql_where=sa.text("NOT is_deleted"),
            sqlite_where=sa.text("NOT is_deleted"),
        )

    with op.batch_alter_table("biz_strategy_l1", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column(
                "measurement_dimension",
                sa.Text(),
                nullable=True,
                comment="一级策略衡量维度",
            )
        )
        batch_op.create_index(
            "ix_strategy_l1_parent_order",
            ["strategy_id", "is_deleted", "status", "sort_order", "id"],
            unique=False,
        )
        batch_op.create_index(
            "uq_strategy_l1_parent_name_active",
            ["strategy_id", "name"],
            unique=True,
            postgresql_where=sa.text("NOT is_deleted"),
            sqlite_where=sa.text("NOT is_deleted"),
        )

    with op.batch_alter_table("biz_strategy_l1_tracking", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column(
                "revision", sa.Integer(), server_default=sa.text("1"), nullable=False
            )
        )
        batch_op.create_check_constraint(
            batch_op.f("ck_biz_strategy_l1_tracking_valid_quarter"),
            "quarter IN ('q1', 'q2', 'q3', 'q4', 'year')",
        )
        batch_op.create_check_constraint(
            batch_op.f("ck_biz_strategy_l1_tracking_valid_percent"),
            "progress_percent BETWEEN 0 AND 200",
        )
        batch_op.create_check_constraint(
            batch_op.f("ck_biz_strategy_l1_tracking_positive_revision"), "revision >= 1"
        )
        batch_op.create_index(
            "ix_strategy_tracking_period_quarter",
            ["period", "quarter", "is_deleted", "strategy_l1_id"],
            unique=False,
        )

    with op.batch_alter_table("biz_strategy_l2", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column(
                "index_id",
                sa.Integer(),
                nullable=True,
                comment="正式战略指标库 ID（存量未核实的绑定为空）",
            )
        )
        batch_op.create_index(
            batch_op.f("ix_biz_strategy_l2_index_id"), ["index_id"], unique=False
        )
        batch_op.create_index(
            "ix_strategy_l2_parent_order",
            ["level1_id", "is_deleted", "status", "sort_order", "id"],
            unique=False,
        )
        batch_op.create_index(
            "uq_strategy_l2_parent_name_active",
            ["level1_id", "name"],
            unique=True,
            postgresql_where=sa.text("NOT is_deleted"),
            sqlite_where=sa.text("NOT is_deleted"),
        )
        batch_op.create_foreign_key(
            batch_op.f("fk_biz_strategy_l2_index_id_biz_index_library"),
            "biz_index_library",
            ["index_id"],
            ["id"],
            ondelete="RESTRICT",
        )

    with op.batch_alter_table("biz_strategy_l2_dept_map", schema=None) as batch_op:
        batch_op.create_check_constraint(
            batch_op.f("ck_biz_strategy_l2_dept_map_valid_relation"),
            "relation IN ('host', 'contract')",
        )
        batch_op.create_index(
            "ix_strategy_l2_dept_lookup",
            ["dept_id", "relation", "is_deleted", "strategy_l2_id"],
            unique=False,
        )

    _grant_strategy_permissions()


ROLES = (
    "SUPER_ADMIN",
    "president_office_ops",
    "ceo",
    "coo",
    "emt",
    "dept_head",
    "editor",
    "contract_party_a",
    "index_collab",
    "data_provider",
    "finance",
    "hrbp",
    "strategy_admin",
)
MAINTAINERS = ("SUPER_ADMIN", "president_office_ops", "strategy_admin")
MAINTAIN = "module_perf:strategy:maintain"


def _grant_strategy_permissions() -> None:
    db = op.get_bind()
    parent_id = db.execute(
        sa.text(
            "SELECT id FROM sys_menu WHERE route_name = 'ModulePerfQuarterlyTracking' AND NOT is_deleted"
        )
    ).scalar()
    # 空库在迁移后由系统种子导入同一组权限。
    if parent_id is None:
        return
    db.execute(
        sa.text("""
        INSERT INTO sys_menu (
            name, title, type, "order", permission, status, uuid, parent_id, hidden, keep_alive,
            always_show, affix, is_iframe, is_hide_tab, show_badge, is_deleted, created_time, updated_time
        )
        SELECT '维护战略与季度监控', '维护战略与季度监控', 3, 2, CAST(:permission AS VARCHAR(100)), 0, :uuid, :parent_id,
               false, true, false, false, false, false, false, false, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP
        WHERE NOT EXISTS (SELECT 1 FROM sys_menu WHERE permission = :permission AND NOT is_deleted)
    """),
        {"permission": MAINTAIN, "uuid": str(uuid4()), "parent_id": parent_id},
    )

    grant = sa.text("""
        WITH RECURSIVE menus(id, parent_id) AS (
            SELECT id, parent_id FROM sys_menu
            WHERE permission = :permission AND status = 0 AND NOT is_deleted
            UNION
            SELECT p.id, p.parent_id FROM sys_menu p JOIN menus c ON p.id = c.parent_id
            WHERE p.status = 0 AND NOT p.is_deleted
        )
        INSERT INTO sys_role_menus (role_id, menu_id)
        SELECT r.id, m.id FROM menus m CROSS JOIN sys_role r
        WHERE r.code IN :codes AND NOT r.is_deleted
          AND NOT EXISTS (SELECT 1 FROM sys_role_menus g WHERE g.role_id = r.id AND g.menu_id = m.id)
    """).bindparams(sa.bindparam("codes", expanding=True))
    db.execute(grant, {"codes": ROLES, "permission": "module_perf:strategy:query"})
    db.execute(grant, {"codes": MAINTAINERS, "permission": MAINTAIN})


def downgrade() -> None:
    op.execute(sa.text("""
        DELETE FROM sys_role_menus WHERE menu_id IN (SELECT id FROM sys_menu WHERE permission = :permission)
    """).bindparams(permission=MAINTAIN))
    op.execute(
        sa.text("DELETE FROM sys_menu WHERE permission = :permission").bindparams(
            permission=MAINTAIN
        )
    )
    with op.batch_alter_table("biz_strategy_l2_dept_map", schema=None) as batch_op:
        batch_op.drop_index("ix_strategy_l2_dept_lookup")
        batch_op.drop_constraint(
            batch_op.f("ck_biz_strategy_l2_dept_map_valid_relation"), type_="check"
        )

    with op.batch_alter_table("biz_strategy_l2", schema=None) as batch_op:
        batch_op.drop_constraint(
            batch_op.f("fk_biz_strategy_l2_index_id_biz_index_library"),
            type_="foreignkey",
        )
        batch_op.drop_index(
            "uq_strategy_l2_parent_name_active",
            postgresql_where=sa.text("NOT is_deleted"),
            sqlite_where=sa.text("NOT is_deleted"),
        )
        batch_op.drop_index("ix_strategy_l2_parent_order")
        batch_op.drop_index(batch_op.f("ix_biz_strategy_l2_index_id"))
        batch_op.drop_column("index_id")

    with op.batch_alter_table("biz_strategy_l1_tracking", schema=None) as batch_op:
        batch_op.drop_index("ix_strategy_tracking_period_quarter")
        for name in ("valid_quarter", "valid_percent", "positive_revision"):
            batch_op.drop_constraint(
                batch_op.f(f"ck_biz_strategy_l1_tracking_{name}"), type_="check"
            )
        batch_op.drop_column("revision")

    with op.batch_alter_table("biz_strategy_l1", schema=None) as batch_op:
        batch_op.drop_index(
            "uq_strategy_l1_parent_name_active",
            postgresql_where=sa.text("NOT is_deleted"),
            sqlite_where=sa.text("NOT is_deleted"),
        )
        batch_op.drop_index("ix_strategy_l1_parent_order")
        batch_op.drop_column("measurement_dimension")

    with op.batch_alter_table("biz_strategy", schema=None) as batch_op:
        batch_op.drop_index(
            "uq_strategy_year_name_active",
            postgresql_where=sa.text("NOT is_deleted"),
            sqlite_where=sa.text("NOT is_deleted"),
        )
        batch_op.drop_index("ix_strategy_year_active_order")
        batch_op.drop_constraint(
            batch_op.f("ck_biz_strategy_valid_year"), type_="check"
        )
        batch_op.drop_column("year")

    with op.batch_alter_table(
        "biz_strategy_tracking_revision", schema=None
    ) as batch_op:
        batch_op.drop_index(batch_op.f("ix_biz_strategy_tracking_revision_uuid"))
        batch_op.drop_index(batch_op.f("ix_biz_strategy_tracking_revision_updated_id"))
        batch_op.drop_index(batch_op.f("ix_biz_strategy_tracking_revision_is_deleted"))
        batch_op.drop_index(batch_op.f("ix_biz_strategy_tracking_revision_id"))
        batch_op.drop_index(batch_op.f("ix_biz_strategy_tracking_revision_deleted_id"))
        batch_op.drop_index(
            batch_op.f("ix_biz_strategy_tracking_revision_created_time")
        )
        batch_op.drop_index(batch_op.f("ix_biz_strategy_tracking_revision_created_id"))

    op.drop_table("biz_strategy_tracking_revision")
