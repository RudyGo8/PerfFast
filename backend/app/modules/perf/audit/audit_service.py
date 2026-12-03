"""业务审计 · 业务编排与写入侧入口。

写入侧唯一入口是 `record_audit_log`：其它业务模块（审批、数据需求…）在**同一事务**内调用，
审计行与业务变更一起提交/回滚，避免出现"改了数据却没留痕"。本层只 `flush` 不 `commit`
（事务边界在 HTTP 层的 `db_getter`）。
"""

import json
from typing import Any

from sqlalchemy import asc, desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import RET
from app.core.base_schema import AuthSchema, PageResultSchema
from app.core.exceptions import CustomException
from app.core.validator import to_local_datetime
from app.modules.perf.constants import ROLE_SYSTEM_ADMIN
from app.modules.perf.org.scope import get_user_role_codes
from app.utils.excel_util import ExcelUtil

from .audit_schema import AuditLogOutSchema, AuditLogQueryParam
from .model import AuditLogModel

# 导出上限：审计表按天增长，单次导出 2 万行足够覆盖审计抽样，避免一次拉全表
EXPORT_ROW_LIMIT = 20000


async def record_audit_log(
    db: AsyncSession,
    *,
    operator_id: int | None,
    operator_name: str,
    operation_module: str,
    operation_type: str,
    target_type: str | None = None,
    target_id: int | str | None = None,
    target_name: str | None = None,
    change_summary: str | None = None,
    before_data: dict[str, Any] | None = None,
    after_data: dict[str, Any] | None = None,
    result: str = "success",
    error_message: str | None = None,
    simulated_id: int | None = None,
    simulated_name: str | None = None,
) -> AuditLogModel:
    """写一条业务审计记录（供各业务模块调用，不提交事务）。

    参数:
    - operator_id / operator_name: 实际操作人；`operator_name` 存姓名快照，人员改名后历史记录不跟着变。
    - target_id: 业务主键；`int` 会转字符串，兼容旧数据的 UUID 字符串。
    - before_data / after_data: 行级快照（dict），不是请求体。
    - simulated_id / simulated_name: 管理员代行时的被模拟身份。

    返回:
    - AuditLogModel: 已 flush 的审计行（主键可用）。
    """
    log = AuditLogModel(
        operator_id=operator_id,
        operator_name=operator_name,
        operation_module=operation_module,
        operation_type=operation_type,
        target_type=target_type,
        target_id=None if target_id is None else str(target_id),
        target_name=target_name[:500] if target_name else None,
        change_summary=change_summary,
        before_data=before_data,
        after_data=after_data,
        result=result,
        error_message=error_message,
        simulated_id=simulated_id,
        simulated_name=simulated_name,
    )
    db.add(log)
    await db.flush()
    return log


class AuditLogService:
    """审计日志查询服务（只读；写入走 `record_audit_log`）。"""

    def __init__(self, auth: AuthSchema, db: AsyncSession) -> None:
        self.auth = auth
        self.db = db

    async def _assert_admin(self) -> None:
        if not self.auth.user.is_superuser and ROLE_SYSTEM_ADMIN not in await get_user_role_codes(self.auth, self.db):
            raise CustomException(msg="仅管理员身份可查询审计日志", code=RET.FORBIDDEN.code)

    async def page(
        self,
        page_no: int = 1,
        page_size: int = 10,
        search: AuditLogQueryParam | None = None,
        order_by: list[dict[str, str]] | None = None,
    ) -> PageResultSchema[AuditLogOutSchema]:
        """分页查询审计日志，默认按操作时间倒序。"""
        await self._assert_admin()
        stmt = self._base_stmt(search=search)

        total = await self.db.scalar(stmt.with_only_columns(func.count(AuditLogModel.id)).order_by(None)) or 0
        offset = (page_no - 1) * page_size
        rows = (await self.db.execute(stmt.order_by(*self._parse_order(order_by)).offset(offset).limit(page_size))).scalars().all()

        return PageResultSchema(
            page_no=page_no,
            page_size=page_size,
            total=total,
            has_next=offset + page_size < total,
            items=[AuditLogOutSchema.model_validate(row) for row in rows],
        )

    async def export_list(self, search: AuditLogQueryParam | None = None) -> bytes:
        """按当前筛选条件导出审计日志（xlsx，最多 `EXPORT_ROW_LIMIT` 行）。"""
        await self._assert_admin()
        stmt = self._base_stmt(search=search).order_by(*self._parse_order(None)).limit(EXPORT_ROW_LIMIT)
        rows = (await self.db.execute(stmt)).scalars().all()
        if not rows:
            raise CustomException(msg="当前条件下没有可导出的审计记录", code=RET.NOT_FOUND.code)

        mapping = {
            "operated_time": "操作时间",
            "operator_name": "操作人",
            "operation_module": "业务模块",
            "operation_type": "操作类型",
            "target_type": "对象类型",
            "target_id": "对象ID",
            "target_name": "对象名称",
            "change_summary": "变更摘要",
            "result": "结果",
            "error_message": "失败原因",
            "before_data": "变更前",
            "after_data": "变更后",
        }
        data: list[dict[str, Any]] = [
            {
                # 转成平台展示时区的 naive 时间（去掉微秒），与页面/其它导出文件的展示口径一致
                "operated_time": to_local_datetime(row.operated_time).replace(microsecond=0).replace(tzinfo=None),
                "operator_name": row.operator_name or "—",
                "operation_module": row.operation_module,
                "operation_type": row.operation_type,
                "target_type": row.target_type or "",
                "target_id": row.target_id or "",
                "target_name": row.target_name or "",
                "change_summary": row.change_summary or "",
                "result": "成功" if row.result == "success" else "失败",
                "error_message": row.error_message or "",
                "before_data": json.dumps(row.before_data, ensure_ascii=False) if row.before_data else "",
                "after_data": json.dumps(row.after_data, ensure_ascii=False) if row.after_data else "",
            }
            for row in rows
        ]
        return await ExcelUtil.aexport_list2excel(list_data=data, mapping_dict=mapping)

    # ── 内部方法 ──────────────────────────────────────────────────────

    def _base_stmt(self, search: AuditLogQueryParam | None) -> Any:
        """构造查询并套用筛选条件（审计日志不做逻辑删除过滤：只追加、不删除）。"""
        stmt = select(AuditLogModel)
        if search is None:
            return stmt

        if search.operation_module:
            stmt = stmt.where(AuditLogModel.operation_module == search.operation_module)
        if search.operation_type:
            stmt = stmt.where(AuditLogModel.operation_type == search.operation_type)
        if search.operator_id is not None:
            stmt = stmt.where(AuditLogModel.operator_id == search.operator_id)
        if search.operator_name:
            stmt = stmt.where(AuditLogModel.operator_name.like(f"%{search.operator_name}%"))
        if search.target_type:
            stmt = stmt.where(AuditLogModel.target_type == search.target_type)
        if search.target_id:
            stmt = stmt.where(AuditLogModel.target_id == search.target_id)
        if search.result:
            stmt = stmt.where(AuditLogModel.result == search.result)
        if search.start_time is not None:
            stmt = stmt.where(AuditLogModel.operated_time >= search.start_time)
        if search.end_time is not None:
            stmt = stmt.where(AuditLogModel.operated_time <= search.end_time)
        return stmt

    @staticmethod
    def _parse_order(order_by: list[dict[str, str]] | None) -> list[Any]:
        """解析排序参数，仅接受本表列；兜底按操作时间 + 主键倒序（稳定分页）。"""
        columns: list[Any] = []
        for item in order_by or []:
            for field, direction in item.items():
                if field not in AuditLogModel.__table__.columns:
                    continue
                column = getattr(AuditLogModel, field)
                columns.append(desc(column) if str(direction).lower() == "desc" else asc(column))
        if not columns:
            return [AuditLogModel.operated_time.desc(), AuditLogModel.id.desc()]
        return [*columns, AuditLogModel.id.desc()]


__all__: list[str] = ["AuditLogService", "record_audit_log"]
