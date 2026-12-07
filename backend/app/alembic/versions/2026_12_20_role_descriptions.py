"""统一 13 个内置标准角色的职责描述，补齐存量库空白与模板占位文案。

仅更新为空、或仍为历史初始化占位文案的描述，不覆盖管理员已手工定制的其他文案。

Revision ID: 20261220_role_descriptions
Revises: 20261219_menu_legacy_cleanup
"""

from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op

revision = "20261220_role_descriptions"
down_revision = "20261219_menu_legacy_cleanup"
branch_labels = None
depends_on = None

LEGACY_PLACEHOLDER = "绩效责任角色，菜单和业务操作权限须独立授权"

ROLE_DESCRIPTIONS = {
    "SUPER_ADMIN": "平台唯一管理角色，拥有系统管理权限",
    "editor": "协助被考核人录入经营合约目标、维护战略与填报自评草稿，不可提交审批或签约",
    "coo": "负责公司全局指标终审、经营合约审批及组织绩效校准与终批",
    "ceo": "负责公司全局经营合约终审及组织绩效汇总核定与归档签批",
    "president_office_ops": "绩效运营主责角色，统筹周期与组织映射、指标库治理、合约流转、初审汇总及数据中心",
    "data_provider": "承接考核数据需求，提供指标达成数据与跨部门协同评价数据",
    "hrbp": "按考核周期负责对应部门的人力组织类指标目标协同填报与自评核验",
    "dept_head": "部门考核第一责任人，负责经营合约目标制定、乙方签约、自评填报提交及辅助编辑者授权",
    "emt": "按考核周期负责分管部门的指标变更审批、经营合约审核及绩效评价校准",
    "contract_party_a": "按考核周期代表公司与被考核部门完成经营合约甲方签署确认",
    "index_collab": "参与指标库协同共建，发起指标新增、变更、废弃及候选指标收录申请",
    "finance": "负责各考核部门财务类指标的目标值协同录入、实际达成核算与评价填报",
    "strategy_admin": "负责公司战略与一二级策略维护、季度战略执行跟踪更新",
}


def upgrade() -> None:
    now = datetime.now(UTC)
    bind = op.get_bind()
    stmt = sa.text(
        "UPDATE sys_role "
        "SET description = :description, updated_time = :now "
        "WHERE code = :code AND is_deleted = false "
        "AND (description IS NULL OR trim(description) = '' OR description = :placeholder)"
    )
    for code, description in ROLE_DESCRIPTIONS.items():
        bind.execute(
            stmt.bindparams(
                code=code,
                description=description,
                placeholder=LEGACY_PLACEHOLDER,
                now=now,
            )
        )


def downgrade() -> None:
    now = datetime.now(UTC)
    bind = op.get_bind()
    stmt = sa.text(
        "UPDATE sys_role "
        "SET description = :placeholder, updated_time = :now "
        "WHERE code = :code AND is_deleted = false AND description = :description"
    )
    for code, description in ROLE_DESCRIPTIONS.items():
        if code == "SUPER_ADMIN":
            continue
        bind.execute(
            stmt.bindparams(
                code=code,
                description=description,
                placeholder=LEGACY_PLACEHOLDER,
                now=now,
            )
        )
