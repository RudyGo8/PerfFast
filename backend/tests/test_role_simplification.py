"""最终角色体系：13 个标准角色，管理员不绕过业务审批与签署资格。"""

from types import SimpleNamespace

import pytest

from app.core.exceptions import CustomException
from app.modules.perf.approval.engine import ApprovalOperator, _check_operator
from app.modules.perf.constants import ALL_ROLES, ROLE_SUPER_ADMIN
from app.modules.system.role.schema import RoleOutSchema


def test_standard_role_inventory_is_13():
    assert len(ALL_ROLES) == 12
    assert "system_admin" not in ALL_ROLES
    assert ROLE_SUPER_ADMIN == "SUPER_ADMIN"


def test_super_admin_is_the_only_system_role():
    role = RoleOutSchema(id=1, name="管理员", code="SUPER_ADMIN", status=0, duty_code=None)
    assert role.role_type == "system"


# 合约审批已统一走 P2 流程引擎，节点角色校验由下方 `_check_operator` 用例覆盖；
# 旧的 ContractService._assert_node_role 已随审批引擎接入删除，不再单独断言。


def test_approval_engine_has_no_admin_bypass():
    node = SimpleNamespace(assignee_id=2, approver_role="coo")
    operator = ApprovalOperator(id=1, role_codes=frozenset({ROLE_SUPER_ADMIN}))
    with pytest.raises(CustomException, match="无权处理该审批节点"):
        _check_operator(node, operator)
