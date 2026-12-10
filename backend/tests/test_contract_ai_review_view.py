"""P11.3 差异化合约审核：视角选择、同类组织对标、历史意见归纳与缓存失效。

纯函数部分不碰数据库；对标与意见归纳用内存 SQLite 事务夹具，不触碰开发库。
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.base_model import MappedBase
from app.modules.perf.constants import ATTRIBUTE_BASELINE, ATTRIBUTE_WEIGHT
from app.modules.perf.contract.model import ContractApprovalModel, ContractModel, ContractTargetModel
from app.modules.perf.contract_ai.peer import compare_peers, peer_benchmark
from app.modules.perf.contract_ai.review import (
    MODE_EMT,
    MODE_GENERAL,
    MODE_OPS,
    emt_opinion_summary,
    resolve_review_mode,
)
from app.modules.perf.contract_ai.rules import RULE_VERSION, ReviewContext, RuleTarget, evaluate
from app.modules.perf.contract_ai.schema import ContractAiBriefOut, ContractAiTargetIn
from app.modules.perf.contract_ai.service import ContractAiService
from app.modules.perf.period.model import PeriodModel
from app.modules.system.dept.model import DeptModel


def _mode(role: str, *, status: str = "pending_emt"):
    return resolve_review_mode(
        identity={"kind": "role", "role_code": role},
        is_admin=False,
        approval_status=status,
    )


# ==================== 审核视角 ====================


def test_emt_and_ops_modes_differ_and_ops_covers_emt():
    emt = _mode("emt")
    ops = _mode("president_office_ops", status="pending_review")
    assert emt.role == MODE_EMT and emt.at_node is True
    assert ops.role == MODE_OPS and ops.at_node is True
    assert set(emt.capabilities) < set(ops.capabilities)
    assert "历史 EMT 意见归纳" in ops.capabilities and "历史 EMT 意见归纳" not in emt.capabilities
    assert "同类组织合约对标" in ops.capabilities
    # 节点与身份不匹配时明确说明，不改变视角本身
    mismatched = _mode("emt", status="pending_coo")
    assert mismatched.role == MODE_EMT and mismatched.at_node is False
    assert mismatched.node_label == "COO审批"


def test_admin_and_other_roles_use_general_mode():
    admin = resolve_review_mode(identity={"kind": "admin", "role_code": "SUPER_ADMIN"}, is_admin=True, approval_status="pending_review")
    dept_head = _mode("dept_head")
    assert admin.role == MODE_GENERAL and "系统管理员" in admin.reason
    assert dept_head.role == MODE_GENERAL and dept_head.capabilities


def test_resolver_ignores_untrusted_identity_shape():
    # 身份字典缺失或为 None 时退回通用视角，不抛异常、不默认成高权限视角
    for identity in (None, {}, {"kind": "role"}, {"role_code": "unknown"}):
        mode = resolve_review_mode(identity=identity, is_admin=False, approval_status="pending_review")
        assert mode.role == MODE_GENERAL


# ==================== 同类组织对标（纯函数） ====================


def _targets(*rows: tuple[str, str, str]) -> list[dict]:
    return [
        {
            "index_name": name,
            "index_type": "业务指标",
            "attribute": ATTRIBUTE_WEIGHT,
            "measure_dimension": "口径",
            "annual_target": target,
            "weight": Decimal(weight),
        }
        for name, target, weight in rows
    ]


def _peer(dept_id: int, name: str, targets: list[dict], status: str = "pending_review") -> dict:
    return {"dept_id": dept_id, "dept_name": name, "approval_status": status, "targets": targets}


def test_compare_peers_reports_distribution_and_target_differences():
    current = _targets(("营收", "1000 万", "60"), ("交付", "95%", "40"))
    peers = [
        _peer(2, "品牌中心", _targets(("营收", "800 万", "70"), ("交付", "95%", "30"))),
        _peer(3, "供应链", _targets(("营收", "800 万", "50"), ("交付", "95%", "30"), ("库存", "90%", "20"))),
    ]
    out = compare_peers(period_code="26H1", dept_type="经营体", current_targets=current, peers=peers)
    assert out["available"] is True
    assert [org["dept_name"] for org in out["orgs"]] == ["品牌中心", "供应链"]
    assert out["counts"]["current"] == 2 and out["counts"]["median"] == 2.5
    revenue = next(row for row in out["targets"] if row["index_name"] == "营收")
    assert revenue["differs"] is True and revenue["distinct"] == 1
    delivery = next(row for row in out["targets"] if row["index_name"] == "交付")
    assert delivery["differs"] is False
    assert "库存" in out["peers_only"]
    assert any("营收" in flag for flag in out["flags"])
    types = {row["key"]: row for row in out["types"]}
    assert types["业务指标"]["current"] == 100.0


def test_compare_peers_without_peers_explains_scope_instead_of_guessing():
    out = compare_peers(
        period_code="26H1",
        dept_type="经营体",
        current_targets=_targets(("营收", "1000 万", "100")),
        peers=[],
        scope_note="当前身份的数据范围只覆盖本部门，未做跨部门对标",
    )
    assert out["available"] is False
    assert "只覆盖本部门" in out["reason"]
    assert out["orgs"] == [] and out["targets"] == []


def test_compare_peers_flags_duplicates_and_non_weight_conflicts_only_as_flags():
    current = [
        {"index_name": "营收", "index_type": "业务指标", "attribute": ATTRIBUTE_WEIGHT,
         "measure_dimension": "口径", "annual_target": "1000 万", "weight": Decimal("50")},
        {"index_name": "营收", "index_type": "业务指标", "attribute": ATTRIBUTE_WEIGHT,
         "measure_dimension": "口径", "annual_target": "1000 万", "weight": Decimal("30")},
        {"index_name": "安全", "index_type": "业务指标", "attribute": ATTRIBUTE_BASELINE,
         "measure_dimension": "口径", "annual_target": "0 事故", "weight": Decimal("20")},
    ]
    peers = [_peer(2, "品牌中心", _targets(("营收", "800 万", "100"))),
             _peer(3, "供应链", _targets(("营收", "900 万", "100")))]
    out = compare_peers(period_code="26H1", dept_type="经营体", current_targets=current, peers=peers)
    assert out["duplicates"]["current"] == 1 and out["duplicates"]["median"] == 0
    assert out["abnormal"]["current_non_weight_weighted"] == 1
    assert any("重复指标" in flag for flag in out["flags"])
    assert any("非权重指标" in flag for flag in out["flags"])


def test_peer_history_compares_previous_period_names():
    current = _targets(("营收", "1000 万", "100"))
    previous = {"period_code": "25H2", "peers": [_peer(2, "品牌中心", _targets(("交付", "95%", "100")))]}
    out = compare_peers(
        period_code="26H1", dept_type="经营体", current_targets=current,
        peers=[_peer(2, "品牌中心", _targets(("营收", "800 万", "100")))], previous=previous,
    )
    assert out["history"]["available"] is True
    assert out["history"]["period_code"] == "25H2"
    assert out["history"]["added"] == 1 and out["history"]["removed"] == 1


# ==================== 数据库：对标范围与历史意见 ====================


@pytest.fixture
async def db():
    engine = create_async_engine("sqlite+aiosqlite://")
    try:
        async with engine.begin() as conn:
            await conn.run_sync(MappedBase.metadata.create_all)
        async with async_sessionmaker(engine, expire_on_commit=False)() as session, session.begin():
            yield session
    finally:
        await engine.dispose()


async def _seed(db) -> None:
    db.add_all(
        [
            PeriodModel(id=1, period_code="25H2", name="2025下半年", start_date=date(2025, 7, 1), end_date=date(2025, 12, 31)),
            PeriodModel(id=2, period_code="26H1", name="2026上半年", start_date=date(2026, 1, 1), end_date=date(2026, 6, 30)),
        ]
    )
    db.add_all(
        [
            DeptModel(id=11, name="室内BU", code="D011", status=0),
            DeptModel(id=12, name="品牌中心", code="D012", status=0),
            DeptModel(id=13, name="供应链", code="D013", status=0),
            DeptModel(id=14, name="财务部", code="D014", status=0),
        ]
    )
    db.add_all(
        [
            ContractModel(id=1, period_id=2, dept_id=11, dept_name="室内BU", dept_type="经营体",
                          approval_status="pending_review", submit_count=1, party_b_id=3),
            ContractModel(id=2, period_id=2, dept_id=12, dept_name="品牌中心", dept_type="经营体",
                          approval_status="pending_emt", submit_count=1),
            ContractModel(id=3, period_id=2, dept_id=13, dept_name="供应链", dept_type="经营体",
                          approval_status="ceo_approved", submit_count=2),
            ContractModel(id=4, period_id=2, dept_id=14, dept_name="财务部", dept_type="职能",
                          approval_status="pending_review", submit_count=1),
            ContractModel(id=5, period_id=1, dept_id=12, dept_name="品牌中心", dept_type="经营体",
                          approval_status="ceo_approved", submit_count=2),
        ]
    )
    db.add_all(
        [
            ContractTargetModel(contract_id=1, seq=1, source="manual", index_name="营收", index_type="业务指标",
                                attribute=ATTRIBUTE_WEIGHT, measure_dimension="口径", annual_target="1000 万",
                                weight=Decimal("100")),
            ContractTargetModel(contract_id=2, seq=1, source="manual", index_name="营收", index_type="业务指标",
                                attribute=ATTRIBUTE_WEIGHT, measure_dimension="口径", annual_target="800 万",
                                weight=Decimal("100")),
            ContractTargetModel(contract_id=3, seq=1, source="manual", index_name="交付", index_type="业务指标",
                                attribute=ATTRIBUTE_WEIGHT, measure_dimension="口径", annual_target="95%",
                                weight=Decimal("100")),
            ContractTargetModel(contract_id=4, seq=1, source="manual", index_name="预算", index_type="财务指标",
                                attribute=ATTRIBUTE_WEIGHT, measure_dimension="口径", annual_target="100%",
                                weight=Decimal("100")),
            ContractTargetModel(contract_id=5, seq=1, source="manual", index_name="交付", index_type="业务指标",
                                attribute=ATTRIBUTE_WEIGHT, measure_dimension="口径", annual_target="90%",
                                weight=Decimal("100")),
        ]
    )
    db.add(
        ContractApprovalModel(
            contract_id=5,
            round=1,
            node="emt",
            action="reject",
            operator_name="分管EMT",
            comment="目标值口径不清，请补充权重说明",
            operated_time=datetime(2025, 12, 1, tzinfo=UTC),
        )
    )
    db.add(
        ContractApprovalModel(
            contract_id=5,
            round=2,
            node="submit",
            action="resubmit",
            operator_name="品牌中心负责人",
            comment="已按意见调整",
            operated_time=datetime(2025, 12, 2, tzinfo=UTC),
        )
    )
    await db.flush()


def _rows() -> list[ContractAiTargetIn]:
    return [
        ContractAiTargetIn(seq=1, source="manual", index_name="营收", index_type="业务指标",
                           measure_dimension="口径", annual_target="1000 万", weight="100"),
    ]


async def test_peer_benchmark_uses_same_type_period_and_scope(db):
    await _seed(db)
    full = await peer_benchmark(
        db, period_id=2, period_code="26H1", dept_id=11, dept_type="经营体", rows=_rows(), scope=None,
    )
    assert full["available"] is True
    assert {org["dept_name"] for org in full["orgs"]} == {"品牌中心", "供应链"}
    # 不同部门类型不参与对标
    assert "财务部" not in {org["dept_name"] for org in full["orgs"]}
    assert full["history"]["available"] is True and full["history"]["period_code"] == "25H2"

    restricted = await peer_benchmark(
        db, period_id=2, period_code="26H1", dept_id=11, dept_type="经营体", rows=_rows(), scope=[11],
    )
    assert restricted["available"] is False
    assert "只覆盖本部门" in restricted["reason"]


async def test_peer_benchmark_without_dept_type_is_not_guessed(db):
    await _seed(db)
    out = await peer_benchmark(
        db, period_id=2, period_code="26H1", dept_id=11, dept_type="", rows=_rows(), scope=None,
    )
    assert out["available"] is False
    assert "缺少部门类型" in out["reason"]


async def test_emt_opinion_summary_reports_handling(db):
    await _seed(db)
    summary = await emt_opinion_summary(db, contract_id=2, dept_id=12)
    assert summary["available"] is True
    assert summary["total"] == 1 and summary["reject"] == 1 and summary["approve"] == 0
    item = summary["items"][0]
    assert item["contract_id"] == 5 and item["period_code"] == "25H2"
    assert item["handling"]["resubmitted"] is True
    assert item["handling"]["final_status"] == "ceo_approved"
    assert {row["key"] for row in summary["categories"]} >= {"目标值", "权重"}
    assert "关键词归类" in summary["warnings"][-1]


async def test_emt_opinion_summary_without_history_is_explicit(db):
    await _seed(db)
    summary = await emt_opinion_summary(db, contract_id=1, dept_id=11)
    assert summary["available"] is False
    assert "没有" in summary["reason"] and summary["items"] == []


async def _attach(db, role: str, monkeypatch):
    from types import SimpleNamespace

    from app.core.base_schema import AuthSchema, CoreUserSchema

    auth = AuthSchema(
        user=CoreUserSchema(id=2, username=role, name="审核人"),
        is_admin=False,
        identity={"kind": "role", "role_code": role, "dept_id": None},
        permissions=["module_perf:contract:query"],
    )
    service = ContractAiService(auth, db)

    async def _scope(period_id=None):
        return None

    monkeypatch.setattr(service.contracts, "readable_dept_ids", _scope)
    detail = SimpleNamespace(
        id=1, dept_id=11, period_id=2, period_code="26H1", dept_type="经营体", approval_status="pending_review",
    )
    out = ContractAiBriefOut(
        contract_id=1,
        rule_version=RULE_VERSION,
        basic_info={"dept_name": "室内BU", "period_code": "26H1"},
        structure={"count": 1},
        weights={"total": "100"},
    )
    await service._attach_review_view(out, detail, _rows())
    return out


async def test_attach_review_view_adds_peer_and_opinions_for_ops(db, monkeypatch):
    await _seed(db)
    out = await _attach(db, "president_office_ops", monkeypatch)
    assert out.mode.role == MODE_OPS
    assert out.peer is not None and out.peer.available is True
    assert {org.dept_name for org in out.peer.orgs} == {"品牌中心", "供应链"}
    assert out.opinions is not None
    assert "总裁办运营审核" in out.opinion_draft and "【对标】" in out.opinion_draft


async def test_attach_review_view_keeps_emt_view_free_of_cross_dept_data(db, monkeypatch):
    await _seed(db)
    out = await _attach(db, "emt", monkeypatch)
    assert out.mode.role == MODE_EMT
    assert out.peer is None and out.opinions is None
    assert "【对标】" not in out.opinion_draft


# ==================== 规则、缓存与意见草稿 ====================


def _rule_target(**overrides) -> RuleTarget:
    values = {
        "seq": 1,
        "source": "manual",
        "index_name": "指标A",
        "index_type": "业务指标",
        "attribute": ATTRIBUTE_WEIGHT,
        "measure_dimension": "口径",
        "annual_target": "100%",
        "weight": Decimal("100"),
        "cap_score": Decimal("100"),
    }
    values.update(overrides)
    return RuleTarget(**values)


def _context(targets: list[RuleTarget], **overrides) -> ReviewContext:
    return ReviewContext(
        contract={"dept_name": "AI创新中心", "period_code": "26H1", "emt_id": 1, "party_b_id": 2, "archived_at": None},
        targets=targets,
        libraries=overrides.pop("libraries", {}),
        strategy_ids=overrides.pop("strategy_ids", set()),
        period_active=True,
    )


def test_attribute_rule_is_warn_only_and_never_blocking():
    results = evaluate(_context([_rule_target(attribute=ATTRIBUTE_BASELINE, weight=Decimal("20"))]))
    issues = [item for item in results if item["code"] == "attribute-weight"]
    assert issues and issues[0]["status"] == "warn" and issues[0]["blocking"] is False
    assert issues[0]["location"] == "第 1 条" and issues[0]["suggestion"]
    passed = [item for item in evaluate(_context([_rule_target()])) if item["code"] == "attribute-structure"]
    assert passed and passed[0]["status"] == "pass"


def test_content_hash_invalidates_on_approval_and_permission_changes():
    from types import SimpleNamespace

    detail = SimpleNamespace(id=1, dept_id=10, period_id=2, version_no=0)
    rows = [ContractAiTargetIn(seq=1, index_name="指标A", weight="100")]
    identity = {"user_id": 1, "kind": "role", "role_code": "president_office_ops",
                "permissions": {"count": 3, "digest": "aaa"}}
    base = ContractAiService._content_hash(detail, rows, {}, set(), identity, {"count": 0, "last_id": 0})
    assert ContractAiService._content_hash(detail, rows, {}, set(), identity, {"count": 1, "last_id": 9}) != base
    changed_permissions = {**identity, "permissions": {"count": 2, "digest": "bbb"}}
    assert ContractAiService._content_hash(detail, rows, {}, set(), changed_permissions) != base


def test_opinion_draft_summarises_mode_and_is_not_an_approval():
    out = ContractAiBriefOut(
        contract_id=1,
        rule_version=RULE_VERSION,
        basic_info={"dept_name": "室内BU", "period_code": "26H1"},
        structure={"count": 2},
        weights={"total": "100"},
        risks=[],
        key_checks=["未发现需要重点核查的事项"],
    )
    draft = ContractAiService._opinion_draft(out)
    assert "通用审核" in draft and "指标 2 条" in draft
    assert "请审批人复核后修改" in draft
    assert "同意" not in draft and "已批准" not in draft
