"""经营合约 · 四列审批意见（P0-6）端到端测试。

覆盖需求「二次修改 4」「三次修改 2」：审批人逐条填的意见，被考核人能在目标制定页看到。

1. 四个审批节点各写一条意见 → 四列分别落库、互不覆盖；
2. 非当前节点的列被拒绝（防越权改写他人意见）、重复 target_id / 超长意见被拒绝；
3. 驳回后重新提交，历史意见仍保留可查。

走真实 HTTP 路由（admin 是超管，可逐级审批），业务前置数据（周期 / 部门画像）直接落库。
"""

from __future__ import annotations

import asyncio
import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.config.setting import settings
from app.modules.perf.org.model import DeptProfileModel
from app.modules.perf.period.model import PeriodModel
from app.modules.system.dept.model import DeptModel
from app.modules.system.user.model import UserModel

CONTRACT_API = "/perf/contract"


async def _seed_business_data(*, period_code: str, dept_code: str) -> dict[str, int]:
    """播种一个考核部门画像 + 一个考核周期（目标制定页的必填前置）。"""
    engine = create_async_engine(settings.ASYNC_DB_URI)
    try:
        async with AsyncSession(engine) as db, db.begin():
            admin = (await db.execute(select(UserModel).where(UserModel.username == "admin"))).scalars().first()
            assert admin is not None, "conftest 应已导入种子用户"
            dept = DeptModel(
                name=f"意见测试部门-{dept_code}",
                code=dept_code,
                status=0,
                order=1,
                created_id=admin.id,
                updated_id=admin.id,
            )
            db.add(dept)
            await db.flush()
            db.add(
                DeptProfileModel(
                    dept_id=dept.id,
                    dept_type="职能部门",
                    head_id=admin.id,
                    head_name=admin.name,
                    party_a_id=admin.id,
                    party_a_name=admin.name,
                    created_id=admin.id,
                    updated_id=admin.id,
                )
            )
            period = PeriodModel(
                period_code=period_code,
                name=f"意见测试周期-{period_code}",
                is_current=True,
                created_id=admin.id,
                updated_id=admin.id,
            )
            db.add(period)
            await db.flush()
            return {"dept_id": dept.id, "period_id": period.id}
    finally:
        await engine.dispose()


@pytest.fixture
def business_data(auth_headers: dict[str, str]) -> dict[str, int]:
    """依赖 `auth_headers` 先触发 conftest 的建表 / 迁移，再播种独立部门与周期。"""
    suffix = uuid.uuid4().hex[:10]
    return asyncio.run(_seed_business_data(period_code=f"T{suffix[:8]}", dept_code=f"T{suffix}"))


def _data(response: Any) -> Any:
    assert response.status_code == 200, response.text
    body = response.json()
    assert body.get("code") == 0, body
    return body["data"]


def _create_contract(client: TestClient, headers: dict[str, str], business: dict[str, int]) -> tuple[int, list[int]]:
    """保存一张两条目标的合约（60 + 40 = 100），返回合约 ID 与目标 ID。"""
    payload = {
        "dept_id": business["dept_id"],
        "period_id": business["period_id"],
        "targets": [
            {
                "source": "manual",
                "index_name": "部门营收达成率",
                "index_type": "业务指标",
                "measure_dimension": "实际营收 / 目标营收",
                "annual_target": "100%",
                "weight": "60",
            },
            {
                "source": "manual",
                "index_name": "客户满意度",
                "index_type": "业务指标",
                "measure_dimension": "满意度调研得分",
                "annual_target": "≥90分",
                "weight": "40",
            },
        ],
    }
    detail = _data(client.post(f"{CONTRACT_API}/target/save", json=payload, headers=headers))
    return detail["id"], [target["id"] for target in detail["targets"]]


def _submit(client: TestClient, headers: dict[str, str], contract_id: int) -> dict[str, Any]:
    return _data(client.post(f"{CONTRACT_API}/target/submit", json={"contract_id": contract_id}, headers=headers))


def _approve(
    client: TestClient,
    headers: dict[str, str],
    contract_id: int,
    *,
    opinions: list[dict[str, Any]] | None = None,
) -> Any:
    """调用审批接口并返回原始响应（失败场景需要断言状态码）。"""
    payload: dict[str, Any] = {"contract_id": contract_id}
    if opinions is not None:
        payload["opinions"] = opinions
    return client.post(f"{CONTRACT_API}/approve", json=payload, headers=headers)


def _detail(client: TestClient, headers: dict[str, str], contract_id: int) -> dict[str, Any]:
    return _data(client.get(f"{CONTRACT_API}/detail/{contract_id}", headers=headers))


def _reject(client: TestClient, headers: dict[str, str], contract_id: int, comment: str) -> dict[str, Any]:
    return _data(client.post(f"{CONTRACT_API}/reject", json={"contract_id": contract_id, "comment": comment}, headers=headers))


def _target(detail: dict[str, Any], target_id: int) -> dict[str, Any]:
    return next(target for target in detail["targets"] if target["id"] == target_id)


def _opinions(detail: dict[str, Any], target_id: int) -> dict[str, Any]:
    row = _target(detail, target_id)
    return {field: row[field] for field in ("review_opinion", "emt_opinion", "coo_opinion", "ceo_opinion")}


def test_four_nodes_write_their_own_opinion(
    test_client: TestClient,
    auth_headers: dict[str, str],
    business_data: dict[str, int],
) -> None:
    """四个节点各写一条 → 四列分别落库、互不覆盖，目标制定页数据源同步可见。"""
    contract_id, target_ids = _create_contract(test_client, auth_headers, business_data)
    first, second = target_ids
    assert _submit(test_client, auth_headers, contract_id)["approval_status"] == "pending_review"

    detail = _data(_approve(test_client, auth_headers, contract_id, opinions=[{"target_id": first, "review_opinion": "初审：营收口径再核对"}]))
    assert detail["approval_status"] == "pending_emt"
    assert _opinions(detail, first) == {"review_opinion": "初审：营收口径再核对", "emt_opinion": None, "coo_opinion": None, "ceo_opinion": None}

    detail = _data(_approve(test_client, auth_headers, contract_id, opinions=[{"target_id": first, "emt_opinion": "EMT：同意，关注毛利率"}]))
    assert detail["approval_status"] == "pending_coo"
    assert _opinions(detail, first) == {"review_opinion": "初审：营收口径再核对", "emt_opinion": "EMT：同意，关注毛利率", "coo_opinion": None, "ceo_opinion": None}

    detail = _data(_approve(test_client, auth_headers, contract_id, opinions=[{"target_id": first, "coo_opinion": "COO：目标值偏低，明年上调"}]))
    assert detail["approval_status"] == "pending_ceo"
    detail = _data(_approve(test_client, auth_headers, contract_id, opinions=[{"target_id": first, "ceo_opinion": "CEO：按此执行"}]))
    assert detail["approval_status"] == "ceo_approved"

    assert _opinions(detail, first) == {
        "review_opinion": "初审：营收口径再核对",
        "emt_opinion": "EMT：同意，关注毛利率",
        "coo_opinion": "COO：目标值偏低，明年上调",
        "ceo_opinion": "CEO：按此执行",
    }
    # 未填意见的目标行保持为空，不受同一次审批中其他目标影响
    assert _opinions(detail, second) == {"review_opinion": None, "emt_opinion": None, "coo_opinion": None, "ceo_opinion": None}

    # 目标制定页数据源（target/sheet）同样返回四列
    sheet = _data(test_client.get(f"{CONTRACT_API}/target/sheet", params={"contract_id": contract_id}, headers=auth_headers))
    assert _opinions(sheet, first) == _opinions(detail, first)


def test_other_node_opinion_and_bad_payload_are_rejected(
    test_client: TestClient,
    auth_headers: dict[str, str],
    business_data: dict[str, int],
) -> None:
    """越权列 403、重复 target_id 400、超长意见 422，且失败请求不改变状态与数据。"""
    contract_id, target_ids = _create_contract(test_client, auth_headers, business_data)
    first = target_ids[0]
    _submit(test_client, auth_headers, contract_id)

    forbidden = _approve(test_client, auth_headers, contract_id, opinions=[{"target_id": first, "emt_opinion": "初审节点写EMT列"}])
    assert forbidden.status_code == 403, forbidden.text
    assert "仅可填写" in forbidden.json()["msg"]

    duplicated = _approve(
        test_client,
        auth_headers,
        contract_id,
        opinions=[{"target_id": first, "review_opinion": "第一次"}, {"target_id": first, "review_opinion": "第二次"}],
    )
    assert duplicated.status_code == 400, duplicated.text

    too_long = _approve(test_client, auth_headers, contract_id, opinions=[{"target_id": first, "review_opinion": "x" * 1001}])
    assert too_long.status_code == 422, too_long.text

    detail = _detail(test_client, auth_headers, contract_id)
    assert detail["approval_status"] == "pending_review"
    assert _opinions(detail, first) == {"review_opinion": None, "emt_opinion": None, "coo_opinion": None, "ceo_opinion": None}

    # 同一节点只写自己的列仍然可用
    detail = _data(_approve(test_client, auth_headers, contract_id, opinions=[{"target_id": first, "review_opinion": "初审：正常写入"}]))
    assert detail["approval_status"] == "pending_emt"
    assert _target(detail, first)["review_opinion"] == "初审：正常写入"


def test_opinions_survive_reject_and_resubmit(
    test_client: TestClient,
    auth_headers: dict[str, str],
    business_data: dict[str, int],
) -> None:
    """驳回 → 重提后历史意见仍保留可查（需求「三次修改 2」），下一轮只覆盖本节点列。"""
    contract_id, target_ids = _create_contract(test_client, auth_headers, business_data)
    first = target_ids[0]
    _submit(test_client, auth_headers, contract_id)
    _data(_approve(test_client, auth_headers, contract_id, opinions=[{"target_id": first, "review_opinion": "初审第一轮：口径不清"}]))

    rejected = _reject(test_client, auth_headers, contract_id, "目标值不合理")
    assert rejected["approval_status"] == "rejected"
    assert rejected["reject_reason"] == "目标值不合理"
    # 驳回不清空已填意见：被考核人在目标制定页能看到
    assert _target(rejected, first)["review_opinion"] == "初审第一轮：口径不清"

    resubmitted = _submit(test_client, auth_headers, contract_id)
    assert resubmitted["approval_status"] == "pending_review"
    assert resubmitted["submit_count"] == 1
    assert _target(resubmitted, first)["review_opinion"] == "初审第一轮：口径不清"
    sheet = _data(test_client.get(f"{CONTRACT_API}/target/sheet", params={"contract_id": contract_id}, headers=auth_headers))
    assert _target(sheet, first)["review_opinion"] == "初审第一轮：口径不清"

    # 第二轮初审只覆盖自己的列，其他节点列不受影响
    second_round = _data(
        _approve(
            test_client,
            auth_headers,
            contract_id,
            opinions=[{"target_id": first, "review_opinion": "初审第二轮：口径已按EMT意见修正"}],
        )
    )
    assert second_round["approval_status"] == "pending_emt"
    assert _opinions(second_round, first) == {
        "review_opinion": "初审第二轮：口径已按EMT意见修正",
        "emt_opinion": None,
        "coo_opinion": None,
        "ceo_opinion": None,
    }
