"""经营合约 · M05 端到端测试（目标制定 / 审批 / 签约 / 评价取数契约）。

覆盖：
1. 战略指标按部门承接自动带入，按二级策略 ID 去重，权重参与合计；
2. 稳定明细 UUID：再次保存（含只带 uuid）不删旧建新；
3. 权重合计 = 100、团队管理指标 ≤10%、手工不得录入战略指标；
4. 指标库引用落稳定 UUID + 版本快照，初审调整赋分上限后超额赋分值可算；
5. 驳回必填原因、重提轮次 +1，全流程（保存/提交/审批/驳回/签约）写业务审计；
6. 双方独立签署、重复签署 409、已签约快照只返回 both_signed 且以 uuid 为键。

隔离：沿用 conftest 的临时 SQLite + mock Redis，不触碰开发库/生产库。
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
from app.modules.perf.audit.model import AuditLogModel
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
                await db.flush()
                library_id = library.id

            return {"dept_id": dept.id, "period_id": period.id, "strategy_ids": strategy_ids, "library_id": library_id}
    finally:
        await engine.dispose()


@pytest.fixture
def seed() -> Any:
    def _factory(*, strategy_targets: list[str] | None = None, with_library: bool = False) -> dict[str, Any]:
        suffix = uuid.uuid4().hex[:10]
        return asyncio.run(
            _seed_business_data(
                period_code=f"T{suffix[:8]}",
                dept_code=f"T{suffix}",
                strategy_targets=strategy_targets,
                with_library=with_library,
            )
        )

    return _factory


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


def _audit_types(contract_id: int) -> list[str]:
    async def _load() -> list[str]:
        engine = create_async_engine(settings.ASYNC_DB_URI)
        try:
            async with AsyncSession(engine) as db:
                rows = (
                    (
                        await db.execute(
                            select(AuditLogModel.operation_type).where(AuditLogModel.operation_module == "contract", AuditLogModel.target_id == str(contract_id)).order_by(AuditLogModel.id.asc())
                        )
                    )
                    .scalars()
                    .all()
                )
                return list(rows)
        finally:
            await engine.dispose()

    return asyncio.run(_load())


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

    submitted = _data(test_client.post(f"{CONTRACT_API}/target/submit", json={"contract_id": detail["id"]}, headers=auth_headers))
    assert submitted["approval_status"] == "pending_review"

    # 并发/重复提交只生效一次
    duplicated = test_client.post(f"{CONTRACT_API}/target/submit", json={"contract_id": detail["id"]}, headers=auth_headers)
    assert duplicated.status_code == 409, duplicated.text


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
    assert _data(test_client.post(f"{CONTRACT_API}/target/submit", json={"contract_id": detail["id"]}, headers=auth_headers))["approval_status"] == "pending_review"


def test_library_snapshot_reject_resubmit_and_audit(test_client: TestClient, auth_headers: dict[str, str], seed: Any) -> None:
    """指标库版本快照 + 赋分上限调整 + 驳回重提 + 全流程审计。"""
    business = seed(with_library=True)
    detail = _save(
        test_client,
        auth_headers,
        business,
        [{"source": "library", "index_library_id": str(business["library_id"]), "annual_target": "≥90分", "weight": "100"}],
    )
    library_target = detail["targets"][0]
    assert library_target["index_library_uuid"]
    assert library_target["index_snapshot"]["name"].startswith("库指标-")
    assert library_target["index_snapshot"]["version"]
    assert library_target["excess_score"] == "0"

    # 再次保存（按已有行 id/uuid 更新）不改写版本快照，并产生 update 审计
    updated = _save(
        test_client,
        auth_headers,
        business,
        [
            {
                "id": library_target["id"],
                "uuid": library_target["uuid"],
                "source": "library",
                "strategy_name": library_target["strategy_name"],
                "index_name": library_target["index_name"],
                "index_type": library_target["index_type"],
                "measure_dimension": library_target["measure_dimension"],
                "annual_target": "≥95分",
                "weight": "100",
                "index_library_id": str(business["library_id"]),
            }
        ],
        contract_id=detail["id"],
    )
    assert updated["targets"][0]["uuid"] == library_target["uuid"]
    assert updated["targets"][0]["index_snapshot"] == library_target["index_snapshot"]
    assert updated["targets"][0]["annual_target"] == "≥95分"

    _data(test_client.post(f"{CONTRACT_API}/target/submit", json={"contract_id": detail["id"]}, headers=auth_headers))

    # 初审：赋分上限 +20 → 超额赋分值 = 100 × (120 − 100) / 100 = 20
    approved = _data(
        test_client.post(
            f"{CONTRACT_API}/approve",
            json={"contract_id": detail["id"], "adjustments": [{"target_id": library_target["id"], "cap_score_delta": "20"}]},
            headers=auth_headers,
        )
    )
    assert approved["approval_status"] == "pending_emt"
    assert approved["targets"][0]["cap_score"] == "120"
    assert approved["targets"][0]["excess_score"] == "20"

    # 驳回原因去空白后必填
    blank = test_client.post(f"{CONTRACT_API}/reject", json={"contract_id": detail["id"], "comment": "   "}, headers=auth_headers)
    assert blank.status_code == 422, blank.text

    rejected = _data(test_client.post(f"{CONTRACT_API}/reject", json={"contract_id": detail["id"], "comment": "口径不清"}, headers=auth_headers))
    assert rejected["approval_status"] == "rejected"
    assert rejected["reject_reason"] == "口径不清"

    resubmitted = _data(test_client.post(f"{CONTRACT_API}/target/submit", json={"contract_id": detail["id"]}, headers=auth_headers))
    assert resubmitted["approval_status"] == "pending_review"
    assert resubmitted["submit_count"] == 1

    audit_types = _audit_types(detail["id"])
    assert {"create", "update", "submit", "approve", "reject"} <= set(audit_types)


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


def test_signature_flow_and_signed_snapshot_contract(test_client: TestClient, auth_headers: dict[str, str], seed: Any) -> None:
    """四级审批 → 乙方签署 → 甲方签署 → 已签约快照（稳定 UUID 数据契约）。"""
    business = seed()
    detail = _save(
        test_client,
        auth_headers,
        business,
        [{"source": "manual", "index_name": "签约指标", "index_type": "业务指标", "measure_dimension": "维度", "annual_target": "100%", "weight": "100"}],
    )
    _data(test_client.post(f"{CONTRACT_API}/target/submit", json={"contract_id": detail["id"]}, headers=auth_headers))
    for _ in range(4):
        detail = _data(test_client.post(f"{CONTRACT_API}/approve", json={"contract_id": detail["id"]}, headers=auth_headers))
    assert detail["approval_status"] == "ceo_approved"
    assert detail["sign_status"] == "sign_initiated"

    snapshot_query = {"dept_id": business["dept_id"], "period_id": business["period_id"]}
    not_signed = test_client.get(f"{CONTRACT_API}/signed-snapshot", params=snapshot_query, headers=auth_headers)
    assert not_signed.status_code == 404, not_signed.text

    signed_b = _data(test_client.post(f"{CONTRACT_API}/sign", json={"contract_id": detail["id"], "party": "b"}, headers=auth_headers))
    assert signed_b["sign_status"] == "party_b_signed"
    assert signed_b["party_b_signed_time"]
    still_pending = test_client.get(f"{CONTRACT_API}/signed-snapshot", params=snapshot_query, headers=auth_headers)
    assert still_pending.status_code == 404, still_pending.text

    signed = _data(test_client.post(f"{CONTRACT_API}/sign", json={"contract_id": detail["id"], "party": "a"}, headers=auth_headers))
    assert signed["sign_status"] == "both_signed"
    assert signed["signed_time"]

    snapshot = _data(test_client.get(f"{CONTRACT_API}/signed-snapshot", params=snapshot_query, headers=auth_headers))
    assert snapshot["contract_id"] == detail["id"]
    assert snapshot["frozen_time"]
    assert snapshot["targets"][0]["uuid"] == detail["targets"][0]["uuid"]
    assert snapshot["targets"][0]["weight"] == "100"
    assert snapshot["targets"][0]["excess_score"] == "0"

    again = test_client.post(f"{CONTRACT_API}/sign", json={"contract_id": detail["id"], "party": "a"}, headers=auth_headers)
    assert again.status_code == 409, again.text
