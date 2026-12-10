"""记忆来源校验：关联业务对象时，检索期复核对象存在性与版本。

业务模块通过 ``register_memory_source`` 登记批量解析器，记忆层不 import 任何业务
模块。来源缺失、版本变化或没有登记解析器（无法验证）时，记忆不参与回答；读取只
做一次批量查询，不产生模型调用。业务对象变更也可以直接调用治理接口 ``invalidate``，
两条路径最终都把记忆置为 ``stale``，不会把旧结论当成有效事实。
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logger import logger
from app.modules.ai.memory.model import AiMemoryModel


@dataclass(frozen=True)
class SourceState:
    """业务对象当前状态：版本用于与记忆登记时的 ``source_version`` 比对。"""

    version: str = ""
    required_permissions: frozenset[str] = field(default_factory=frozenset)


SourceResolver = Callable[[AsyncSession, list[str]], Awaitable[dict[str, SourceState]]]
_RESOLVERS: dict[str, SourceResolver] = {}

# 校验结果：ok 可注入；missing/changed/unverifiable 必须排除并置 stale。
SOURCE_OK = "ok"
SOURCE_MISSING = "missing"
SOURCE_CHANGED = "changed"
SOURCE_UNVERIFIABLE = "unverifiable"


def register_memory_source(object_type: str, resolver: SourceResolver) -> None:
    """登记某类业务对象的批量解析器；重复登记以最后一次为准（启动幂等）。"""
    if not object_type:
        raise ValueError("业务对象类型不能为空")
    _RESOLVERS[object_type] = resolver


def registered_source_types() -> frozenset[str]:
    return frozenset(_RESOLVERS)


async def inspect_sources(
    db: AsyncSession, rows: list[AiMemoryModel]
) -> dict[str, tuple[str, SourceState | None]]:
    """按对象类型批量校验记忆来源，返回 ``memory_id -> (状态, 当前状态)``。"""
    grouped: dict[str, list[AiMemoryModel]] = {}
    for row in rows:
        object_type = str((row.source_ref or {}).get("object_type") or "")
        if object_type:
            grouped.setdefault(object_type, []).append(row)
    result: dict[str, tuple[str, SourceState | None]] = {}
    for object_type, items in grouped.items():
        resolver = _RESOLVERS.get(object_type)
        if resolver is None:
            # 没有解析器就无法确认对象是否仍存在/是否改版，不能当有效事实注入。
            result.update({row.memory_id: (SOURCE_UNVERIFIABLE, None) for row in items})
            continue
        ids = list(
            dict.fromkeys(
                str((row.source_ref or {}).get("object_id") or "") for row in items
            )
        )
        ids = [item for item in ids if item]
        try:
            states = await resolver(db, ids) if ids else {}
        except Exception as exc:  # noqa: BLE001 - 来源校验失败按无法验证处理
            logger.warning(f"记忆来源校验失败 类型={object_type} 错误类型={type(exc).__name__}")
            result.update({row.memory_id: (SOURCE_UNVERIFIABLE, None) for row in items})
            continue
        for row in items:
            object_id = str((row.source_ref or {}).get("object_id") or "")
            state = states.get(object_id)
            if state is None:
                result[row.memory_id] = (SOURCE_MISSING, None)
            elif row.source_version and state.version and row.source_version != state.version:
                result[row.memory_id] = (SOURCE_CHANGED, state)
            else:
                result[row.memory_id] = (SOURCE_OK, state)
    return result
