"""P5.4 待办智能助理测试：风险与优先级的确定性规则、跳转回落与产物。

不依赖数据库：待办条目用 Schema 构造，规则函数纯计算。
"""

from datetime import UTC, date, datetime, timedelta

from app.modules.perf.ai_tools import todo as todo_mod
from app.modules.perf.inbox.schema import InboxItemSchema


def _item(**kwargs) -> InboxItemSchema:
    base = {
        "key": "contract:1",
        "biz_type": "contract",
        "biz_type_label": "经营合约审批",
        "biz_id": 1,
        "title": "26H2 经营合约审批",
        "status": "pending",
        "status_label": "待审批",
        "detail_path": "/contract/approval",
    }
    return InboxItemSchema(**{**base, **kwargs})


TODAY = date(2026, 6, 30)


def test_period_ended_marks_overdue_and_high_priority():
    assessed = todo_mod.assess(_item(), period_end=TODAY - timedelta(days=1), today=TODAY)
    assert assessed["risk"] == "overdue"
    assert assessed["priority"] == "high"
    assert assessed["period_end"] == "2026-06-29"


def test_period_ending_soon_marks_due_soon():
    assessed = todo_mod.assess(_item(), period_end=TODAY + timedelta(days=3), today=TODAY)
    assert assessed["risk"] == "due_soon"
    assert assessed["risk_label"] == "即将到期"


def test_period_far_away_is_normal():
    assessed = todo_mod.assess(_item(), period_end=TODAY + timedelta(days=60), today=TODAY)
    assert assessed["risk"] == "normal"
    assert assessed["priority"] in {"medium", "low"}


def test_missing_period_is_unknown_not_invented():
    assessed = todo_mod.assess(_item(), period_end=None, today=TODAY)
    assert assessed["risk"] == "unknown"
    assert assessed["period_end"] == ""
    assert "无周期截止" in assessed["reasons"][0]


def test_waiting_days_raise_priority():
    submitted = datetime(2026, 6, 15, 9, 0, tzinfo=UTC)
    assessed = todo_mod.assess(_item(submitted_at=submitted), period_end=TODAY + timedelta(days=60), today=TODAY)
    assert assessed["waiting_days"] == 15
    assert assessed["score"] >= 20 + 30
    assert any("等待" in reason for reason in assessed["reasons"])


def test_repeated_round_adds_weight():
    first = todo_mod.assess(_item(round_no=1), period_end=TODAY + timedelta(days=60), today=TODAY)
    second = todo_mod.assess(_item(round_no=2), period_end=TODAY + timedelta(days=60), today=TODAY)
    assert second["score"] == first["score"] + 10
    assert any("轮" in reason for reason in second["reasons"])


def test_flow_weight_prefers_review_over_unknown_type():
    review = todo_mod.assess(_item(biz_type="initial_review"), period_end=None, today=TODAY)
    other = todo_mod.assess(_item(biz_type="unknown_type"), period_end=None, today=TODAY)
    assert review["score"] > other["score"]


def test_detail_path_falls_back_when_page_not_accessible():
    assert todo_mod._path("/contract/approval", {"/contract/approval"}, "/workflow/inbox") == "/contract/approval"
    assert todo_mod._path("/contract/approval", set(), "/workflow/inbox") == "/workflow/inbox"
    assert todo_mod._path(None, set(), "") == ""


def test_answer_reports_counts_and_entry():
    summary = {"total": 5, "analyzed": 3, "overdue": 1, "due_soon": 1, "high": 2}
    rows = [
        {"title": "合约审批", "biz_type_label": "经营合约审批", "status_label": "待审批",
         "risk_label": "已逾期", "priority": "high", "waiting_days": 8},
    ]
    text = todo_mod._answer(summary, rows, "/workflow/inbox")
    assert "5 条待办" in text and "已逾期 1 条" in text
    assert "合约审批" in text
    assert "/workflow/inbox" in text


def test_answer_without_todos_is_explicit():
    summary = {"total": 0, "analyzed": 0, "overdue": 0, "due_soon": 0, "high": 0}
    assert todo_mod._answer(summary, [], "/workflow/inbox") == "你当前没有待办事项。"


def test_links_become_navigation_artifact():
    payload = {
        "status": "ok",
        "data": {"links": [{"title": "审批待办中心", "path": "/workflow/inbox", "reason": "查看并处理全部待办"}]},
    }
    artifacts = todo_mod._todo_navigation(payload)
    assert [item.type for item in artifacts] == ["navigation"]
    assert artifacts[0].data["items"][0]["path"] == "/workflow/inbox"
    assert todo_mod._todo_navigation({"status": "ok", "data": {"links": []}}) == []
