"""repair only the score-review field-permission drift on score_review

历史环境把 `score_review` 上几个必需可写字段物化成了只读/隐藏，导致《经营合约管理系统
详细设计方案 V1.1》§4.7 的初审与得分评审在真实库中无法提交：

- §4.7.1 初评：总裁办运营逐条填写初审情况说明与单项得分 → `initialScore` 必须可写；
- §4.7.2 得分评审：分管 EMT 与 COO 两轮都可做分数校正（`score_reviews` 的
  emtAdjust/teamAdjust/aiAdjust/ceoAdjust 与 finalScore），页面要展示「80 + 2」的调整过程
  → 两轮的 `finalScore` 可写、`initialScore` 只读可见；
- §1.3.3 权限矩阵：得分评审 EMT ●（本人环节）、COO ●（本人环节），CEO/运营 ○ 只读，
  被考核人/编辑者/数据提供人「不可见」。

本迁移**只修这一处已知漂移**，不重建整张字段权限矩阵：
- 仅更新 `target_type='role'` 且命中下表角色/字段、当前级别不是目标级别的行；
- 不新增缺失行（缺失由 `field_perm_service._baseline` 的职责基线兜底）；
- 不动被考核人、编制者、财务、人力BP 的 `hidden`（权限矩阵得分评审「不可见」）；
- 不动任何人员级（`target_type='user'`）自定义授权。

Revision ID: 20261215_p73_review_field_perms
Revises: 20261215_p8_summary_snapshot
Create Date: 2026-12-15
"""

from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op

revision: str = "20261215_p73_review_field_perms"
down_revision: str = "20261215_p8_summary_snapshot"
branch_labels = None
depends_on = None

# 角色 → 字段 → 目标级别（按 §1.3.3 权限矩阵与 §4.7 评审流程）
REPAIRS: dict[str, dict[str, str]] = {
    "president_office_ops": {"initialScore": "edit"},
    "emt": {"initialScore": "read", "finalScore": "edit"},
    "coo": {"initialScore": "read", "finalScore": "edit"},
}


def upgrade() -> None:
    bind = op.get_bind()
    now = datetime.now(UTC)
    for role, fields in REPAIRS.items():
        for field_code, level in fields.items():
            bind.execute(
                sa.text(
                    """
                    UPDATE biz_field_permission
                    SET permission_level = :level, updated_time = :now
                    WHERE object_code = 'score_review'
                      AND target_type = 'role'
                      AND target_value = :role
                      AND field_code = :field_code
                      AND permission_level <> :level
                    """
                ),
                {"level": level, "now": now, "role": role, "field_code": field_code},
            )


def downgrade() -> None:
    # 字段权限可能已被管理员按业务需要继续调整，无法判断哪些行仍是本迁移写入的值；
    # 结构未变，回退保持空操作，需要恢复数据时从迁移前备份核对后单独处理。
    pass
