"""P7 合约 AI 持久任务测试：类型分发、结果映射、权限拒绝与幂等登记。"""

import asyncio
from types import SimpleNamespace

import pytest

from app.modules.ai.harness.contracts import Principal, RunContext
from app.modules.ai.harness.worker import TASK_RUNNERS, task_kind
from app.modules.perf.contract_ai import task as task_module


def _task(**overrides) -> SimpleNamespace:
    values = {
        "task_id": "t1",
        "status": "completed",
        "error": None,
        "result": None,
        "resolved_scope": {"kind": task_module.KIND_DOCUMENT, "file_name": "a.xlsx", "file_hash": "h", "file_size": 3},
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def test_task_kind_is_read_from_resolved_scope():
    assert task_kind(_task()) == task_module.KIND_DOCUMENT
    assert task_kind(_task(resolved_scope={})) == ""


def test_register_runners_is_idempotent_and_registers_both():
    task_module.register_contract_ai_runners()
    task_module.register_contract_ai_runners()
    assert task_module.KIND_DOCUMENT in TASK_RUNNERS
    assert task_module.KIND_BRIEF in TASK_RUNNERS


def test_document_from_completed_task_keeps_payload_and_type():
    document = {
        "status": "completed",
        "file_name": "a.xlsx",
        "file_type": "xlsx",
        "file_hash": "h",
        "file_size": 3,
        "parser": "xlsx",
        "sections": [],
        "tables": [],
        "text_preview": "",
        "items": [],
        "warnings": [],
    }
    out = task_module.document_from_task(_task(result=document))
    assert out.status == "completed"
    assert out.task_id == "t1"
    assert out.file_name == "a.xlsx"


@pytest.mark.parametrize(("status", "expected"), [("queued", "queued"), ("running", "running"), ("failed", "failed"),
                                                   ("cancelled", "cancelled")])
def test_document_from_task_does_not_pretend_completed(status, expected):
    out = task_module.document_from_task(_task(status=status, error="boom" if status == "failed" else None))
    assert out.status == expected
    assert out.items == []


def test_brief_from_completed_task_maps_key_fields():
    result = {
        "contract_id": 9,
        "status": "completed",
        "version_no": 1,
        "content_hash": "h",
        "rule_version": "contract-review/v1",
        "basic_info": {"dept_name": "AI创新中心"},
        "structure": {"count": 2},
        "weights": {"total": "100"},
        "strategy": {},
        "version_diff": {},
        "history_compare": {},
        "review": {},
        "risks": [],
        "key_checks": ["无"],
        "semantic_summary": "",
        "facts": [],
        "cached": False,
        "stale": False,
        "model": "",
        "warnings": [],
        "error": "",
        "generated_at": "",
        "elapsed_ms": 1,
    }
    out = task_module.brief_from_task(
        _task(result=result, resolved_scope={"kind": task_module.KIND_BRIEF, "contract_id": 9})
    )
    assert out.status == "completed" and out.contract_id == 9
    assert out.structure["count"] == 2


def test_brief_from_failed_task_reports_contract_and_error():
    task = _task(status="failed", error="模型超时", resolved_scope={"kind": task_module.KIND_BRIEF, "contract_id": 9})
    out = task_module.brief_from_task(task)
    assert out.status == "failed" and out.contract_id == 9 and out.error == "模型超时"


def test_document_runner_rejects_principal_without_contract_permission():
    ctx = RunContext(
        principal=Principal(user_id=1, username="user", permissions=frozenset()),
        allowed_tools=frozenset(),
    )
    with pytest.raises(PermissionError):
        asyncio.run(task_module.ContractDocumentRunner()(_task(), ctx, None, 1))


def test_brief_runner_rejects_principal_without_contract_permission():
    ctx = RunContext(
        principal=Principal(user_id=1, username="user", permissions=frozenset()),
        allowed_tools=frozenset(),
    )
    task = _task(resolved_scope={"kind": task_module.KIND_BRIEF, "contract_id": 9})
    with pytest.raises(PermissionError):
        asyncio.run(task_module.ContractBriefRunner()(task, ctx, None, 1))


def test_find_document_task_reuses_only_completed_same_hash(monkeypatch):
    completed = _task()
    failed = _task(task_id="t2", status="failed")
    other = _task(task_id="t3", resolved_scope={"kind": task_module.KIND_DOCUMENT, "file_hash": "other"})

    class _Store:
        async def list(self, owner_id, *, session_id=None, limit=50):
            return [failed, other, completed]

    monkeypatch.setattr(task_module, "TaskStore", lambda: _Store())
    principal = SimpleNamespace(user_id=1)
    found = asyncio.run(task_module.find_document_task(principal, "h"))
    assert found is completed


def test_enqueue_document_creates_queued_task_with_scope(test_client):
    principal = Principal(user_id=1, username="tester", permissions=frozenset({"module_perf:contract:edit"}))
    task = asyncio.run(
        task_module.enqueue_document(
            principal,
            {"file_name": "a.xlsx", "file_type": "xlsx", "file_hash": "abc", "file_size": 3, "path": "/tmp/a.xlsx"},
        )
    )
    assert task.status == "queued"
    assert task.resolved_scope["kind"] == task_module.KIND_DOCUMENT
    assert task.resolved_scope["file_hash"] == "abc"


def test_document_runner_parses_real_file_with_permission(tmp_path, monkeypatch):
    from app.config.setting import settings

    monkeypatch.setattr(settings, "UPLOAD_FILE_PATH", tmp_path)
    path = tmp_path / "contract" / "runner.xlsx"
    path.parent.mkdir()
    from openpyxl import Workbook

    workbook = Workbook()
    workbook.active.append(["指标名称", "目标值"])
    workbook.active.append(["指标A", "100"])
    workbook.save(path)

    ctx = RunContext(
        principal=Principal(
            user_id=1,
            username="tester",
            permissions=frozenset({"module_perf:contract:edit"}),
        ),
        allowed_tools=frozenset(),
    )
    task = _task(resolved_scope={
        "kind": task_module.KIND_DOCUMENT,
        "path": str(path),
        "file_name": "runner.xlsx",
        "file_hash": "h",
        "file_size": path.stat().st_size,
    })
    result = asyncio.run(task_module.ContractDocumentRunner()(task, ctx, None, 1))
    assert result["status"] == "completed"
    assert result["items"][0]["index_name"] == "指标A"
