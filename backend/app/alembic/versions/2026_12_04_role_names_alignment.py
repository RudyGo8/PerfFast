"""Align standard role names with the requirement PDF and normalize duty_code.

13 standard roles = SUPER_ADMIN + 12 business roles. `duty_code` remains an internal
compatibility field (== code for the 12 business roles) and is never configured manually.
DB columns stay untouched; only display names and the compatibility field are normalized.
"""

from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op

revision = "20261204_role_names"
down_revision = "20261204_finance_hrbp_write"
branch_labels = None
depends_on = None

ROLE_NAMES = {
    "SUPER_ADMIN": "系统管理员",
    "dept_head": "被考核人/经营合约乙方",
    "editor": "辅助编辑者",
    "emt": "分管EMT",
    "coo": "COO",
    "ceo": "CEO",
    "president_office_ops": "总裁办运营",
    "data_provider": "数据提供人",
    "hrbp": "人力BP角色",
    "contract_party_a": "经营合约甲方",
    "index_collab": "指标协同管理人员",
    "finance": "财务角色",
    "strategy_admin": "战略管理角色",
}

# 迁移前的展示名，供 downgrade 恢复。
LEGACY_NAMES = {
    "SUPER_ADMIN": "管理员",
    "dept_head": "部门负责人",
    "editor": "编制人",
    "emt": "EMT分管领导",
    "coo": "COO",
    "ceo": "CEO",
    "president_office_ops": "总裁办运营",
    "data_provider": "数据提供方",
    "hrbp": "人力BP",
    "contract_party_a": "签约甲方",
    "index_collab": "指标协同管理",
    "finance": "财务角色",
    "strategy_admin": "战略管理角色",
}

BUSINESS_ROLE_CODES = tuple(code for code in ROLE_NAMES if code != "SUPER_ADMIN")


def _update_names(names: dict[str, str], now: datetime) -> None:
    bind = op.get_bind()
    for code, name in names.items():
        bind.execute(
            sa.text(
                "UPDATE sys_role SET name = :name, updated_time = :now "
                "WHERE code = :code AND is_deleted = false"
            ).bindparams(name=name, code=code, now=now)
        )


def upgrade() -> None:
    now = datetime.now(UTC)
    _update_names(ROLE_NAMES, now)
    # 职责编码与角色编码固定关联，种子/历史数据缺失时补齐；管理员不配置绩效职责。
    codes = ", ".join(f"'{code}'" for code in BUSINESS_ROLE_CODES)
    op.get_bind().execute(
        sa.text(
            f"UPDATE sys_role SET duty_code = code, system_scope_enabled = false, updated_time = :now "
            f"WHERE code IN ({codes}) AND is_deleted = false"
        ).bindparams(now=now)
    )


def downgrade() -> None:
    _update_names(LEGACY_NAMES, datetime.now(UTC))
