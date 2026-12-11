"""P7 menu role scope per 1210 docs

Revision ID: 20261211_p7_menu_scope
Revises: 20261211_cross_menu_admin_only
Create Date: 2026-12-11 19:20:00.000000
"""

from typing import Sequence, Union

from alembic import op


revision: str = "20261211_p7_menu_scope"
down_revision: Union[str, None] = "20261211_cross_menu_admin_only"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _keep(menu_route: str, codes: str) -> None:
    op.execute(
        "DELETE FROM sys_role_menus WHERE menu_id = "
        f"(SELECT id FROM sys_menu WHERE route_name = '{menu_route}') "
        f"AND role_id NOT IN (SELECT id FROM sys_role WHERE code IN ({codes}))"
    )


def upgrade() -> None:
    # 01 完成情况录入：签约甲方只读可见；数据提供人等不可见
    op.execute(
        "INSERT INTO sys_role_menus (role_id, menu_id) "
        "SELECT r.id, m.id FROM sys_role r, sys_menu m "
        "WHERE r.code = 'contract_party_a' AND m.route_name = 'ModulePerfSelfEvaluation' "
        "AND NOT EXISTS (SELECT 1 FROM sys_role_menus rm WHERE rm.role_id = r.id AND rm.menu_id = m.id)"
    )
    _keep("ModulePerfSelfEvaluation", "'dept_head','editor','emt','coo','ceo','president_office_ops','hrbp','finance','contract_party_a','SUPER_ADMIN'")
    # 02 初审：仅运营 / COO / CEO
    _keep("ModulePerfInitialReview", "'coo','ceo','president_office_ops','SUPER_ADMIN'")
    # 03 校准：仅 EMT / COO / CEO
    _keep("ModulePerfScoreReview", "'emt','coo','ceo','SUPER_ADMIN'")
    # 04 述职：仅 COO / CEO
    _keep("ModulePerfPresentationScore", "'coo','ceo','SUPER_ADMIN'")
    # 05 组织绩效汇总：仅 COO / CEO
    _keep("ModulePerfPerfSummary", "'coo','ceo','SUPER_ADMIN'")
    # 06 跨部门互评：预留模块，仅管理员（超级管理员默认可见，无需授权行）
    _keep("ModulePerfCrossReview", "'SUPER_ADMIN'")


def downgrade() -> None:
    # 角色授权属于业务数据，不做自动回填；需要时在权限矩阵中重新授权。
    pass
