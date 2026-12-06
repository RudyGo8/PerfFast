"""公共工作流定义种子（幂等）。

设计器里的流程定义是数据而不是迁移：本脚本按 `code` 补建缺失的定义与已发布版本，
已存在且有已发布版本的流程**不做任何修改**，避免覆盖业务在设计器里的调整。

用法：
    cd backend && uv run python -m scripts.seed_workflow_definitions --dry-run
    cd backend && uv run python -m scripts.seed_workflow_definitions --apply
"""

import argparse
import asyncio

from sqlalchemy import select

from app.core.database import async_db_session
from app.modules.perf.approval.model import WorkflowDefinitionModel, WorkflowVersionModel
from app.modules.perf.approval.workflow_constants import (
    APPROVE_ANY,
    HANDLER_PERIOD_ROLE,
    HANDLER_ROLE,
    NODE_APPROVAL,
    NODE_END,
    NODE_START,
)
from app.modules.perf.approval.workflow_schema import WorkflowDefinitionDocument
from app.modules.perf.approval.workflow_validation import validate_definition
from app.modules.perf.constants import ROLE_EMT, ROLE_PRESIDENT_OFFICE_OPS
from app.modules.system.dept.model import DeptModel  # noqa: F401  ORM 关系解析依赖
from app.modules.system.menu.model import MenuModel  # noqa: F401  ORM 关系解析依赖
from app.modules.system.position.model import PositionModel  # noqa: F401  ORM 关系解析依赖
from app.modules.system.role.model import RoleModel  # noqa: F401  ORM 关系解析依赖
from app.modules.system.user.model import UserModel, UserRolesModel  # noqa: F401  ORM 关系解析依赖


def _node(key: str, name: str, node_type: str, **kwargs) -> dict:
    base = {
        "key": key,
        "name": name,
        "type": node_type,
        "config": {},
        "fields": [],
        "handler": None,
        "reject_to": None,
        "operations": [],
        "description": None,
        "approve_mode": None,
        "skip_duplicate": False,
    }
    base.update(kwargs)
    return base


def _edge(key: str, source: str, target: str) -> dict:
    return {
        "key": key,
        "label": None,
        "source": source,
        "target": target,
        "priority": 0,
        "condition": None,
        "is_default": False,
    }


def _handler(mode: str, role: str) -> dict:
    return {"mode": mode, "relation": None, "user_ids": [], "role_codes": [role]}


def review_initial_document() -> dict:
    """图 3.1.2：总裁办运营初审 → EMT 校准；驳回回到发起人重新自评。"""
    return {
        "schema_version": "1.0",
        "variables": [],
        "nodes": [
            _node("start", "发起初审", NODE_START),
            _node(
                "ops_initial_review",
                "总裁办运营初审",
                NODE_APPROVAL,
                handler=_handler(HANDLER_ROLE, ROLE_PRESIDENT_OFFICE_OPS),
                reject_to="start",
                operations=["approve", "reject"],
                approve_mode=APPROVE_ANY,
            ),
            _node(
                "emt_calibration",
                "EMT校准",
                NODE_APPROVAL,
                handler=_handler(HANDLER_PERIOD_ROLE, ROLE_EMT),
                reject_to="start",
                operations=["approve", "reject"],
                approve_mode=APPROVE_ANY,
            ),
            _node("end", "结束", NODE_END),
        ],
        "edges": [
            _edge("e_start_ops", "start", "ops_initial_review"),
            _edge("e_ops_emt", "ops_initial_review", "emt_calibration"),
            _edge("e_emt_end", "emt_calibration", "end"),
        ],
        "settings": {"resubmit_policy": "allow"},
    }


DEFINITIONS = [
    {
        "code": "review_initial",
        "name": "指标自评初审与校准",
        "biz_type": "initial_review",
        "description": "图 3.1.2：乙方提交自评 → 总裁办运营初审 → EMT 校准（COO 见 3.1.3 汇总流程）",
        "document": review_initial_document,
    }
]


async def seed(apply: bool) -> None:
    async with async_db_session() as db:
        for spec in DEFINITIONS:
            document = WorkflowDefinitionDocument.model_validate(spec["document"]())
            result = validate_definition(document)
            if not result.publishable:
                raise SystemExit(f"{spec['code']} 定义校验未通过：{result.issues}")
            definition = (
                await db.execute(
                    select(WorkflowDefinitionModel).where(
                        WorkflowDefinitionModel.code == spec["code"],
                        WorkflowDefinitionModel.is_deleted.is_(False),
                    )
                )
            ).scalars().first()
            if definition is not None:
                published = (
                    await db.execute(
                        select(WorkflowVersionModel).where(
                            WorkflowVersionModel.definition_id == definition.id,
                            WorkflowVersionModel.status == "published",
                            WorkflowVersionModel.is_deleted.is_(False),
                        )
                    )
                ).scalars().first()
                if published is not None:
                    print(f"[skip] {spec['code']} 已有已发布版本 v{published.version_no}")
                    continue
                if not apply:
                    print(f"[dry-run] 为 {spec['code']} 补建 v1 已发布版本")
                    continue
                version_no = 1
            else:
                if not apply:
                    print(f"[dry-run] 新建定义 {spec['code']}（含 v1 已发布版本）")
                    continue
                definition = WorkflowDefinitionModel(
                    code=spec["code"],
                    name=spec["name"],
                    biz_type=spec["biz_type"],
                    description=spec["description"],
                    status="enabled",
                )
                db.add(definition)
                await db.flush()
                version_no = 1

            db.add(
                WorkflowVersionModel(
                    definition_id=definition.id,
                    version_no=version_no,
                    status="published",
                    version_slot="published",
                    schema_version=document.schema_version,
                    definition_json=document.model_dump(mode="json"),
                    remark="种子定义",
                )
            )
            print(f"[apply] {spec['code']} v{version_no} 已发布")
        if apply:
            await db.commit()
        else:
            await db.rollback()


def main() -> None:
    parser = argparse.ArgumentParser(description="公共工作流定义种子（幂等）")
    parser.add_argument("--apply", action="store_true", help="写库；缺省只打印将要做的事")
    args = parser.parse_args()
    asyncio.run(seed(args.apply))


if __name__ == "__main__":
    main()
