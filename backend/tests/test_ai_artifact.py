"""结构化产物契约测试：类型校验、确定性构建与证据过滤。"""

from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.modules.ai.harness.artifact import Artifact, build_brief, build_checklist, build_from_evidence
from app.modules.ai.harness.evidence import EvidenceBook, Fact, register_evidence_extractor


@register_evidence_extractor("artifact_demo")
def _extract(payload: dict):
    for row in (payload.get("data") or {}).get("rows") or []:
        yield Fact(
            metric=row["metric"],
            subject=row.get("subject", ""),
            value=Decimal(str(row["value"])),
            unit=row.get("unit", ""),
            period=row.get("period", ""),
            required_domains=list(row.get("required_domains") or []),
        )


def _book(rows: list[dict]) -> EvidenceBook:
    book = EvidenceBook("t-artifact")
    book.add("artifact_demo", {"status": "ok", "data": {"rows": rows}, "provenance": []})
    return book


def test_builds_cards_table_and_evidence_list():
    artifacts = build_from_evidence(_book([{"metric": "合约数量", "subject": "甲部门", "value": 3, "unit": "份"}]))
    assert [item.type for item in artifacts] == ["metric_cards", "table", "evidence_list"]
    cards = artifacts[0]
    assert cards.data["items"][0]["label"] == "合约数量"
    assert cards.data["items"][0]["value"] == "3"
    assert cards.status == "verified"
    assert cards.evidence_ids


def test_line_chart_needs_two_periods():
    artifacts = build_from_evidence(
        _book(
            [
                {"metric": "得分", "subject": "甲部门", "value": 80, "unit": "分", "period": "2026H1"},
                {"metric": "得分", "subject": "甲部门", "value": 86, "unit": "分", "period": "2026H2"},
            ]
        )
    )
    types = [item.type for item in artifacts]
    assert "line_chart" in types
    chart = next(item for item in artifacts if item.type == "line_chart")
    assert chart.data["categories"] == ["2026H1", "2026H2"]
    assert chart.data["series"][0]["values"] == [80.0, 86.0]


def test_bar_chart_for_multiple_subjects():
    artifacts = build_from_evidence(
        _book(
            [
                {"metric": "得分", "subject": "甲部门", "value": 80, "unit": "分", "period": "2026H2"},
                {"metric": "得分", "subject": "乙部门", "value": 90, "unit": "分", "period": "2026H2"},
            ]
        )
    )
    chart = next(item for item in artifacts if item.type == "bar_chart")
    assert chart.data["categories"] == ["甲部门", "乙部门"]


def test_unverified_facts_are_excluded():
    artifacts = build_from_evidence(
        _book([{"metric": "得分", "subject": "甲部门", "value": 80, "unit": "分", "required_domains": ["missing"]}])
    )
    assert artifacts == []


def test_payload_validation_rejects_unknown_columns():
    with pytest.raises(ValidationError):
        Artifact.build(
            artifact_type="table",
            title="明细",
            status="verified",
            data={
                "columns": [{"key": "a", "label": "A"}],
                "rows": [{"b": 1}],
                "total_count": 1,
            },
        )


def test_payload_validation_rejects_mismatched_series():
    with pytest.raises(ValidationError):
        Artifact.build(
            artifact_type="line_chart",
            title="趋势",
            status="verified",
            data={"categories": ["a", "b"], "series": [{"name": "s", "values": [1.0]}]},
        )


def test_checklist_and_brief_builders():
    checklist = build_checklist([{"code": "weight_sum", "severity": "block", "message": "权重合计不等于 100%"}])
    assert checklist.type == "checklist"
    assert checklist.data["items"][0]["severity"] == "block"

    brief = build_brief([{"title": "编制情况", "content": "共 3 份合约"}], title="EMT 审查简报", status="partial")
    assert brief.type == "brief"
    assert brief.status == "partial"
