"""repair only the president-office-ops read-only drift on contract_target

历史环境里 `president_office_ops` 在 `contract_target` 上的六个字段被物化为只读，
导致目标制定页无法新增/编辑、初审也无法按《搭建需求》调整权重与赋分上限。

本迁移**只修这一处已知漂移**，不重建整张字段权限矩阵：
- 仅更新 `target_type='role' / target_value='president_office_ops'` 且当前为 `read` 的行；
- 不动被考核人、编制者、财务、人力BP 以及任何人员级（`target_type='user'`）自定义授权；
- 缺失的行保持缺失，由 `field_perm_service._baseline` 的职责基线兜底，避免扩大配置面积。

Revision ID: 20261205_contract_field_perms
Revises: 20261205_contract_version
Create Date: 2026-12-05
"""

from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op

revision: str = "20261205_contract_field_perms"
down_revision: str = "20261205_contract_version"
branch_labels = None
depends_on = None

OPS_EDITABLE_FIELDS = (
    "indexName",
    "indexType",
    "measureDim",
    "yearTarget",
    "weight",
    "scoreCeiling",
)


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            """
            UPDATE biz_field_permission
            SET permission_level = 'edit', updated_time = :now
            WHERE object_code = 'contract_target'
              AND target_type = 'role'
              AND target_value = 'president_office_ops'
              AND field_code IN :fields
              AND permission_level = 'read'
            """
        ).bindparams(sa.bindparam("fields", expanding=True)),
        {"fields": list(OPS_EDITABLE_FIELDS), "now": datetime.now(UTC)},
    )


def downgrade() -> None:
    # 字段权限可能已被管理员按业务需要继续调整，无法判断哪些行仍是本迁移写入的值；
    # 结构未变，回退保持空操作，需要恢复数据时从迁移前备份核对后单独处理。
    pass
