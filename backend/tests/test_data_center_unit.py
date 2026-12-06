"""数据中心纯函数与目录单元测试（不依赖数据库）。"""

from app.modules.perf.data_center.metrics import snapshot_diff


def test_snapshot_diff_reports_numeric_delta_and_added_keys() -> None:
    diff = snapshot_diff(
        {"total": 10, "by_type": {"战略指标": 3}, "latest_batch": "b1"},
        {"total": 12, "by_type": {"战略指标": 4, "业务指标": 1}, "latest_batch": "b2"},
    )
    by_key = {item["key"]: item for item in diff}
    assert by_key["total"] == {"key": "total", "before": 10, "after": 12, "delta": 2}
    assert by_key["by_type.战略指标"]["delta"] == 1
    assert by_key["by_type.业务指标"] == {
        "key": "by_type.业务指标",
        "before": None,
        "after": 1,
        "delta": None,
    }
    assert by_key["latest_batch"]["delta"] is None


def test_snapshot_diff_returns_empty_without_previous_snapshot() -> None:
    assert snapshot_diff(None, {"total": 10}) == []
