"""指标收录审批流程迁移：发布新版本、启用定义并收回协同人员提交权限。"""

import json
from importlib import import_module

import sqlalchemy as sa

import app.api.v1.routers  # noqa: F401
from app.core.base_model import MappedBase
from app.modules.perf.approval.model import WorkflowDefinitionModel, WorkflowVersionModel
from app.modules.system.menu.model import MenuModel
from app.modules.system.role.model import RoleMenusModel, RoleModel
from app.modules.system.user.model import UserModel

migration = import_module("app.alembic.versions.2026_12_27_1300_index_inclusion_workflow")
definition = WorkflowDefinitionModel.__table__
version = WorkflowVersionModel.__table__
user = UserModel.__table__
role = RoleModel.__table__
link = RoleMenusModel.__table__
menu = MenuModel.__table__


def test_inclusion_flow_migration_publishes_and_revokes(monkeypatch):
    engine = sa.create_engine("sqlite://")
    MappedBase.metadata.create_all(engine)
    with engine.begin() as db:
        monkeypatch.setattr(migration.op, "get_bind", lambda: db)
        db.execute(
            definition.insert(),
            [{"id": 1, "code": "index_inclusion", "name": "待确认指标收录审批", "biz_type": "index_change", "status": "disabled"}],
        )
        db.execute(
            version.insert(),
            [
                {
                    "id": 1,
                    "definition_id": 1,
                    "version_no": 1,
                    "status": "published",
                    "version_slot": "published",
                    "schema_version": "1.0",
                    "definition_json": {"nodes": [{"key": "start", "type": "START", "name": "开始"}]},
                }
            ],
        )
        db.execute(
            user.insert(),
            [
                {"id": 75, "username": "1687", "name": "高莉雯", "password": "x", "status": 0},
                {"id": 16, "username": "959", "name": "孔令琨", "password": "x", "status": 0},
            ],
        )
        db.execute(role.insert(), [{"id": 9, "code": "index_collab", "name": "指标协同管理人员"}])
        db.execute(
            menu.insert(),
            [
                {"id": 31, "name": "提交收录", "type": 3, "permission": "module_perf:index:submit"},
                {"id": 32, "name": "查看", "type": 3, "permission": "module_perf:index:query"},
            ],
        )
        db.execute(link.insert(), [{"role_id": 9, "menu_id": 31}, {"role_id": 9, "menu_id": 32}])

        migration.upgrade()
        migration.upgrade()

        rows = db.execute(sa.select(version.c.status, version.c.version_slot, version.c.definition_json).where(version.c.definition_id == 1).order_by(version.c.version_no)).all()
        assert [(row.status, row.version_slot) for row in rows] == [
            ("archived", None),
            ("published", "published"),
        ]
        document = rows[1].definition_json
        if isinstance(document, str):
            document = json.loads(document)
        nodes = {node["key"]: node for node in document["nodes"]}
        assert set(nodes) == {"start", "inclusion_review", "cc_kong", "end"}
        assert nodes["inclusion_review"]["handler"]["user_ids"] == [75, 16]
        assert nodes["inclusion_review"]["approve_mode"] == "ANY"
        assert nodes["inclusion_review"]["reject_to"] == "start"
        assert nodes["cc_kong"]["handler"]["user_ids"] == [16]
        assert db.scalar(sa.select(definition.c.status).where(definition.c.id == 1)) == "enabled"
        assert set(db.scalars(sa.select(link.c.menu_id).where(link.c.role_id == 9))) == {32}
