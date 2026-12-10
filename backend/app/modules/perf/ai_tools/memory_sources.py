"""绩效业务对象来源校验：记忆关联指标/合约时，检索期复核对象存在性与版本。

解析器只做一次批量只读查询，不调用模型；对象删除、版本变化或读者失去来源权限后，
记忆不再作为有效事实注入。业务模块只在启动时登记一次，避免在各模块散布失效逻辑。
"""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.ai.memory.sources import SourceState, register_memory_source
from app.modules.perf.contract.model import ContractModel
from app.modules.perf.index.model import IndexLibraryModel

CONTRACT_PERMISSION = frozenset({"module_perf:contract:query"})
METRIC_PERMISSION = frozenset({"module_perf:index:query"})


def _as_int(value: str) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


async def _contracts(db: AsyncSession, ids: list[str]) -> dict[str, SourceState]:
    keys = [item for item in (_as_int(value) for value in ids) if item is not None]
    if not keys:
        return {}
    rows = (
        await db.execute(
            select(ContractModel.id, ContractModel.version_no).where(
                ContractModel.id.in_(keys), ContractModel.is_deleted.is_(False)
            )
        )
    ).all()
    return {
        str(row.id): SourceState(version=str(row.version_no or 0), required_permissions=CONTRACT_PERMISSION)
        for row in rows
    }


async def _metrics(db: AsyncSession, ids: list[str]) -> dict[str, SourceState]:
    keys = [item for item in (_as_int(value) for value in ids) if item is not None]
    if not keys:
        return {}
    rows = (
        await db.execute(
            select(IndexLibraryModel.id, IndexLibraryModel.version).where(
                IndexLibraryModel.id.in_(keys), IndexLibraryModel.is_deleted.is_(False)
            )
        )
    ).all()
    return {
        str(row.id): SourceState(version=str(row.version or 0), required_permissions=METRIC_PERMISSION)
        for row in rows
    }


def register_perf_memory_sources() -> None:
    """登记绩效业务对象解析器；重复调用幂等。"""
    register_memory_source("contract", _contracts)
    # 兼容「metric / index」两种对象类型写法，语义相同。
    register_memory_source("metric", _metrics)
    register_memory_source("index", _metrics)
