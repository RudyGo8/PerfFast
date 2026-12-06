"""数据中心 · 各数据域的聚合指标构造器。

只做 COUNT/GROUP BY 与镜像表状态读取，不复制业务行、不写回业务表。
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.perf.contract.model import ContractModel, ContractTargetModel, ContractVersionModel
from app.modules.perf.index.constants import CHANGE_ACTIVE_STATUSES
from app.modules.perf.index.model import IndexChangeModel, IndexLibraryModel, IndexLibraryVersionModel
from app.modules.perf.org.model import FeishuDeptModel
from app.modules.perf.performance.model import PerfSummarySnapshotModel
from app.modules.perf.review.model import PerfSummaryModel, PresentationScoreModel, ScoreReviewModel, SelfEvalModel

from .constants import SNAPSHOT_STATUS_COMPLETED, SNAPSHOT_STATUS_PARTIAL


@dataclass(frozen=True)
class DomainMetrics:
    """一次域指标构造的结果。"""

    record_count: int
    metrics: dict[str, Any] = field(default_factory=dict)
    max_business_at: datetime | None = None
    status: str = SNAPSHOT_STATUS_COMPLETED
    error: str | None = None


async def _count(db: AsyncSession, stmt) -> int:
    return int(await db.scalar(stmt) or 0)


async def _group_counts(db: AsyncSession, column, *conditions, limit: int | None = None) -> dict[str, int]:
    stmt = select(column, func.count()).where(*conditions).group_by(column).order_by(func.count().desc(), column.asc())
    if limit:
        stmt = stmt.limit(limit)
    rows = (await db.execute(stmt)).all()
    return {str(key or "未分类"): int(count) for key, count in rows}


async def build_index_library_metrics(db: AsyncSession) -> DomainMetrics:
    base = (IndexLibraryModel.is_deleted.is_(False),)
    total = await _count(db, select(func.count(IndexLibraryModel.id)).where(*base))
    active = await _count(db, select(func.count(IndexLibraryModel.id)).where(*base, IndexLibraryModel.status == 0))
    version_count = await _count(
        db, select(func.count(IndexLibraryVersionModel.id)).where(IndexLibraryVersionModel.is_deleted.is_(False))
    )
    pending_change_count = await _count(
        db, select(func.count(IndexChangeModel.id)).where(IndexChangeModel.is_deleted.is_(False), IndexChangeModel.status.in_(CHANGE_ACTIVE_STATUSES))
    )
    metrics = {
        "total": total,
        "active": active,
        "disabled": max(total - active, 0),
        "by_type": await _group_counts(db, IndexLibraryModel.index_type, *base),
        "by_attribute": await _group_counts(db, IndexLibraryModel.attribute, *base),
        "by_category": await _group_counts(db, IndexLibraryModel.category, *base, limit=20),
        "version_count": version_count,
        "pending_change_count": pending_change_count,
    }
    return DomainMetrics(
        record_count=total,
        metrics=metrics,
        max_business_at=await db.scalar(select(func.max(IndexLibraryModel.updated_time)).where(*base)),
    )


async def build_contract_metrics(db: AsyncSession) -> DomainMetrics:
    base = (ContractModel.is_deleted.is_(False),)
    total = await _count(db, select(func.count(ContractModel.id)).where(*base))
    target_total = await _count(
        db, select(func.count(ContractTargetModel.id)).where(ContractTargetModel.is_deleted.is_(False))
    )
    target_exists = (
        select(ContractTargetModel.id)
        .where(
            ContractTargetModel.contract_id == ContractModel.id,
            ContractTargetModel.is_deleted.is_(False),
        )
        .exists()
    )
    without_targets = await _count(db, select(func.count(ContractModel.id)).where(*base, ~target_exists))
    version_count = await _count(
        db, select(func.count(ContractVersionModel.id)).where(ContractVersionModel.is_deleted.is_(False))
    )
    metrics = {
        "total": total,
        "by_approval_status": await _group_counts(db, ContractModel.approval_status, *base),
        "by_sign_status": await _group_counts(db, ContractModel.sign_status, *base),
        "target_count": target_total,
        "contracts_without_targets": without_targets,
        "version_count": version_count,
    }
    return DomainMetrics(
        record_count=total,
        metrics=metrics,
        max_business_at=await db.scalar(select(func.max(ContractModel.updated_time)).where(*base)),
    )


async def build_org_performance_metrics(db: AsyncSession) -> DomainMetrics:
    summary_base = (PerfSummaryModel.is_deleted.is_(False),)
    snapshot_base = (PerfSummarySnapshotModel.is_deleted.is_(False),)
    total = await _count(db, select(func.count(PerfSummaryModel.id)).where(*summary_base))
    snapshot_count = await _count(db, select(func.count(PerfSummarySnapshotModel.id)).where(*snapshot_base))
    dept_count = await _count(
        db, select(func.count(func.distinct(PerfSummaryModel.dept_id))).where(*summary_base)
    )
    metrics = {
        "summary_total": total,
        "by_summary_status": await _group_counts(db, PerfSummaryModel.status, *summary_base),
        "snapshot_count": snapshot_count,
        "dept_count": dept_count,
        "by_self_eval_status": await _group_counts(
            db, SelfEvalModel.status, SelfEvalModel.is_deleted.is_(False)
        ),
        "by_score_review_status": await _group_counts(
            db, ScoreReviewModel.status, ScoreReviewModel.is_deleted.is_(False)
        ),
        "by_presentation_status": await _group_counts(
            db, PresentationScoreModel.status, PresentationScoreModel.is_deleted.is_(False)
        ),
    }
    max_time = await db.scalar(select(func.max(PerfSummaryModel.updated_time)).where(*summary_base))
    return DomainMetrics(record_count=total, metrics=metrics, max_business_at=max_time)


async def build_feishu_org_metrics(db: AsyncSession) -> DomainMetrics:
    base = (FeishuDeptModel.is_deleted.is_(False),)
    total = await _count(db, select(func.count(FeishuDeptModel.id)).where(*base))
    latest_batch = await db.scalar(
        select(FeishuDeptModel.sync_batch)
        .where(*base, FeishuDeptModel.sync_batch.isnot(None))
        .order_by(FeishuDeptModel.updated_time.desc(), FeishuDeptModel.id.desc())
        .limit(1)
    )
    if not latest_batch:
        return DomainMetrics(
            record_count=0,
            metrics={
                "dept_count": total,
                "member_synced_count": 0,
                "member_missing_count": 0,
                "max_dept_level": 0,
                "latest_batch": None,
                "last_sync_at": None,
            },
            status=SNAPSHOT_STATUS_PARTIAL,
            error="尚无飞书组织同步批次，请先由飞书集成任务推送通讯录",
        )

    batch_base = (*base, FeishuDeptModel.sync_batch == latest_batch)
    synced = await _count(db, select(func.count(FeishuDeptModel.id)).where(*batch_base, FeishuDeptModel.member_count_synced.is_(True)))
    max_level = int(await db.scalar(select(func.max(FeishuDeptModel.dept_level)).where(*batch_base)) or 0)
    last_sync = await db.scalar(select(func.max(FeishuDeptModel.updated_time)).where(*batch_base))
    metrics = {
        "dept_count": total,
        "member_synced_count": synced,
        "member_missing_count": max(total - synced, 0),
        "max_dept_level": max_level,
        "latest_batch": latest_batch,
        "last_sync_at": last_sync.isoformat() if last_sync else None,
    }
    return DomainMetrics(record_count=total, metrics=metrics, max_business_at=last_sync)


DOMAIN_METRIC_BUILDERS: dict[str, Callable[[AsyncSession], Any]] = {
    "index_library": build_index_library_metrics,
    "contract": build_contract_metrics,
    "org_performance": build_org_performance_metrics,
    "feishu_org": build_feishu_org_metrics,
}


def snapshot_diff(previous: dict[str, Any] | None, current: dict[str, Any], limit: int = 200) -> list[dict[str, Any]]:
    """比较两个指标 JSON 的数值叶子，返回前端可直接渲染的差异列表。"""
    if not previous:
        return []
    changes: list[dict[str, Any]] = []

    def walk(before: Any, after: Any, path: str) -> None:
        if len(changes) >= limit:
            return
        if isinstance(before, dict) and isinstance(after, dict):
            for key in sorted(set(before) | set(after)):
                walk(before.get(key), after.get(key), f"{path}.{key}" if path else str(key))
            return
        if isinstance(before, int | float) and isinstance(after, int | float) and not isinstance(before, bool) and not isinstance(after, bool):
            if before != after:
                changes.append({"key": path, "before": before, "after": after, "delta": after - before})
            return
        if before != after:
            changes.append({"key": path, "before": before, "after": after, "delta": None})

    walk(previous, current, "")
    return changes


def now_utc() -> datetime:
    return datetime.now(UTC)
