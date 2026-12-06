from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.base_schema import AuthSchema
from app.core.exceptions import CustomException
from app.modules.perf.org.model import FeishuDeptModel
from app.utils.common_util import traversal_to_tree

from .feishu_schema import (
    FeishuDeptSyncItemSchema,
    FeishuDeptTreeOutSchema,
    FeishuSyncResultSchema,
    FeishuSyncStatusSchema,
)


class FeishuDeptService:
    """飞书通讯录部门镜像服务（只读镜像，不覆盖 `sys_dept` / `biz_dept_profile`）。

    当前没有可用的飞书凭证，同步接口改为接收部门数组并全量 upsert，
    以 `open_department_id` 为幂等键，写入本次 `sync_batch` 批次号。
    """

    def __init__(self, auth: AuthSchema, db: AsyncSession) -> None:
        self.auth = auth
        self.db = db

    async def tree(self) -> list[dict[str, Any]]:
        """查询飞书全公司部门树，按 `parent_open_department_id` 组装"""
        depts = (
            await self.db.scalars(
                select(FeishuDeptModel)
                .where(FeishuDeptModel.is_deleted == False)  # noqa: E712
                .order_by(FeishuDeptModel.dept_level.asc(), FeishuDeptModel.name.asc(), FeishuDeptModel.id.asc())
            )
        ).all()

        # 树工具按整型 id/parent_id 组装，这里先把 open_department_id 映射为主键
        id_map = {dept.open_department_id: dept.id for dept in depts}
        nodes = []
        for dept in depts:
            node = FeishuDeptTreeOutSchema.model_validate(dept).model_dump()
            node["parent_id"] = id_map.get(dept.parent_open_department_id) if dept.parent_open_department_id else None
            nodes.append(node)
        return traversal_to_tree(nodes)

    async def sync(self, items: list[FeishuDeptSyncItemSchema]) -> FeishuSyncResultSchema:
        """全量 upsert 飞书部门镜像。

        幂等：以 `open_department_id` 为唯一键，存在则更新、不存在则新增；
        同一批次内重复的 `open_department_id` 以最后一条为准。
        """
        if not items:
            raise CustomException(msg="同步失败，部门数据不能为空")

        item_map = {item.open_department_id: item for item in items}
        sync_batch = f"sync_{int(datetime.now(UTC).timestamp() * 1000)}"
        user_id = self.auth.user.id

        # 含软删除行一起查询：唯一约束不区分软删除，命中后复用同一行并恢复
        existing_rows = (await self.db.scalars(select(FeishuDeptModel).where(FeishuDeptModel.open_department_id.in_(list(item_map))))).all()
        existing_map = {row.open_department_id: row for row in existing_rows}

        created = 0
        updated = 0
        for open_department_id, item in item_map.items():
            # 入参不提供成员数时写 0 但标记未同步；显式 0 视为真实 0 人。
            payload = item.model_dump(exclude={"member_count"})
            payload["member_count"] = item.member_count or 0
            payload["member_count_synced"] = item.member_count is not None
            row = existing_map.get(open_department_id)
            if row is None:
                self.db.add(FeishuDeptModel(**payload, sync_batch=sync_batch, created_id=user_id, updated_id=user_id))
                created += 1
                continue

            for field, value in payload.items():
                setattr(row, field, value)
            row.sync_batch = sync_batch
            row.is_deleted = False
            row.deleted_time = None
            row.deleted_id = None
            row.updated_id = user_id
            updated += 1

        await self.db.flush()
        return FeishuSyncResultSchema(sync_batch=sync_batch, total=len(item_map), created=created, updated=updated)

    async def sync_status(self) -> FeishuSyncStatusSchema:
        """查询最近一次同步批次"""
        latest = (
            await self.db.scalars(select(FeishuDeptModel).where(FeishuDeptModel.sync_batch.isnot(None)).order_by(FeishuDeptModel.updated_time.desc(), FeishuDeptModel.id.desc()).limit(1))
        ).first()
        if latest is None:
            return FeishuSyncStatusSchema()

        dept_count = (
            await self.db.scalar(
                select(func.count(FeishuDeptModel.id)).where(
                    FeishuDeptModel.sync_batch == latest.sync_batch,
                    FeishuDeptModel.is_deleted == False,  # noqa: E712
                )
            )
            or 0
        )
        member_synced_count = (
            await self.db.scalar(
                select(func.count(FeishuDeptModel.id)).where(
                    FeishuDeptModel.sync_batch == latest.sync_batch,
                    FeishuDeptModel.is_deleted == False,  # noqa: E712
                    FeishuDeptModel.member_count_synced.is_(True),
                )
            )
            or 0
        )
        return FeishuSyncStatusSchema(
            sync_batch=latest.sync_batch,
            last_sync_time=latest.updated_time,
            dept_count=dept_count,
            member_synced_count=member_synced_count,
            member_missing_count=max(dept_count - member_synced_count, 0),
        )
