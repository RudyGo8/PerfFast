"""指标收录审批流程更新：总裁办运营发起 → 高莉雯、孔令琨或签 → 抄送孔令琨。

同时收回指标协同管理人员（index_collab）的收录发起权限 `module_perf:index:submit`。
按用户名解析审批人/抄送人账号（1687 高莉雯、959 孔令琨），缺失时跳过流程发布；
已发布版本归档，新增版本并启用定义（已是最新流程时保持幂等）。
"""

import hashlib
import json
from datetime import UTC, datetime
from uuid import uuid4

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql
from sqlalchemy.sql import func

revision = "20261227_index_inclusion_flow"
down_revision = "20261227_strategy_export_perm"
branch_labels = None
depends_on = None

DEFINITION_CODE = "index_inclusion"
APPROVER_USERNAME, APPROVER_NAME = "1687", "高莉雯"
CC_USERNAME, CC_NAME = "959", "孔令琨"
SUBMIT_PERMISSION = "module_perf:index:submit"
REVOKE_ROLE_CODE = "index_collab"
REMARK = "指标收录审批流程更新：总裁办运营发起 → 高莉雯、孔令琨或签 → 抄送孔令琨"
JSON_TYPE = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")

definition = sa.table(
    "biz_workflow_definition",
    sa.column("id", sa.Integer),
    sa.column("code", sa.String()),
    sa.column("status", sa.String()),
    sa.column("is_deleted", sa.Boolean()),
    sa.column("updated_time", sa.DateTime(timezone=True)),
)
version = sa.table(
    "biz_workflow_version",
    sa.column("id", sa.Integer),
    sa.column("definition_id", sa.Integer),
    sa.column("version_no", sa.Integer),
    sa.column("status", sa.String()),
    sa.column("version_slot", sa.String()),
    sa.column("schema_version", sa.String()),
    sa.column("definition_json", JSON_TYPE),
    sa.column("checksum", sa.String()),
    sa.column("validation_result", JSON_TYPE),
    sa.column("remark", sa.String()),
    sa.column("published_at", sa.DateTime(timezone=True)),
    sa.column("published_id", sa.Integer),
    sa.column("published_name", sa.String()),
    sa.column("layout_json", JSON_TYPE),
    sa.column("uuid", sa.String()),
    sa.column("is_deleted", sa.Boolean()),
    sa.column("created_time", sa.DateTime(timezone=True)),
    sa.column("updated_time", sa.DateTime(timezone=True)),
)
user = sa.table(
    "sys_user",
    sa.column("id", sa.Integer),
    sa.column("username", sa.String()),
    sa.column("name", sa.String()),
    sa.column("status", sa.Integer),
    sa.column("is_deleted", sa.Boolean()),
)
role = sa.table(
    "sys_role",
    sa.column("id", sa.Integer),
    sa.column("code", sa.String()),
    sa.column("is_deleted", sa.Boolean()),
)
link = sa.table("sys_role_menus", sa.column("role_id", sa.Integer), sa.column("menu_id", sa.Integer))
menu = sa.table(
    "sys_menu",
    sa.column("id", sa.Integer),
    sa.column("permission", sa.String()),
    sa.column("is_deleted", sa.Boolean()),
)


def _document(approver_id: int, cc_id: int) -> dict:
    return {
        "schema_version": "1.0",
        "variables": [],
        "nodes": [
            {
                "key": "start",
                "type": "START",
                "name": "开始",
                "description": None,
                "handler": None,
                "approve_mode": None,
                "reject_to": None,
                "skip_duplicate": False,
                "operations": [],
                "fields": [],
                "config": {},
            },
            {
                "key": "inclusion_review",
                "type": "APPROVAL",
                "name": "指标收录审批",
                "description": None,
                "handler": {
                    "mode": "USER",
                    "user_ids": [approver_id, cc_id],
                    "role_codes": [],
                    "relation": None,
                },
                "approve_mode": "ANY",
                "reject_to": "start",
                "skip_duplicate": True,
                "operations": ["approve", "reject"],
                "fields": [],
                "config": {},
            },
            {
                "key": "cc_kong",
                "type": "CC",
                "name": f"抄送{CC_NAME}",
                "description": None,
                "handler": {
                    "mode": "USER",
                    "user_ids": [cc_id],
                    "role_codes": [],
                    "relation": None,
                },
                "approve_mode": None,
                "reject_to": None,
                "skip_duplicate": False,
                "operations": ["cc"],
                "fields": [],
                "config": {},
            },
            {
                "key": "end",
                "type": "END",
                "name": "结束",
                "description": None,
                "handler": None,
                "approve_mode": None,
                "reject_to": None,
                "skip_duplicate": False,
                "operations": [],
                "fields": [],
                "config": {},
            },
        ],
        "edges": [
            {
                "key": "e1",
                "source": "start",
                "target": "inclusion_review",
                "condition": None,
                "is_default": False,
                "label": None,
                "priority": 0,
            },
            {
                "key": "e2",
                "source": "inclusion_review",
                "target": "cc_kong",
                "condition": None,
                "is_default": False,
                "label": None,
                "priority": 0,
            },
            {
                "key": "e3",
                "source": "cc_kong",
                "target": "end",
                "condition": None,
                "is_default": False,
                "label": None,
                "priority": 0,
            },
        ],
        "settings": {"resubmit_policy": "allow", "max_rounds": None},
    }


def _checksum(document: dict) -> str:
    canonical = json.dumps(document, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _active_user_id(bind, username: str, name: str) -> int | None:
    ids = (
        bind.execute(
            sa.select(user.c.id).where(
                user.c.username == username,
                user.c.name == name,
                user.c.status == 0,
                user.c.is_deleted.is_(False),
            )
        )
        .scalars()
        .all()
    )
    return ids[0] if len(ids) == 1 else None


def _publish_inclusion_flow(bind) -> None:
    definition_id = bind.execute(sa.select(definition.c.id).where(definition.c.code == DEFINITION_CODE, definition.c.is_deleted.is_(False))).scalar()
    if definition_id is None:
        return
    approver_id = _active_user_id(bind, APPROVER_USERNAME, APPROVER_NAME)
    cc_id = _active_user_id(bind, CC_USERNAME, CC_NAME)
    if approver_id is None or cc_id is None:
        return
    document = _document(approver_id, cc_id)
    checksum = _checksum(document)
    now = datetime.now(UTC)
    published = bind.execute(
        sa.select(version.c.id, version.c.definition_json).where(
            version.c.definition_id == definition_id,
            version.c.status == "published",
            version.c.is_deleted.is_(False),
        )
    ).all()
    if any(_checksum(row.definition_json) == checksum for row in published):
        return
    bind.execute(
        version.update()
        .where(
            version.c.definition_id == definition_id,
            version.c.status == "published",
            version.c.is_deleted.is_(False),
        )
        .values(status="archived", version_slot=None, updated_time=now)
    )
    latest = bind.execute(
        sa.select(func.max(version.c.version_no)).where(
            version.c.definition_id == definition_id,
            version.c.is_deleted.is_(False),
        )
    ).scalar()
    bind.execute(
        version.insert().values(
            uuid=uuid4().hex,
            definition_id=definition_id,
            version_no=int(latest or 0) + 1,
            status="published",
            version_slot="published",
            schema_version="1.0",
            definition_json=document,
            checksum=checksum,
            validation_result={"errors": [], "warnings": []},
            remark=REMARK,
            published_at=now,
            published_id=None,
            published_name="系统初始化",
            layout_json=None,
            is_deleted=False,
            created_time=now,
            updated_time=now,
        )
    )
    bind.execute(definition.update().where(definition.c.id == definition_id).values(status="enabled", updated_time=now))


def _revoke_inclusion_submit(bind) -> None:
    role_id = bind.execute(sa.select(role.c.id).where(role.c.code == REVOKE_ROLE_CODE, role.c.is_deleted.is_(False))).scalar()
    menu_ids = bind.execute(sa.select(menu.c.id).where(menu.c.permission == SUBMIT_PERMISSION, menu.c.is_deleted.is_(False))).scalars().all()
    if role_id is None or not menu_ids:
        return
    bind.execute(link.delete().where(link.c.role_id == role_id, link.c.menu_id.in_(menu_ids)))


def upgrade() -> None:
    bind = op.get_bind()
    _publish_inclusion_flow(bind)
    _revoke_inclusion_submit(bind)


def downgrade() -> None:
    raise RuntimeError("指标收录流程与授权变更不可自动回滚，请从备份恢复并按旧流程重新发布")
