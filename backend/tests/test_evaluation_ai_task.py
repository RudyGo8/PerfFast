"""P8 评价持久任务：类型分发、结果映射、权限拒绝与幂等登记。"""

import asyncio
from types import SimpleNamespace

import pytest

from app.modules.ai.harness.contracts import Principal, RunContext
from app.modules.ai.harness.worker import TASK_RUNNERS
from app.modules.perf.evaluation_ai import task as task_module


def _task(**overrides) -> SimpleNamespace:
    values = {
        "task_id": "t1",
        "status": "completed",
        "error": None,
        "result": None,
        "resolved_scope": {
            "kind": task_module.KIND_SELF_BATCH,
            "period_code": "26H2",
            "dept_id": 10,
            "target_ids": [101],
            "semantic": False,
        },
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def _ctx(permissions=frozenset()):
    return RunContext(
        principal=Principal(user_id=1, username="user", permissions=permissions),
        allowed_tools=frozenset(),
    )


def test_register_runners_is_idempotent_and_registers_both():
    task_module.register_evaluation_ai_runners()
    task_module.register_evaluation_ai_runners()
    assert task_module.KIND_SELF_BATCH in TASK_RUNNERS
    assert task_module.KIND_BRIEF in TASK_RUNNERS


def test_batch_runner_rejects_principal_without_review_permission():
    with pytest.raises(PermissionError):
        asyncio.run(task_module.EvaluationSelfBatchRunner()(_task(), _ctx(), None, 1))


def test_brief_runner_rejects_principal_without_review_permission():
    with pytest.raises(PermissionError):
        asyncio.run(
            task_module.EvaluationBriefRunner()(
                _task(resolved_scope={"kind": task_module.KIND_BRIEF, "period_code": "26H2", "dept_id": 10}),
                _ctx(),
                None,
                1,
            )
        )


def test_batch_from_completed_task_keeps_scope_and_items():
    result = {
        "scope": {"period_code": "26H2", "dept_id": 10, "dept_name": "AI创新中心"},
        "status": "completed",
        "items": [{"index_name": "研发交付率", "proposed_description": "实际完成"}],
        "summary": {"total": 1},
        "warnings": [],
    }
    out = task_module.batch_from_task(_task(result=result))
    assert out.status == "completed" and out.task_id == "t1"
    assert out.scope.period_code == "26H2"
    assert out.items[0].index_name == "研发交付率"


@pytest.mark.parametrize(("status", "expected"), [("queued", "queued"), ("running", "running"),
                                                   ("failed", "failed"), ("cancelled", "cancelled")])
def test_batch_from_task_does_not_pretend_completed(status, expected):
    out = task_module.batch_from_task(_task(status=status, error="boom" if status == "failed" else None))
    assert out.status == expected
    assert out.items == []


def test_brief_from_failed_task_reports_period_and_error():
    task = _task(
        status="failed",
        error="模型超时",
        resolved_scope={"kind": task_module.KIND_BRIEF, "period_code": "26H2", "dept_id": 10},
    )
    out = task_module.brief_from_task(task)
    assert out.status == "failed"
    assert out.period_code == "26H2" and out.dept_id == 10
    assert out.error == "模型超时"


def test_enqueue_batch_creates_queued_task_with_scope(test_client):
    principal = Principal(user_id=1, username="tester", permissions=frozenset({"module_perf:review:query"}))
    task = asyncio.run(
        task_module.enqueue_self_batch(
            principal, "26H2", 10, target_ids=[101, 102], semantic=False
        )
    )
    assert task.status == "queued"
    assert task.resolved_scope["kind"] == task_module.KIND_SELF_BATCH
    assert task.resolved_scope["target_ids"] == [101, 102]
