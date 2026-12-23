"""人员主数据数仓只读数据源。

职责边界：只负责从数仓读取原始人员/部门快照，不做身份匹配或业务写入。
`dw_cd_base_user_copy` 没有可靠的增量更新时间字段（`hired_date` 是入职时间），
因此同步按全量快照读取后在服务层做差异计算。
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol

from sqlalchemy import bindparam, text
from sqlalchemy.ext.asyncio import create_async_engine

from app.config.db_url import build_sqlalchemy_url
from app.config.setting import settings
from app.core.exceptions import CustomException

USER_TABLE = "dw_cd_base_user_copy"
DEPARTMENT_TABLE = "dw_cd_base_department_copy"


@dataclass(frozen=True)
class WarehouseUser:
    """数仓人员行（字符串原样保留，不转数字，避免丢失工号前导零）。"""

    user_id: str
    name: str
    job_number: str
    depart_id: str | None
    staff_status: str | None
    title: str | None = None


@dataclass(frozen=True)
class WarehouseDepartment:
    department_id: str
    name: str
    parent_id: str | None
    staff_status: str | None


class WarehouseSource(Protocol):
    async def fetch_users(self, employee_nos: list[str] | None = None) -> list[WarehouseUser]: ...

    async def fetch_departments(self) -> list[WarehouseDepartment]: ...


def _text_or_empty(value: object) -> str:
    return "" if value is None else str(value).strip()


def _optional_text(value: object) -> str | None:
    cleaned = _text_or_empty(value)
    return cleaned or None


class MySqlWarehouseSource:
    """数仓 MySQL 只读数据源，连接参数来自 USER_SYNC_DW_* 配置。"""

    def _engine(self):
        if not settings.USER_SYNC_DW_HOST or not settings.USER_SYNC_DW_DATABASE:
            raise CustomException(msg="数仓连接未配置（USER_SYNC_DW_*）")
        url = build_sqlalchemy_url(
            "mysql+aiomysql",
            username=settings.USER_SYNC_DW_USER,
            password=settings.USER_SYNC_DW_PASSWORD,
            host=settings.USER_SYNC_DW_HOST,
            port=settings.USER_SYNC_DW_PORT,
            database=settings.USER_SYNC_DW_DATABASE,
            query={"charset": "utf8mb4"},
        )
        try:
            return create_async_engine(url, pool_pre_ping=True, connect_args={"connect_timeout": 10})
        except ModuleNotFoundError:
            raise CustomException(msg="人员同步缺少 MySQL 驱动，请安装后端 mysql extra（uv sync --extra mysql）") from None

    async def fetch_users(self, employee_nos: list[str] | None = None) -> list[WarehouseUser]:
        sql = f"SELECT userid, name, job_number, depart_id, staff_status, title FROM {USER_TABLE}"
        params: dict[str, object] = {}
        if employee_nos is not None:
            if not employee_nos:
                return []
            sql += " WHERE job_number IN :jobs"
            stmt = text(sql).bindparams(bindparam("jobs", expanding=True))
            params["jobs"] = list(employee_nos)
        else:
            stmt = text(sql)
        engine = self._engine()
        try:
            async with engine.connect() as conn:
                rows = (await conn.execute(stmt, params)).mappings().all()
        finally:
            await engine.dispose()
        return [
            WarehouseUser(
                user_id=_text_or_empty(row["userid"]),
                name=_text_or_empty(row["name"]),
                job_number=_text_or_empty(row["job_number"]),
                depart_id=_optional_text(row["depart_id"]),
                staff_status=_optional_text(row["staff_status"]),
                title=_optional_text(row["title"]),
            )
            for row in rows
        ]

    async def fetch_departments(self) -> list[WarehouseDepartment]:
        sql = f"SELECT department_id, department_name, parent_id, staff_status FROM {DEPARTMENT_TABLE}"
        engine = self._engine()
        try:
            async with engine.connect() as conn:
                rows = (await conn.execute(text(sql))).mappings().all()
        finally:
            await engine.dispose()
        return [
            WarehouseDepartment(
                department_id=_text_or_empty(row["department_id"]),
                name=_text_or_empty(row["department_name"]),
                parent_id=_optional_text(row["parent_id"]),
                staff_status=_optional_text(row["staff_status"]),
            )
            for row in rows
        ]


async def fetch_with_retry(func: Callable[..., Any], *args: Any) -> list[Any]:
    """数仓拉取统一超时与有限重试；只记录异常类型，不输出连接凭据或原始数据。"""
    retries = max(0, int(settings.USER_SYNC_FETCH_RETRIES))
    last_error: Exception | None = None
    for attempt in range(retries + 1):
        try:
            async with asyncio.timeout(float(settings.USER_SYNC_TIMEOUT_SECONDS)):
                return await func(*args)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - 重试耗尽后转为统一业务异常
            last_error = exc
            from app.core.logger import logger

            logger.warning("人员同步数仓拉取失败（第 {}/{} 次）: {}", attempt + 1, retries + 1, type(exc).__name__)
            if attempt < retries:
                await asyncio.sleep(min(0.2 * (attempt + 1), 1.0))
    from app.core.exceptions import CustomException
    from app.core.logger import logger

    logger.warning("人员同步数仓拉取失败: {}", type(last_error).__name__ if last_error else "unknown")
    raise CustomException(msg="数仓数据拉取失败，请稍后重试")
