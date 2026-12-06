"""按业务定稿的指标审批流程初始化四个场景的流程定义（幂等）。

业务口径（2026-12-06 审批流专项确认）：
- 新增：指标协同/被考核人发起 → 总裁办运营审批；总裁办运营自己发起 → 高管委（EMT/COO/CEO）或签审批；
  抄送孔令琨。
- 变更/废弃：指标创建人审批 → 总裁办运营审批；总裁办运营自己发起 → 高管委或签审批；
  协同发起抄送孔令琨，运营发起抄送指标创建人。
- 收录：总裁办运营单级审批（沿用设计文档 3.2.2）。
- 审批节点开启重复身份跳过：本轮已审批人不会再次成为审批人；若节点只解析到发起人本人，
  保留本人显式审批并留痕，不静默跳过。

只创建不存在的定义，已存在的一律跳过，不覆盖设计器里的人工调整。

用法：
    cd backend && uv run python -m scripts.seed_index_workflows --dry-run
    cd backend && uv run python -m scripts.seed_index_workflows --apply
    # 目标库默认取 env/.env.dev；T42 或隔离库用 --target-url 覆盖
"""

from __future__ import annotations

import argparse
import asyncio
import os
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.perf.approval.model import WorkflowDefinitionModel, WorkflowVersionModel
from app.modules.perf.approval.workflow_schema import WorkflowDefinitionDocument
from app.modules.perf.approval.workflow_service import WorkflowDefinitionService
from app.modules.perf.approval.workflow_validation import validate_definition
from app.modules.perf.index.constants import (
    INDEX_BIZ_TYPE,
    WORKFLOW_SCENE_CREATE,
    WORKFLOW_SCENE_DELETE,
    WORKFLOW_SCENE_INCLUSION,
    WORKFLOW_SCENE_UPDATE,
)
from app.modules.system.dept.model import DeptModel  # noqa: F401  UserModel 关系映射依赖
from app.modules.system.menu.model import MenuModel  # noqa: F401  RoleModel 关系映射依赖
from app.modules.system.position.model import PositionModel  # noqa: F401  UserModel 关系映射依赖
from app.modules.system.role.model import RoleModel  # noqa: F401  DeptModel 关系映射依赖
from app.modules.system.user.model import UserModel, UserRolesModel

# 高管委：运营自己发起时的或签审批人。分管 EMT 属于按部门/周期解析的职责，
# 引擎不允许按角色全员解析，因此这里按当前角色持有人生成用户清单。
EXECUTIVE_ROLES = ["emt", "coo", "ceo"]
CC_NAME = "孔令琨"  # 新增/变更的固定抄送人
OPS_ROLE = "president_office_ops"
PUBLISHER_NAME = "系统初始化"

SCENE_NAMES = {
    WORKFLOW_SCENE_CREATE: "指标新增审批",
    WORKFLOW_SCENE_UPDATE: "指标变更审批",
    WORKFLOW_SCENE_DELETE: "指标废弃审批",
    WORKFLOW_SCENE_INCLUSION: "待确认指标收录审批",
}


def _node(key: str, node_type: str, name: str, **kwargs: object) -> dict:
    return {"key": key, "type": node_type, "name": name, **kwargs}


def _edge(key: str, source: str, target: str, **kwargs: object) -> dict:
    return {"key": key, "source": source, "target": target, **kwargs}


def _approval(key: str, name: str, handler: dict, *, mode: str = "ANY") -> dict:
    return _node(
        key,
        "APPROVAL",
        name,
        handler=handler,
        approve_mode=mode,
        skip_duplicate=True,
        reject_to="start",
        operations=["approve", "reject"],
    )


def _cc(key: str, name: str, handler: dict) -> dict:
    return _node(key, "CC", name, handler=handler, operations=["cc"])


def _ops_branch(designated: dict, normal: dict) -> list[dict]:
    """发起人是总裁办运营时走指定人员审批，否则走常规路径。"""
    return [
        _edge(
            "branch_designated",
            "branch",
            designated["key"],
            condition={
                "logic": "all",
                "conditions": [{"field": "context.initiator_role", "op": "eq", "value": OPS_ROLE}],
            },
            priority=10,
        ),
        _edge("branch_normal", "branch", normal["key"], is_default=True, priority=999),
    ]


def build_documents(cc_id: int, executive_ids: list[int]) -> dict[str, WorkflowDefinitionDocument]:
    """四个场景的流程文档；高管委按用户清单或签，抄送人固定孔令琨。

    指标申请在进入流程前已经提交，定义里不再放 FILL 节点，开始后直接进入审批。
    """
    if not executive_ids:
        raise SystemExit("高管委审批人清单为空：目标库需要 EMT/COO/CEO 角色持有人")
    start = _node("start", "START", "开始")
    branch = _node("branch", "CONDITION", "发起身份判断")
    end = _node("end", "END", "结束")
    designated = _approval("designated_review", "高管委审批", {"mode": "USER", "user_ids": executive_ids})
    ops_review = _approval("ops_review", "总裁办运营审批", {"mode": "ROLE", "role_codes": [OPS_ROLE]})

    cc_kong = _cc("cc_kong", f"抄送{CC_NAME}", {"mode": "USER", "user_ids": [cc_id]})
    create_doc = WorkflowDefinitionDocument.model_validate(
        {
            "nodes": [start, branch, designated, ops_review, cc_kong, end],
            "edges": [
                _edge("e1", "start", "branch"),
                *_ops_branch(designated, ops_review),
                _edge("e5", "ops_review", "cc_kong"),
                _edge("e6", "designated_review", "cc_kong"),
                _edge("e7", "cc_kong", "end"),
            ],
        }
    )

    creator_review = _approval("creator_review", "指标创建人审批", {"mode": "BIZ_CREATOR"})
    cc_creator = _cc("cc_creator", "抄送指标创建人", {"mode": "BIZ_CREATOR"})
    change_doc = WorkflowDefinitionDocument.model_validate(
        {
            "nodes": [start, branch, creator_review, ops_review, designated, cc_kong, cc_creator, end],
            "edges": [
                _edge("e1", "start", "branch"),
                *_ops_branch(designated, creator_review),
                _edge("e5", "creator_review", "ops_review"),
                _edge("e6", "ops_review", "cc_kong"),
                _edge("e7", "designated_review", "cc_creator"),
                _edge("e8", "cc_kong", "end"),
                _edge("e9", "cc_creator", "end"),
            ],
        }
    )

    inclusion_doc = WorkflowDefinitionDocument.model_validate(
        {
            "nodes": [start, ops_review, end],
            "edges": [
                _edge("e1", "start", "ops_review"),
                _edge("e3", "ops_review", "end"),
            ],
        }
    )

    return {
        WORKFLOW_SCENE_CREATE: create_doc,
        WORKFLOW_SCENE_UPDATE: change_doc,
        WORKFLOW_SCENE_DELETE: change_doc,
        WORKFLOW_SCENE_INCLUSION: inclusion_doc,
    }


def _resolve_user(session: Session, name: str) -> int:
    ids = (
        session.execute(
            select(UserModel.id).where(
                UserModel.name == name,
                UserModel.status == 0,
                UserModel.is_deleted.is_(False),
            )
        )
        .scalars()
        .all()
    )
    if len(ids) != 1:
        raise SystemExit(f"目标库需要唯一启用账号「{name}」，当前找到 {len(ids)} 个")
    return int(ids[0])


def _resolve_executives(session: Session) -> list[int]:
    """EMT/COO/CEO 角色持有人的去重清单，按用户 id 排序。"""
    rows = (
        session.execute(
            select(UserModel.id)
            .join(UserRolesModel, UserRolesModel.user_id == UserModel.id)
            .join(RoleModel, RoleModel.id == UserRolesModel.role_id)
            .where(
                RoleModel.code.in_(EXECUTIVE_ROLES),
                RoleModel.status == 0,
                RoleModel.is_deleted.is_(False),
                UserModel.status == 0,
                UserModel.is_deleted.is_(False),
            )
            .distinct()
            .order_by(UserModel.id)
        )
        .scalars()
        .all()
    )
    if not rows:
        raise SystemExit("目标库需要 EMT/COO/CEO 角色持有人作为高管委审批人")
    return [int(item) for item in rows]


def _validate(document: WorkflowDefinitionDocument) -> None:
    result = validate_definition(document)
    if not result.publishable:
        issues = "；".join(issue.message for issue in result.issues)
        raise SystemExit(f"流程定义校验未通过：{issues}")


def seed_sync(session: Session, apply: bool) -> tuple[int, int]:
    cc_id = _resolve_user(session, CC_NAME)
    documents = build_documents(cc_id, _resolve_executives(session))
    created = skipped = 0
    for scene, document in documents.items():
        _validate(document)
        code = f"index_{scene}"
        existing = session.scalar(
            select(WorkflowDefinitionModel).where(
                WorkflowDefinitionModel.code == code,
                WorkflowDefinitionModel.is_deleted.is_(False),
            )
        )
        if existing is not None:
            print(f"  {code}：已存在，跳过")
            skipped += 1
            continue
        if not apply:
            print(f"  {code}：将新建并发布 V1（{len(document.nodes)} 个节点）")
            created += 1
            continue

        definition = WorkflowDefinitionModel(
            code=code,
            name=SCENE_NAMES[scene],
            biz_type=INDEX_BIZ_TYPE,
            description="按业务定稿的指标审批流程初始化",
            status="enabled",
        )
        session.add(definition)
        session.flush()
        result = validate_definition(document)
        payload = document.model_dump(mode="json")
        session.add(
            WorkflowVersionModel(
                definition_id=definition.id,
                version_no=1,
                status="published",
                version_slot="published",
                schema_version=document.schema_version,
                definition_json=payload,
                checksum=WorkflowDefinitionService._checksum(payload),
                validation_result=result.model_dump(mode="json"),
                remark="业务定稿初始化",
                published_at=datetime.now(UTC),
                published_name=PUBLISHER_NAME,
            )
        )
        print(f"  {code}：已新建并发布 V1")
        created += 1
    return created, skipped


async def run(apply: bool, target_url: str | None = None) -> int:
    from app.config.setting import settings
    from app.core.database import async_db_session, create_async_engine_and_session

    engine, session_factory = create_async_engine_and_session(target_url) if target_url else (None, async_db_session)
    print(f"目标库：{target_url or f'{settings.DATABASE_HOST}:{settings.DATABASE_PORT}/{settings.DATABASE_NAME}'}")
    print(f"模式：{'--apply（写库）' if apply else '--dry-run（只校验，不写库）'}")
    try:
        async with session_factory() as session:
            created, skipped = await session.run_sync(seed_sync, apply)
            if apply:
                await session.commit()
            else:
                await session.rollback()
    finally:
        if engine is not None:
            await engine.dispose()
    print(f"\n新建 {created} 个，跳过 {skipped} 个")
    if not apply:
        print("校验：dry-run 未写库；加 --apply 生效")
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="初始化指标审批四个场景的流程定义，默认 --dry-run")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="只校验不写库（默认）")
    mode.add_argument("--apply", action="store_true", help="写入目标库")
    parser.add_argument(
        "--target-url",
        default=os.getenv("PERFFAST_TARGET_URL"),
        help="目标库 SQLAlchemy 异步连接串；缺省用 app.config.settings（env/.env.dev）",
    )
    args = parser.parse_args()
    raise SystemExit(asyncio.run(run(apply=args.apply, target_url=args.target_url)))


if __name__ == "__main__":
    main()
