"""P7 RulePack 单元测试：规则结果、强制阻断边界与版本字段。"""

from decimal import Decimal

from app.modules.perf.contract_ai.rules import RULE_VERSION, ReviewContext, RuleTarget, evaluate, summarize


def _target(
    seq: int = 1,
    *,
    name: str = "指标A",
    weight: str | None = "100",
    target_value: str = "100%",
    index_type: str = "业务指标",
    definition: str = "口径：完成数量/计划数量",
    source: str = "manual",
    uuid: str | None = None,
    snapshot: dict | None = None,
    strategy_id: str | None = None,
    cap: str = "100",
    weight_error: str = "",
) -> RuleTarget:
    return RuleTarget(
        seq=seq,
        source=source,
        index_name=name,
        index_type=index_type,
        measure_dimension=definition,
        annual_target=target_value,
        weight=Decimal(weight) if weight is not None else None,
        weight_error=weight_error,
        cap_score=Decimal(cap),
        strategy_level2_id=strategy_id,
        index_library_uuid=uuid,
        snapshot=snapshot or {},
    )


def _context(targets: list[RuleTarget], **overrides) -> ReviewContext:
    contract = {
        "dept_name": "AI创新中心",
        "period_code": "26H1",
        "emt_id": 1,
        "party_b_id": 2,
        "archived_at": None,
    }
    contract.update(overrides.pop("contract", {}))
    return ReviewContext(
        contract=contract,
        targets=targets,
        libraries=overrides.pop("libraries", {}),
        strategy_ids=overrides.pop("strategy_ids", set()),
        period_active=overrides.pop("period_active", True),
    )


def _find(results: list[dict], code: str) -> list[dict]:
    return [item for item in results if item["code"] == code]


def test_valid_contract_passes_all_rules():
    target = _target(source="strategy", strategy_id="7")
    results = evaluate(_context([target], strategy_ids={"7"}))
    assert summarize(results)["status"] == "pass"
    assert all(item["status"] == "pass" for item in results)
    assert {item["version"] for item in results} == {RULE_VERSION}


def test_missing_name_and_target_are_blocking():
    results = evaluate(_context([_target(name="", target_value="")]))
    missing = _find(results, "target-required")
    assert len(missing) == 1
    assert missing[0]["status"] == "fail" and missing[0]["blocking"] is True
    assert "未填写指标名称" in missing[0]["facts"][0]
    assert summarize(results)["status"] == "fail"


def test_weight_total_and_team_limit_are_blocking():
    targets = [
        _target(1, name="团队指标", weight="60", index_type="团队管理指标"),
        _target(2, name="业务指标", weight="30"),
    ]
    results = evaluate(_context(targets))
    total = _find(results, "weight-total")
    team = _find(results, "team-weight")
    assert total and total[0]["status"] == "fail" and total[0]["blocking"] is True
    assert team and team[0]["status"] == "fail" and team[0]["blocking"] is True
    assert summarize(results)["blocking"] >= 2


def test_out_of_range_weight_is_blocking():
    results = evaluate(_context([_target(weight="120")]))
    assert _find(results, "weight-range")[0]["status"] == "fail"


def test_duplicate_names_and_references_are_warnings():
    targets = [
        _target(1, name="指标A", weight="50", uuid="u1"),
        _target(2, name="指标A", weight="50", uuid="u1"),
    ]
    results = evaluate(_context(targets, libraries={"u1": {"status": 0, "deleted": False, "name": "指标A",
                                                           "index_type": "业务指标", "version": "1"}}))
    codes = [item["code"] for item in results if item["status"] == "warn"]
    assert "duplicate-name" in codes and "duplicate-reference" in codes
    assert summarize(results)["status"] == "warn"


def test_inactive_and_stale_library_references_are_warnings():
    target = _target(
        source="library",
        uuid="u1",
        snapshot={"version": "v1", "name": "旧名称", "index_type": "业务指标"},
    )
    results = evaluate(
        _context(
            [target],
            libraries={
                "u1": {
                    "status": 1,
                    "deleted": False,
                    "name": "新名称",
                    "index_type": "业务指标",
                    "version": "v2",
                }
            },
        )
    )
    state = _find(results, "index-state")[0]
    version = _find(results, "index-version")[0]
    assert state["status"] == "warn" and "已停用" in state["facts"][0]
    assert version["status"] == "warn" and "名称" in version["facts"][0]


def test_missing_definition_and_text_target_are_warnings():
    results = evaluate(_context([_target(definition="", target_value="完成")]))
    assert _find(results, "definition-missing")[0]["status"] == "warn"
    assert _find(results, "target-format")[0]["status"] == "warn"


def test_no_strategy_and_inactive_period_are_warnings():
    results = evaluate(_context([_target()], period_active=False))
    assert _find(results, "strategy-link")[0]["status"] == "warn"
    assert _find(results, "period-state")[0]["status"] == "warn"


def test_archived_contract_is_blocking():
    results = evaluate(_context([_target()], contract={"archived_at": "2026-01-01T00:00:00Z"}))
    archived = _find(results, "contract-archived")[0]
    assert archived["status"] == "fail" and archived["blocking"] is True


def test_auto_fix_suggestions_present_for_every_non_pass_result():
    results = evaluate(_context([_target(weight="50")]))
    for item in results:
        if item["status"] in {"warn", "fail"}:
            assert item["suggestion"], item["code"]
        assert item["scenario"] and item["version"] == RULE_VERSION


def test_summary_counts_match_results():
    results = evaluate(_context([_target()]))
    summary = summarize(results)
    assert summary["total"] == len(results)
    assert summary["pass"] + summary["warn"] + summary["fail"] + summary["unassessed"] == len(results)


def test_org_completeness_lists_every_missing_type_even_at_full_weight():
    results = evaluate(_context([_target()], contract={"dept_type": "经营体"}))
    item, = _find(results, "contract-targets")
    assert item["blocking"] and item["status"] == "fail"
    assert "缺少：战略指标、财务指标、团队管理指标" in item["facts"]
    assert _find(results, "team-weight")[0]["status"] == "unassessed"
    assert _find(results, "weight-total")[0]["status"] == "pass"


def test_org_completeness_matches_org_scope_and_accepts_legacy_team_type():
    rows = [_target(weight="95"), _target(2, name="团队", index_type="团队管理与个人成长指标", weight="5")]
    results = evaluate(_context(rows, contract={"dept_type": "无战略指标-非经营体"}))
    assert _find(results, "contract-targets")[0]["status"] == "pass"
    assert not _find(results, "strategy-link")
    assert _find(results, "team-weight")[0]["status"] == "pass"
    results = evaluate(_context(rows, contract={"dept_type": "有战略指标-非经营体"}))
    assert "缺少：战略指标" in _find(results, "contract-targets")[0]["facts"]
    rows.append(_target(3, name="战略", index_type="战略指标", source="strategy", weight="0"))
    results = evaluate(_context(rows, contract={"dept_type": "有战略指标-非经营体"}))
    assert _find(results, "contract-targets")[0]["status"] == "pass"
    rows.append(_target(4, name="财务", index_type="财务指标", weight="0"))
    results = evaluate(_context(rows, contract={"dept_type": "经营体"}))
    assert _find(results, "contract-targets")[0]["status"] == "pass"
