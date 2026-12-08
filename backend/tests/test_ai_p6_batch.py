"""P6 批量诊断任务接入测试：任务分发、结果映射与权限拒绝。

不连接数据库：只覆盖确定性映射与 harness 分发约定；真实队列执行见
``test_ai_p6_integration.py`` 与文档中的限制说明。
"""

import asyncio
from types import SimpleNamespace

import pytest

from app.modules.ai.harness.contracts import Principal, RunContext
from app.modules.ai.harness.worker import TASK_RUNNERS, register_task_runner, task_kind
from app.modules.perf.index_ai import batch


def _task(**overrides) -> SimpleNamespace:
    values = {
        "task_id": "t1",
        "status": "completed",
        "error": None,
        "result": None,
        "resolved_scope": {"kind": batch.KIND, "index_ids": [5]},
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def test_task_kind_reads_resolved_scope():
    assert task_kind(_task()) == batch.KIND
    assert task_kind(_task(resolved_scope={})) == ""


def test_register_task_runner_rejects_duplicate():
    register_task_runner("test-kind", object())
    try:
        with pytest.raises(ValueError):
            register_task_runner("test-kind", object())
    finally:
        TASK_RUNNERS.pop("test-kind", None)


def test_register_health_batch_runner_is_idempotent():
    batch.register_health_batch_runner()
    batch.register_health_batch_runner()
    assert batch.KIND in TASK_RUNNERS


def test_batch_from_task_maps_completed_result():
    task = _task(
        result={
            "items": [{"index_id": 5, "name": "AI建设与成果", "score": 88, "rule_version": "index-health/v1"}],
            "failed": [{"index_id": 9, "error": "诊断失败"}],
            "summary": {"total": 1, "assessed": 1, "average_score": 88.0, "elapsed_ms": 12},
            "rule_version": "index-health/v1",
            "truncated": True,
        }
    )
    out = batch.batch_from_task(task)
    assert out.status == "completed"
    assert out.task_id == "t1"
    assert out.total == 1
    assert out.items[0].name == "AI建设与成果"
    assert out.failed == [{"index_id": 9, "error": "诊断失败"}]
    assert out.truncated is True
    assert out.elapsed_ms == 12


@pytest.mark.parametrize(
    ("status", "expected"),
    [("queued", "queued"), ("running", "running"), ("cancelled", "cancelled"), ("failed", "failed")],
)
def test_batch_from_task_does_not_pretend_completed(status, expected):
    out = batch.batch_from_task(_task(status=status, error="boom" if status == "failed" else None))
    assert out.status == expected
    assert out.items == []


def test_runner_rejects_principal_without_index_permission():
    ctx = RunContext(
        principal=Principal(user_id=1, username="user", permissions=frozenset()),
        allowed_tools=frozenset(),
    )
    with pytest.raises(PermissionError):
        asyncio.run(batch.IndexHealthBatchRunner()(_task(), ctx, None, 1))


def test_enqueue_health_batch_creates_queued_task(test_client):
    """P6 遗留补充：验证入队落到持久任务表（SQLite 临时库），不执行 worker。"""
    from app.modules.ai.harness.tasks import TaskStore
    from app.modules.perf.index_ai.batch import enqueue_health_batch

    principal = Principal(user_id=1, username="tester", permissions=frozenset({"module_perf:index:query"}))
    task = asyncio.run(enqueue_health_batch(principal=principal, index_ids=[5, 6], truncated=True))
    assert task.status == "queued"
    assert task.resolved_scope["kind"] == batch.KIND
    assert task.resolved_scope["index_ids"] == [5, 6]
    assert task.resolved_scope["truncated"] is True
    stored = asyncio.run(TaskStore().get(task.task_id, principal.user_id))
    assert stored is not None and stored.task_id == task.task_id
