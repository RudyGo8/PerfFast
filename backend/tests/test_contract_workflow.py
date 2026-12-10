"""经营合约 · 目标制定 HTTP 回归（真实身份的审批/签约见 test_contract_lifecycle_real_pg.py）。

覆盖：
1. 战略指标按部门承接自动带入，按二级策略 ID 去重，权重参与合计；
2. 稳定明细 UUID：再次保存（含只带 uuid）不删旧建新；
3. 权重合计 = 100、团队管理指标 ≤10%、手工不得录入战略指标；
4. 指标库选项带稳定 UUID 与版本快照；
5. 提交前的业务校验（权重/团队占比）仍返回 400；管理员身份不得代行提交（P2 拒绝）；
6. 真实身份的提交/审批/驳回/重提/签约由 test_contract_lifecycle_real_pg.py 验收。

隔离：默认 conftest 的临时 SQLite + mock Redis；真实身份链路在 AI_INTEGRATION_PG=1 下执行。
"""

from __future__ import annotations

import asyncio
import os
import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.config.setting import settings
from app.modules.perf.approval.model import (
    ApprovalInstanceModel,
    ApprovalLogModel,
    ApprovalNodeModel,
    WorkflowNotificationModel,
    WorkflowOutboxModel,
    WorkflowTaskModel,
)
from app.modules.perf.contract.model import ContractModel
from app.modules.perf.index.model import IndexLibraryModel
from app.modules.perf.org.model import DeptProfileModel
from app.modules.perf.period.model import PeriodModel
from app.modules.perf.strategy.model import StrategyL1Model, StrategyL2Model, StrategyModel
from app.modules.system.dept.model import DeptModel
from app.modules.system.user.model import UserModel

CONTRACT_API = "/perf/contract"


async def _seed_business_data(
    *,
    period_code: str,
    dept_code: str,
    strategy_targets: list[str] | None = None,
    with_library: bool = False,
) -> dict[str, Any]:
    engine = create_async_engine(settings.ASYNC_DB_URI)
    try:
        async with AsyncSession(engine) as db, db.begin():
            admin = (await db.execute(select(UserModel).where(UserModel.username == "admin"))).scalars().first()
            assert admin is not None, "conftest 应已导入种子用户"
            dept = DeptModel(name=f"合约测试部门-{dept_code}", code=dept_code, status=0, order=1, created_id=admin.id, updated_id=admin.id)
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
            period = PeriodModel(period_code=period_code, name=f"合约测试周期-{period_code}", is_current=True, created_id=admin.id, updated_id=admin.id)
            db.add(period)
            await db.flush()

            strategy_ids: list[int] = []
            if strategy_targets:
                theme = StrategyModel(name=f"战略-{dept_code}", created_id=admin.id, updated_id=admin.id)
                db.add(theme)
                await db.flush()
                level1 = StrategyL1Model(strategy_id=theme.id, name=f"一级策略-{dept_code}", created_id=admin.id, updated_id=admin.id)
                db.add(level1)
                await db.flush()
                for index, target in enumerate(strategy_targets, start=1):
                    row = StrategyL2Model(
                        level1_id=level1.id,
                        name=f"{target}-{dept_code}",
                        annual_target=f"年度目标 {index}",
                        measurement_dimension=f"衡量维度 {index}",
                        dept_id=dept.id,
                        dept_name=dept.name,
                        sort_order=index,
                        status="active",
                        created_id=admin.id,
                        updated_id=admin.id,
                    )
                    db.add(row)
                    await db.flush()
                    strategy_ids.append(row.id)

            library_id = None
            limited_library_id = None
            if with_library:
                library = IndexLibraryModel(
                    name=f"库指标-{dept_code}",
                    index_type="业务指标",
                    category="测试分类",
                    definition="库定义",
                    target_ref="库取数说明",
                    status=0,
                    created_id=admin.id,
                    updated_id=admin.id,
                )
                db.add(library)
                # 限定推荐应用组织的指标：按部门选择时不应出现在该部门的候选集
                limited = IndexLibraryModel(
                    name=f"限定库指标-{dept_code}",
                    index_type="业务指标",
                    category="测试分类",
                    depts="其他部门",
                    status=0,
                    created_id=admin.id,
                    updated_id=admin.id,
                )
                db.add(limited)
                await db.flush()
                library_id = library.id
                limited_library_id = limited.id

            return {
                "dept_id": dept.id,
                "period_id": period.id,
                "strategy_root_id": theme.id if strategy_targets else None,
                "strategy_ids": strategy_ids,
                "library_id": library_id,
                "limited_library_id": limited_library_id,
            }
    finally:
        await engine.dispose()


async def _cleanup_business_data(business: dict[str, Any]) -> None:
    """删除本次 seed 产生的部门/周期/战略/指标与合约审批链，避免污染真实库。"""
    engine = create_async_engine(settings.ASYNC_DB_URI)
    try:
        async with AsyncSession(engine) as db, db.begin():
            contract_ids = (await db.execute(select(ContractModel.id).where(ContractModel.dept_id == business["dept_id"]))).scalars().all()
            instance_ids = []
            if contract_ids:
                instance_ids = (
                    (
                        await db.execute(
                            select(ApprovalInstanceModel.id).where(
                                ApprovalInstanceModel.biz_type == "contract",
                                ApprovalInstanceModel.biz_id.in_(contract_ids),
                            )
                        )
                    )
                    .scalars()
                    .all()
                )
            if instance_ids:
                outbox_ids = (
                    (
                        await db.execute(
                            select(WorkflowOutboxModel.id).where(
                                WorkflowOutboxModel.aggregate_type == "instance",
                                WorkflowOutboxModel.aggregate_id.in_([str(instance_id) for instance_id in instance_ids]),
                            )
                        )
                    )
                    .scalars()
                    .all()
                )
                if outbox_ids:
                    await db.execute(delete(WorkflowNotificationModel).where(WorkflowNotificationModel.outbox_id.in_(outbox_ids)))
                    await db.execute(delete(WorkflowOutboxModel).where(WorkflowOutboxModel.id.in_(outbox_ids)))
                await db.execute(delete(ApprovalLogModel).where(ApprovalLogModel.instance_id.in_(instance_ids)))
                await db.execute(delete(WorkflowTaskModel).where(WorkflowTaskModel.instance_id.in_(instance_ids)))
                await db.execute(delete(ApprovalNodeModel).where(ApprovalNodeModel.instance_id.in_(instance_ids)))
                await db.execute(delete(ApprovalInstanceModel).where(ApprovalInstanceModel.id.in_(instance_ids)))
            if contract_ids:
                await db.execute(delete(ContractModel).where(ContractModel.id.in_(contract_ids)))
            if business.get("strategy_root_id"):
                await db.execute(delete(StrategyModel).where(StrategyModel.id == business["strategy_root_id"]))
            library_ids = [value for value in (business.get("library_id"), business.get("limited_library_id")) if value]
            if library_ids:
                await db.execute(delete(IndexLibraryModel).where(IndexLibraryModel.id.in_(library_ids)))
            await db.execute(delete(DeptModel).where(DeptModel.id == business["dept_id"]))
            await db.execute(delete(PeriodModel).where(PeriodModel.id == business["period_id"]))
    finally:
        await engine.dispose()


@pytest.fixture
def seed() -> Any:
    created: list[dict[str, Any]] = []

    def _factory(*, strategy_targets: list[str] | None = None, with_library: bool = False) -> dict[str, Any]:
        suffix = uuid.uuid4().hex[:10]
        business = asyncio.run(
            _seed_business_data(
                period_code=f"T{suffix[:8]}",
                dept_code=f"T{suffix}",
                strategy_targets=strategy_targets,
                with_library=with_library,
            )
        )
        created.append(business)
        return business

    yield _factory
    if os.getenv("AI_INTEGRATION_PG") == "1":
        for business in created:
            asyncio.run(_cleanup_business_data(business))


def _data(response: Any) -> Any:
    assert response.status_code == 200, response.text
    body = response.json()
    assert body.get("code") == 0, body
    return body["data"]


def _save(client: TestClient, headers: dict[str, str], seed: dict[str, Any], targets: list[dict[str, Any]], contract_id: int | None = None) -> dict[str, Any]:
    payload: dict[str, Any] = {"dept_id": seed["dept_id"], "period_id": seed["period_id"], "targets": targets}
    if contract_id is not None:
        payload["contract_id"] = contract_id
    return _data(client.post(f"{CONTRACT_API}/target/save", json=payload, headers=headers))


def _target_by_source(detail: dict[str, Any], source: str) -> list[dict[str, Any]]:
    return [target for target in detail["targets"] if target["source"] == source]


def _strategy_payload(target: dict[str, Any], weight: str) -> dict[str, Any]:
    return {
        "uuid": target["uuid"],
        "source": "strategy",
        "strategy_name": target["strategy_name"],
        "index_name": target["index_name"],
        "index_type": target["index_type"],
        "measure_dimension": target["measure_dimension"],
        "annual_target": target["annual_target"],
        "weight": weight,
        "strategy_level2_id": target["strategy_level2_id"],
    }


def _manual_payload(target: dict[str, Any], weight: str, index_type: str | None = None) -> dict[str, Any]:
    return {
        "id": target["id"],
        "uuid": target["uuid"],
        "source": "manual",
        "strategy_name": target["strategy_name"],
        "index_name": target["index_name"],
        "index_type": index_type if index_type is not None else target["index_type"],
        "measure_dimension": target["measure_dimension"],
        "annual_target": target["annual_target"],
        "weight": weight,
    }


def test_strategy_import_dedupes_and_weight_participates(test_client: TestClient, auth_headers: dict[str, str], seed: Any) -> None:
    """战略自动带入 + 去重 + 稳定 UUID + 权重参与合计。"""
    business = seed(strategy_targets=["战略A", "战略B"])
    detail = _save(
        test_client,
        auth_headers,
        business,
        [{"source": "manual", "index_name": "手工指标", "index_type": "业务指标", "measure_dimension": "维度", "annual_target": "100%", "weight": ""}],
    )
    strategies = _target_by_source(detail, "strategy")
    manual = _target_by_source(detail, "manual")[0]
    assert len(strategies) == 2
    assert {row["strategy_level2_id"] for row in strategies} == {str(value) for value in business["strategy_ids"]}
    assert all(row["uuid"] and row["annual_target"] for row in strategies)
    assert all(row["weight"] is None for row in strategies)

    # 未填战略权重时不可提交（权重必须齐备）
    failed = test_client.post(f"{CONTRACT_API}/target/submit", json={"contract_id": detail["id"]}, headers=auth_headers)
    assert failed.status_code == 400, failed.text

    # 只带 uuid 更新战略行权重；合计 = 10 + 10 + 80 = 100
    payload = [_strategy_payload(row, "10") for row in strategies]
    payload.append(_manual_payload(manual, "80"))
    detail = _save(test_client, auth_headers, business, payload, contract_id=detail["id"])
    assert len(_target_by_source(detail, "strategy")) == 2
    assert detail["weight_total"] == "100"
    assert {row["weight"] for row in _target_by_source(detail, "strategy")} == {"10"}

    # 再次以「只带战略ID的新行」保存同一批战略指标：按业务键去重，UUID 不变
    original_uuids = {row["strategy_level2_id"]: row["uuid"] for row in _target_by_source(detail, "strategy")}
    payload = [
        {
            "source": "strategy",
            "strategy_level2_id": row["strategy_level2_id"],
            "index_name": row["index_name"],
            "index_type": row["index_type"],
            "measure_dimension": row["measure_dimension"],
            "annual_target": row["annual_target"],
            "weight": "10",
        }
        for row in _target_by_source(detail, "strategy")
    ]
    payload.append(_manual_payload(manual, "80"))
    detail = _save(test_client, auth_headers, business, payload, contract_id=detail["id"])
    assert len(_target_by_source(detail, "strategy")) == 2
    assert {row["strategy_level2_id"]: row["uuid"] for row in _target_by_source(detail, "strategy")} == original_uuids

    # 管理员身份（admin）不能代行提交：P2 要求生效身份为业务身份
    forbidden = test_client.post(f"{CONTRACT_API}/target/submit", json={"contract_id": detail["id"]}, headers=auth_headers)
    assert forbidden.status_code == 403, forbidden.text
    assert "切换到被考核人身份" in forbidden.json()["msg"]
    # 真实被考核人的提交/驳回/重提见 test_contract_lifecycle_real_pg.py


def test_team_weight_limit_and_manual_strategy_rejected(test_client: TestClient, auth_headers: dict[str, str], seed: Any) -> None:
    """团队管理指标合计 >10% 不可提交；手工不得录入战略指标。"""
    business = seed()

    invalid = test_client.post(
        f"{CONTRACT_API}/target/save",
        json={
            "dept_id": business["dept_id"],
            "period_id": business["period_id"],
            "targets": [{"source": "manual", "index_name": "战略指标X", "index_type": "战略指标", "weight": "100"}],
        },
        headers=auth_headers,
    )
    assert invalid.status_code == 400, invalid.text
    assert "战略指标" in invalid.json()["msg"]

    detail = _save(
        test_client,
        auth_headers,
        business,
        [
            {"source": "manual", "index_name": "团队指标", "index_type": "团队管理指标", "measure_dimension": "维度", "annual_target": "100%", "weight": "15"},
            {"source": "manual", "index_name": "业务指标", "index_type": "业务指标", "measure_dimension": "维度", "annual_target": "100%", "weight": "85"},
        ],
    )
    assert detail["team_weight_total"] == "15"
    blocked = test_client.post(f"{CONTRACT_API}/target/submit", json={"contract_id": detail["id"]}, headers=auth_headers)
    assert blocked.status_code == 400, blocked.text
    assert "10%" in blocked.json()["msg"]

    team, business_target = detail["targets"]
    detail = _save(
        test_client,
        auth_headers,
        business,
        [
            _manual_payload(team, "10", index_type="团队管理指标"),
            _manual_payload(business_target, "90"),
        ],
        contract_id=detail["id"],
    )
    # 权重与团队占比校验在启动流程前完成；通过后管理员身份仍不能代行提交
    forbidden = test_client.post(f"{CONTRACT_API}/target/submit", json={"contract_id": detail["id"]}, headers=auth_headers)
    assert forbidden.status_code == 403, forbidden.text


def test_non_weight_attributes_excluded_from_weight_total(test_client: TestClient, auth_headers: dict[str, str], seed: Any) -> None:
    """底限型/红黑榜不占权重：合计只算权重指标，非权重行落库为 0。"""
    business = seed()
    detail = _save(
        test_client,
        auth_headers,
        business,
        [
            {
                "source": "manual",
                "index_name": "权重指标A",
                "index_type": "业务指标",
                "attribute": "权重指标",
                "measure_dimension": "维度",
                "annual_target": "100%",
                "weight": "60",
            },
            {
                "source": "manual",
                "index_name": "底限指标B",
                "index_type": "业务指标",
                "attribute": "底限型指标",
                "measure_dimension": "维度",
                "annual_target": "100%",
                "weight": "40",
                "data_source_dept": "运营数据部",
            },
            {
                "source": "manual",
                "index_name": "权重指标C",
                "index_type": "业务指标",
                "attribute": "权重指标",
                "measure_dimension": "维度",
                "annual_target": "100%",
                "weight": "",
            },
        ],
    )
    by_name = {target["index_name"]: target for target in detail["targets"]}
    # 非权重属性即使传了 40，也按不占权重落库为 0
    assert by_name["底限指标B"]["attribute"] == "底限型指标"
    assert by_name["底限指标B"]["weight"] == "0"
    assert by_name["底限指标B"]["data_source_dept"] == "运营数据部"
    assert detail["weight_total"] == "60"

    # 补足权重指标到 100 后口径仍只统计权重指标
    detail = _save(
        test_client,
        auth_headers,
        business,
        [
            {
                "id": by_name["权重指标A"]["id"],
                "uuid": by_name["权重指标A"]["uuid"],
                "source": "manual",
                "index_name": "权重指标A",
                "index_type": "业务指标",
                "attribute": "权重指标",
                "measure_dimension": "维度",
                "annual_target": "100%",
                "weight": "60",
            },
            {
                "id": by_name["底限指标B"]["id"],
                "uuid": by_name["底限指标B"]["uuid"],
                "source": "manual",
                "index_name": "底限指标B",
                "index_type": "业务指标",
                "attribute": "底限型指标",
                "measure_dimension": "维度",
                "annual_target": "100%",
                "weight": "0",
            },
            {
                "id": by_name["权重指标C"]["id"],
                "uuid": by_name["权重指标C"]["uuid"],
                "source": "manual",
                "index_name": "权重指标C",
                "index_type": "业务指标",
                "attribute": "权重指标",
                "measure_dimension": "维度",
                "annual_target": "100%",
                "weight": "40",
            },
        ],
        contract_id=detail["id"],
    )
    assert detail["weight_total"] == "100"


def test_list_and_option_endpoints_accept_period_scope(test_client: TestClient, auth_headers: dict[str, str], seed: Any) -> None:
    """列表与选项接口按考核周期解析数据范围（不因周期参数报错）。"""
    business = seed(strategy_targets=["战略A"], with_library=True)
    _save(
        test_client,
        auth_headers,
        business,
        [{"source": "manual", "index_name": "列表指标", "index_type": "业务指标", "measure_dimension": "维度", "annual_target": "100%", "weight": "100"}],
    )
    period = {"period_id": business["period_id"]}
    for path, params in (
        ("/list", period),
        ("/my", period),
        ("/pending-approval", period),
        ("/pending-sign", period),
        ("/stats", period),
    ):
        response = test_client.get(f"{CONTRACT_API}{path}", params=params, headers=auth_headers)
        assert response.status_code == 200, f"{path}: {response.text}"

    strategies = _data(
        test_client.get(
            f"{CONTRACT_API}/target/strategy-options",
            params={"dept_id": business["dept_id"], **period},
            headers=auth_headers,
        )
    )
    assert [row["annual_target"] for row in strategies] == ["年度目标 1"]

    libraries = _data(
        test_client.get(
            f"{CONTRACT_API}/target/library-options",
            params={"dept_id": business["dept_id"], **period},
            headers=auth_headers,
        )
    )
    assert libraries[0]["uuid"] and libraries[0]["version"]
    # 推荐应用组织限定到其他部门的指标不进入当前部门候选集
    assert business["limited_library_id"] not in {row["id"] for row in libraries}
