"""最终角色体系：13 个标准角色，管理员不绕过业务审批与签署资格。"""

from types import SimpleNamespace

import pytest
from test_role_dept_safety import db, super_auth  # noqa: F401, F811

from app.core.exceptions import CustomException
from app.modules.perf.approval.engine import ApprovalOperator, _check_operator
from app.modules.perf.constants import ALL_ROLES, ROLE_SUPER_ADMIN
from app.modules.perf.contract.contract_service import NODE_REVIEW, ContractService
from app.modules.system.role.schema import RoleOutSchema


def test_standard_role_inventory_is_13():
    assert len(ALL_ROLES) == 12
    assert "system_admin" not in ALL_ROLES
    assert ROLE_SUPER_ADMIN == "SUPER_ADMIN"


def test_super_admin_is_the_only_system_role():
    role = RoleOutSchema(id=1, name="管理员", code="SUPER_ADMIN", status=0, duty_code=None)
    assert role.role_type == "system"


@pytest.mark.asyncio
async def test_superuser_cannot_bypass_contract_node_role(db, super_auth):  # noqa: F811
    with pytest.raises(CustomException, match="角色权限"):
        await ContractService(super_auth, db)._assert_node_role(
            contract=SimpleNamespace(emt_id=None), node=NODE_REVIEW
        )


def test_approval_engine_has_no_admin_bypass():
    node = SimpleNamespace(assignee_id=2, approver_role="coo")
    operator = ApprovalOperator(id=1, role_codes=frozenset({ROLE_SUPER_ADMIN}))
    with pytest.raises(CustomException, match="无权处理该审批节点"):
        _check_operator(node, operator)
