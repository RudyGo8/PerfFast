"""飞书部门镜像：成员数“真实 0”与“未同步”必须可区分。"""

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.base_model import MappedBase
from app.core.base_schema import AuthSchema, CoreUserSchema
from app.core.exceptions import CustomException
from app.modules.perf.org.feishu_schema import FeishuDeptSyncItemSchema
from app.modules.perf.org.feishu_service import FeishuDeptService


async def test_member_count_zero_and_unsynced_are_distinct():
    engine = create_async_engine("sqlite+aiosqlite://")
    try:
        async with engine.begin() as conn:
            await conn.run_sync(MappedBase.metadata.create_all)
        async with async_sessionmaker(engine, expire_on_commit=False)() as db:
            auth = AuthSchema(user=CoreUserSchema(id=1, is_superuser=True))
            service = FeishuDeptService(auth, db)

            with pytest.raises(CustomException, match="部门数据不能为空"):
                await service.sync(items=[])

            result = await service.sync(
                items=[
                    FeishuDeptSyncItemSchema(open_department_id="od_root", name="总部"),
                    FeishuDeptSyncItemSchema(
                        open_department_id="od_child",
                        name="制造中心",
                        parent_open_department_id="od_root",
                        member_count=0,
                    ),
                ]
            )
            assert result.total == 2

            tree = await service.tree()
            nodes = {node["open_department_id"]: node for node in tree[0]["children"]}
            root = tree[0]
            assert root["member_count_synced"] is False
            assert nodes["od_child"]["member_count_synced"] is True
            assert nodes["od_child"]["member_count"] == 0

            status = await service.sync_status()
            assert status.dept_count == 2
            assert status.member_synced_count == 1
            assert status.member_missing_count == 1
            await db.commit()
    finally:
        await engine.dispose()
