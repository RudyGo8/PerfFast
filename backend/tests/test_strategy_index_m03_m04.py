"""M03 战略管理 / M04 指标管理的关键链路回归。

覆盖本分支新增的能力：
- 战略三表维护（含二级策略承接部门多值与版本号）；
- 季度监控服务端分页与批量保存；
- 指标库编号/属性/取数源/版本历史/历史使用频次；
- 指标新增→三轮审批→版本 1，修改→版本 2，废弃→停用并写失效时间。

全部走 conftest 的临时 SQLite 库，不触碰开发库与生产库。
"""

from __future__ import annotations

import asyncio
import os
import re
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.config.setting import settings
from app.core.base_schema import AuthSchema, CoreUserSchema
from app.modules.perf.approval.model import (
    ApprovalInstanceModel,
    ApprovalLogModel,
    ApprovalNodeModel,
    WorkflowNotificationModel,
    WorkflowOutboxModel,
    WorkflowTaskModel,
)
from app.modules.perf.index.change_service import IndexChangeService, _engine_task_probe
from app.modules.perf.index.constants import INDEX_BIZ_TYPE, STATUS_APPROVED
from app.modules.perf.index.model import IndexChangeModel, IndexLibraryModel
from app.modules.perf.org.scope import get_user_role_codes
from app.modules.perf.strategy.model import StrategyModel
from app.modules.system.dept.model import DeptModel
from app.modules.system.user.model import UserModel

BASE = "/api/v1"
# 指标申请必须由非管理员业务账号发起：管理员直接新增会跳过审批流（业务需求明确的管理员路径）
APPLICANT = ("2457", "123456")


@pytest.fixture(autouse=True)
def _disable_operation_log(monkeypatch):
    """写接口的操作日志走 BackgroundTask，SQLite 下会与本请求事务争锁并拖慢用例。

    本文件只验证 M03/M04 业务链路，操作日志落库不在验证范围，这里关闭日志写入。
    """
    monkeypatch.setattr(settings, "OPERATION_RECORD_METHOD", [])


def _data(resp, expected_status: int = 200):
    assert resp.status_code == expected_status, resp.text
    body = resp.json()
    assert body["code"] == 0, body
    return body["data"]


@pytest.fixture(scope="module")
def applicant(_api_client):
    """真实业务申请人（指标协同管理角色，非管理员）：管理员创建会跳过审批流。"""
    username, password = APPLICANT
    resp = _api_client.post(
        "/system/auth/login", data={"username": username, "password": password}
    )
    assert (
        resp.status_code == 200
    ), f"申请人（真实账号 {username}）登录失败: {resp.text}"
    return {"Authorization": f"Bearer {resp.json()['data']['access_token']}"}


_CREATED_DEPTS: list[int] = []
_CREATED_STRATEGIES: list[int] = []
_CREATED_INDEXES: list[int] = []
_CREATED_CHANGES: list[int] = []


@pytest.fixture(scope="module", autouse=True)
def _cleanup_created_rows():
    """真实库模式下清理本模块创建的部门/战略/指标/审批链；SQLite 临时库无需处理。"""
    yield
    if os.getenv("AI_INTEGRATION_PG") == "1":
        asyncio.run(_delete_created_rows())


async def _delete_created_rows() -> None:
    engine = create_async_engine(settings.ASYNC_DB_URI)
    try:
        async with AsyncSession(engine) as db, db.begin():
            if _CREATED_CHANGES:
                instance_ids = (
                    (
                        await db.execute(
                            select(ApprovalInstanceModel.id).where(
                                ApprovalInstanceModel.biz_type == INDEX_BIZ_TYPE,
                                ApprovalInstanceModel.biz_id.in_(_CREATED_CHANGES),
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
                                    WorkflowOutboxModel.aggregate_id.in_(
                                        [
                                            str(instance_id)
                                            for instance_id in instance_ids
                                        ]
                                    )
                                )
                            )
                        )
                        .scalars()
                        .all()
                    )
                    if outbox_ids:
                        await db.execute(
                            delete(WorkflowNotificationModel).where(
                                WorkflowNotificationModel.outbox_id.in_(outbox_ids)
                            )
                        )
                        await db.execute(
                            delete(WorkflowOutboxModel).where(
                                WorkflowOutboxModel.id.in_(outbox_ids)
                            )
                        )
                    await db.execute(
                        delete(ApprovalLogModel).where(
                            ApprovalLogModel.instance_id.in_(instance_ids)
                        )
                    )
                    await db.execute(
                        delete(WorkflowTaskModel).where(
                            WorkflowTaskModel.instance_id.in_(instance_ids)
                        )
                    )
                    await db.execute(
                        delete(ApprovalNodeModel).where(
                            ApprovalNodeModel.instance_id.in_(instance_ids)
                        )
                    )
                    await db.execute(
                        delete(ApprovalInstanceModel).where(
                            ApprovalInstanceModel.id.in_(instance_ids)
                        )
                    )
                await db.execute(
                    delete(IndexChangeModel).where(
                        IndexChangeModel.id.in_(_CREATED_CHANGES)
                    )
                )
            if _CREATED_STRATEGIES:
                await db.execute(
                    delete(StrategyModel).where(
                        StrategyModel.id.in_(_CREATED_STRATEGIES)
                    )
                )
            if _CREATED_INDEXES:
                await db.execute(
                    delete(IndexLibraryModel).where(
                        IndexLibraryModel.id.in_(_CREATED_INDEXES)
                    )
                )
            if _CREATED_DEPTS:
                await db.execute(
                    delete(DeptModel).where(DeptModel.id.in_(_CREATED_DEPTS))
                )
        _CREATED_DEPTS.clear()
        _CREATED_STRATEGIES.clear()
        _CREATED_INDEXES.clear()
        _CREATED_CHANGES.clear()
    finally:
        await engine.dispose()


def _unique(prefix: str) -> str:
    return f"{prefix}-{uuid4().hex[:8]}"


def _create_dept(test_client, headers, name: str) -> int:
    """建一个一级考核部门（`D-` 前缀才进入承接部门/取数源选项）。"""
    payload = {
        "name": name,
        "code": f"DTEST{uuid4().hex[:10].upper()}",
        "order": 1,
        "status": 0,
    }
    dept_id = int(
        _data(
            test_client.post(f"{BASE}/perf/dept/create", json=payload, headers=headers)
        )["id"]
    )
    _CREATED_DEPTS.append(dept_id)
    return dept_id


def _approve_pending(change_id: int) -> None:
    """按流程实例的真实待办推进审批。

    审批人由工作流节点候选（角色/人员）在当前库里展开，测试不预设轮次与账号；
    每一步都用该待办的真实处理人身份调用服务层，和 HTTP 控制器走同一条路径。
    """
    asyncio.run(_approve_pending_tasks(change_id))


async def _approve_pending_tasks(change_id: int) -> None:
    engine = create_async_engine(settings.ASYNC_DB_URI)
    try:
        async with AsyncSession(engine) as db, db.begin():
            for _ in range(8):
                change = await db.get(IndexChangeModel, change_id)
                assert change is not None, f"指标申请不存在: {change_id}"
                if change.status == STATUS_APPROVED:
                    return
                task = await db.scalar(
                    select(WorkflowTaskModel)
                    .join(
                        ApprovalInstanceModel,
                        ApprovalInstanceModel.id == WorkflowTaskModel.instance_id,
                    )
                    .where(
                        ApprovalInstanceModel.biz_type == INDEX_BIZ_TYPE,
                        ApprovalInstanceModel.biz_id == change_id,
                        WorkflowTaskModel.status == "pending",
                        WorkflowTaskModel.is_deleted.is_(False),  # noqa: E712
                    )
                    .order_by(WorkflowTaskModel.id)
                    .limit(1)
                )
                assert (
                    task is not None
                ), f"流程已无待办任务但申请未通过: {change.status}"
                user = await db.get(UserModel, task.assignee_id)
                assert user is not None, f"待办处理人不存在: {task.assignee_id}"
                identity = (
                    {"kind": "role", "role_code": task.assignee_role}
                    if task.assignee_role
                    else None
                )
                auth = AuthSchema(
                    user=CoreUserSchema.model_validate(user), identity=identity
                )
                await IndexChangeService(auth, db).approve(change_id, None)
            raise AssertionError("审批轮次超过预期，流程未收敛")
    finally:
        await engine.dispose()


def _create_index(
    test_client, headers, applicant, name: str, index_type: str = "业务指标", **extra
) -> int:
    source_dept_id = extra.pop("source_dept_id", None) or _create_dept(
        test_client, headers, _unique("取数源部门")
    )
    payload = {
        "name": name,
        "index_type": index_type,
        "category": "回归分类",
        "definition": "回归用指标定义",
        "source_dept_id": source_dept_id,
        **extra,
    }
    change = _data(
        test_client.post(f"{BASE}/perf/index/create", json=payload, headers=applicant)
    )
    _CREATED_CHANGES.append(int(change["id"]))
    _approve_pending(int(change["id"]))
    approved = _data(
        test_client.get(
            f"{BASE}/perf/index/change/detail/{change['id']}", headers=headers
        )
    )
    index_id = int(approved["index_id"])
    _CREATED_INDEXES.append(index_id)
    return index_id


# ============================ M04 指标库 ============================


def test_index_approval_generates_code_attribute_and_version_snapshot(
    test_client, auth_headers, applicant
):
    """新增审批通过 → 生成编号、落属性、写入版本 1 快照。"""
    name = _unique("回归-指标")
    index_id = _create_index(
        test_client,
        auth_headers,
        applicant,
        name,
        index_type="团队管理与个人成长指标",  # 旧全称应归一为 H2 简称
        attribute="权重指标",
    )

    detail = _data(
        test_client.get(f"{BASE}/perf/index/detail/{index_id}", headers=auth_headers)
    )
    assert detail["index_type"] == "团队管理指标"
    assert detail["attribute"] == "权重指标"
    assert re.fullmatch(r"T\d{3}", detail["code"])
    assert detail["version"] == 1
    assert detail["usage_count"] == 0
    assert detail["effective_at"]

    versions = _data(
        test_client.get(f"{BASE}/perf/index/versions/{index_id}", headers=auth_headers)
    )
    assert [item["version"] for item in versions] == [1]
    assert versions[0]["change_type"] == "create"
    assert versions[0]["snapshot"]["code"] == detail["code"]


def test_index_update_bumps_version_and_keeps_history(
    test_client, auth_headers, applicant
):
    """修改审批通过 → 版本 +1，历史版本可追溯。"""
    name = _unique("回归-指标")
    index_id = _create_index(test_client, auth_headers, applicant, name)

    change = _data(
        test_client.put(
            f"{BASE}/perf/index/update/{index_id}",
            json={"attribute": "底限型指标", "definition": "回归用定义"},
            headers=auth_headers,
        )
    )
    _CREATED_CHANGES.append(int(change["id"]))
    _approve_pending(int(change["id"]))

    detail = _data(
        test_client.get(f"{BASE}/perf/index/detail/{index_id}", headers=auth_headers)
    )
    assert detail["attribute"] == "底限型指标"
    assert detail["version"] == 2

    versions = _data(
        test_client.get(f"{BASE}/perf/index/versions/{index_id}", headers=auth_headers)
    )
    assert [item["version"] for item in versions] == [2, 1]
    assert versions[0]["change_type"] == "update"
    assert versions[0]["snapshot"]["attribute"] == "底限型指标"


def test_index_delete_marks_expired_and_keeps_searchable(
    test_client, auth_headers, applicant
):
    """废弃审批通过 → 停用（可检索不可选）+ 写失效时间。"""
    name = _unique("回归-指标")
    index_id = _create_index(test_client, auth_headers, applicant, name)

    count = _data(
        test_client.request(
            "DELETE", f"{BASE}/perf/index/delete", json=[index_id], headers=auth_headers
        )
    )["count"]
    assert count == 1
    change_id = int(
        _data(
            test_client.get(
                f"{BASE}/perf/index/change/list?index_name={name}", headers=auth_headers
            )
        )["items"][0]["id"]
    )
    _CREATED_CHANGES.append(change_id)
    _approve_pending(change_id)

    detail = _data(
        test_client.get(f"{BASE}/perf/index/detail/{index_id}", headers=auth_headers)
    )
    assert detail["status"] == 1
    assert detail["expired_at"]
    assert detail["version"] == 2

    # 指标库仍可检索到（状态=1），但默认启用的选项不再返回
    listing = _data(
        test_client.get(
            f"{BASE}/perf/index/list?name={name}&status=1", headers=auth_headers
        )
    )
    assert listing["total"] == 1


def test_index_change_read_scope_is_instance_and_identity_bound(
    test_client, auth_headers, applicant
):
    """审批参与人可见严格限定在对应流程实例，并随当前生效身份收敛（防止跨部门/跨单据越权）。"""
    dept_id = _create_dept(test_client, auth_headers, _unique("取数源部门"))

    def create(name: str) -> int:
        payload = {
            "name": name,
            "index_type": "业务指标",
            "category": "回归",
            "definition": "权限回归",
            "source_dept_id": dept_id,
        }
        change_id = int(
            _data(
                test_client.post(
                    f"{BASE}/perf/index/create", json=payload, headers=applicant
                )
            )["id"]
        )
        _CREATED_CHANGES.append(change_id)
        return change_id

    change_a, change_b = create(_unique("回归-指标")), create(_unique("回归-指标"))
    asyncio.run(_assert_candidate_scope(change_a, change_b))


async def _assert_candidate_scope(change_a: int, change_b: int) -> None:
    engine = create_async_engine(settings.ASYNC_DB_URI)
    try:
        async with AsyncSession(engine) as db:
            task = await db.scalar(
                select(WorkflowTaskModel)
                .join(
                    ApprovalInstanceModel,
                    ApprovalInstanceModel.id == WorkflowTaskModel.instance_id,
                )
                .where(
                    ApprovalInstanceModel.biz_type == INDEX_BIZ_TYPE,
                    ApprovalInstanceModel.biz_id == change_a,
                    WorkflowTaskModel.status == "pending",
                )
                .order_by(WorkflowTaskModel.id)
                .limit(1)
            )
            assert task is not None and task.assignee_id is not None
            user = await db.get(UserModel, task.assignee_id)
            change_obj_a = await db.get(IndexChangeModel, change_a)
            change_obj_b = await db.get(IndexChangeModel, change_b)

            # 参与人判定（审批节点候选人）严格绑定到流程实例：只命中本单据
            auth = AuthSchema(
                user=CoreUserSchema.model_validate(user),
                identity=(
                    {"kind": "role", "role_code": task.assignee_role}
                    if task.assignee_role
                    else None
                ),
            )
            roles = await get_user_role_codes(auth, db)

            async def probe_ids(user_id: int, role_codes: set[str]) -> set[int]:
                return set(
                    (
                        await db.scalars(
                            select(IndexChangeModel.id).where(
                                IndexChangeModel.id.in_(
                                    [change_obj_a.id, change_obj_b.id]
                                ),
                                _engine_task_probe(
                                    user_id, role_codes, IndexChangeModel.id
                                ).exists(),
                            )
                        )
                    ).all()
                )

            # 候选人只命中自己有待办的实例（两张在途单都派给了他，因此都可见）
            expected = set(
                (
                    await db.scalars(
                        select(ApprovalInstanceModel.biz_id)
                        .join(
                            WorkflowTaskModel,
                            WorkflowTaskModel.instance_id == ApprovalInstanceModel.id,
                        )
                        .where(
                            ApprovalInstanceModel.biz_type == INDEX_BIZ_TYPE,
                            ApprovalInstanceModel.biz_id.in_(
                                [change_obj_a.id, change_obj_b.id]
                            ),
                            WorkflowTaskModel.assignee_id == user.id,
                            WorkflowTaskModel.is_deleted.is_(False),
                        )
                    )
                ).all()
            )
            assert expected and await probe_ids(user.id, roles) == expected

            # 非候选人（其他部门负责人）不会因角色候选判据看到这两张单据
            outsider = await db.scalar(
                select(UserModel).where(UserModel.username == "959")
            )
            assert outsider is not None
            outsider_auth = AuthSchema(
                user=CoreUserSchema.model_validate(outsider),
                identity={"kind": "role", "role_code": "dept_head"},
            )
            assert (
                await probe_ids(
                    outsider.id, await get_user_role_codes(outsider_auth, db)
                )
                == set()
            )

            # 切换到其他身份后，原审批角色不再生效，角色候选途径随之失效
            switched = AuthSchema(
                user=CoreUserSchema.model_validate(user),
                identity={"kind": "role", "role_code": "coo"},
            )
            codes = await get_user_role_codes(switched, db)
            assert task.assignee_role not in codes
    finally:
        await engine.dispose()


def test_index_meta_exposes_attributes_and_canonical_types(test_client, auth_headers):
    meta = _data(test_client.get(f"{BASE}/perf/index/meta", headers=auth_headers))
    assert meta["attributes"] == ["底限型指标", "权重指标", "红黑榜"]
    labels = [item["label"] for item in meta["types"]]
    assert labels == ["战略指标", "财务指标", "业务指标", "团队管理指标"]


# ============================ M03 战略管理 ============================


def _create_strategy_chain(
    test_client, headers, dept_id: int, year: int | None = None
) -> tuple[int, int, int]:
    strategy = _data(
        test_client.post(
            f"{BASE}/perf/strategy",
            json={
                "name": _unique("回归-战略"),
                "theme": "回归主题",
                "status": "active",
                "year": year,
            },
            headers=headers,
        ),
    )
    _CREATED_STRATEGIES.append(int(strategy["id"]))
    l1 = _data(
        test_client.post(
            f"{BASE}/perf/strategy/l1",
            json={
                "strategy_id": strategy["id"],
                "name": _unique("回归-一级策略"),
                "overall_progress": "steady_progress",
            },
            headers=headers,
        ),
    )
    l2 = _data(
        test_client.post(
            f"{BASE}/perf/strategy/l2",
            json={
                "level1_id": l1["id"],
                "name": _unique("回归-二级策略"),
                "annual_target": "≥100",
                "host_dept_ids": [dept_id],
                "contract_dept_ids": [dept_id],
            },
            headers=headers,
        ),
    )
    return int(strategy["id"]), int(l1["id"]), int(l2["id"])


def test_strategy_three_levels_carry_departments_and_version(test_client, auth_headers):
    dept_id = _create_dept(test_client, auth_headers, _unique("回归部门"))
    strategy_id, l1_id, l2_id = _create_strategy_chain(
        test_client, auth_headers, dept_id
    )

    tree = _data(
        test_client.get(f"{BASE}/perf/strategy/tree?level=full", headers=auth_headers)
    )
    node = next(item for item in tree if item["id"] == strategy_id)
    l1_node = next(item for item in node["children"] if item["id"] == l1_id)
    l2_node = next(item for item in l1_node["children"] if item["id"] == l2_id)
    assert l2_node["version"] == 1
    assert {ref["relation"] for ref in l2_node["depts"]} == {"host", "contract"}
    assert l2_node["dept_id"] == dept_id
    assert l2_node["uuid"]

    # 合约模块的稳定引用契约：uuid + version + 签约部门
    options = _data(
        test_client.get(
            f"{BASE}/perf/strategy/options?dept_id={dept_id}", headers=auth_headers
        )
    )
    option = next(item for item in options if item["id"] == l2_id)
    assert option["uuid"] == l2_node["uuid"]
    assert option["version"] == 1

    # 修改内容 → 版本 +1
    updated = _data(
        test_client.put(
            f"{BASE}/perf/strategy/l2/{l2_id}",
            json={"name": l2_node["name"] + "-改"},
            headers=auth_headers,
        )
    )
    assert updated["version"] == 2


def test_strategy_delete_requires_empty_children(test_client, auth_headers):
    dept_id = _create_dept(test_client, auth_headers, _unique("回归部门"))
    strategy_id, l1_id, l2_id = _create_strategy_chain(
        test_client, auth_headers, dept_id
    )

    assert (
        test_client.delete(
            f"{BASE}/perf/strategy/{strategy_id}", headers=auth_headers
        ).status_code
        == 409
    )
    assert (
        test_client.delete(
            f"{BASE}/perf/strategy/l1/{l1_id}", headers=auth_headers
        ).status_code
        == 409
    )

    _data(test_client.delete(f"{BASE}/perf/strategy/l2/{l2_id}", headers=auth_headers))
    _data(test_client.delete(f"{BASE}/perf/strategy/l1/{l1_id}", headers=auth_headers))
    _data(
        test_client.delete(f"{BASE}/perf/strategy/{strategy_id}", headers=auth_headers)
    )

    tree = _data(test_client.get(f"{BASE}/perf/strategy/tree", headers=auth_headers))
    assert all(item["id"] != strategy_id for item in tree)


def test_tracking_page_paginates_and_batch_save_is_idempotent(
    test_client, auth_headers
):
    dept_id = _create_dept(test_client, auth_headers, _unique("回归部门"))
    # 当前考核年度可写；历史年度已被「归档只读」守卫拦截，这里覆盖的是分页与幂等保存
    year = datetime.now(UTC).year
    strategy_id, l1_id, l2_id = _create_strategy_chain(
        test_client, auth_headers, dept_id, year=year
    )
    period = f"{year}年度"
    item = {
        "strategy_l1_id": l1_id,
        "period": period,
        "quarter": "q1",
        "quarterly_target": "目标",
        "quarterly_actual": "达成",
        "progress_grade": "steady_progress",
        "progress_percent": 60,
        "risk_status": "normal",
        "dept_id": dept_id,
    }
    try:
        saved = _data(
            test_client.post(
                f"{BASE}/perf/strategy/tracking/save",
                json={"items": [item]},
                headers=auth_headers,
            )
        )
        assert saved["saved_count"] == 1
        # 重复保存同一键 → 更新而不是新增
        _data(
            test_client.post(
                f"{BASE}/perf/strategy/tracking/save",
                json={"items": [item]},
                headers=auth_headers,
            )
        )

        page = _data(
            test_client.get(
                f"{BASE}/perf/strategy/tracking?period={period}&quarter=q1&dept_id={dept_id}&page_no=1&page_size=1",
                headers=auth_headers,
            )
        )
        assert page["total"] == 1
        assert len(page["items"]) == 1
        row = page["items"][0]
        assert row["recorded"] is True
        assert row["quarterly_actual"] == "达成"

        dup = test_client.post(
            f"{BASE}/perf/strategy/tracking/save",
            json={"items": [item, item]},
            headers=auth_headers,
        )
        assert dup.status_code == 422
    finally:
        # 2025 年数据不会抢占默认周期（默认取最新年度）；用例结束仍软删，避免污染同文件其它用例
        test_client.delete(f"{BASE}/perf/strategy/l2/{l2_id}", headers=auth_headers)
        test_client.delete(f"{BASE}/perf/strategy/l1/{l1_id}", headers=auth_headers)
        test_client.delete(f"{BASE}/perf/strategy/{strategy_id}", headers=auth_headers)
