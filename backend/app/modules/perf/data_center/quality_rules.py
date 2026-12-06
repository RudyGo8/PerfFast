"""数据中心 · 数据质量规则目录。

规则只读真实业务表；命中结果写 `biz_data_quality_issue`，不修改业务数据。
规则语义与 `backend/scripts/audit_data_quality.py` 保持一致，脚本继续作为 CI 只读巡检。
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.perf.contract.model import ContractModel, ContractTargetModel
from app.modules.perf.index.model import IndexLibraryModel
from app.modules.perf.org.model import FeishuDeptModel
from app.modules.perf.performance.model import PerfSummarySnapshotModel
from app.modules.perf.review.model import PerfSummaryModel, ScoreReviewModel, SelfEvalModel
from app.modules.system.dept.model import DeptModel as SysDeptModel

MAX_HITS_PER_RULE = 500


@dataclass(frozen=True)
class RuleHit:
    """一条规则命中。"""

    target_type: str
    target_id: str
    target_name: str | None
    detail: str


@dataclass(frozen=True)
class QualityRule:
    """规则定义。"""

    code: str
    domain: str
    severity: str
    run: Callable[[AsyncSession], Awaitable[list[RuleHit]]]


def _hit(target_type: str, target_id: object, target_name: object, detail: str) -> RuleHit:
    return RuleHit(
        target_type=target_type,
        target_id=str(target_id or "")[:128],
        target_name=str(target_name) if target_name not in (None, "") else None,
        detail=detail,
    )


async def _index_missing_required(db: AsyncSession) -> list[RuleHit]:
    stmt = (
        select(IndexLibraryModel)
        .where(
            IndexLibraryModel.is_deleted.is_(False),
            IndexLibraryModel.status == 0,
            or_(
                func.coalesce(func.trim(IndexLibraryModel.name), "") == "",
                func.coalesce(func.trim(IndexLibraryModel.index_type), "") == "",
                func.coalesce(func.trim(IndexLibraryModel.definition), "") == "",
                IndexLibraryModel.source_dept_id.is_(None),
            ),
        )
        .order_by(IndexLibraryModel.id)
        .limit(MAX_HITS_PER_RULE)
    )
    rows = (await db.scalars(stmt)).all()
    return [
        _hit(
            "index",
            row.id,
            row.name,
            "启用指标缺少名称/指标类型/定义与计算公式/取数源中的至少一项",
        )
        for row in rows
    ]


async def _index_duplicate_name(db: AsyncSession) -> list[RuleHit]:
    stmt = (
        select(IndexLibraryModel.name_norm, func.count())
        .where(
            IndexLibraryModel.is_deleted.is_(False),
            IndexLibraryModel.status == 0,
            IndexLibraryModel.name_norm.isnot(None),
            IndexLibraryModel.name_norm != "",
        )
        .group_by(IndexLibraryModel.name_norm)
        .having(func.count() > 1)
        .order_by(func.count().desc())
        .limit(MAX_HITS_PER_RULE)
    )
    groups = (await db.execute(stmt)).all()
    hits: list[RuleHit] = []
    for name_norm, count in groups:
        names = (
            await db.scalars(
                select(IndexLibraryModel.name)
                .where(
                    IndexLibraryModel.is_deleted.is_(False),
                    IndexLibraryModel.status == 0,
                    IndexLibraryModel.name_norm == name_norm,
                )
                .order_by(IndexLibraryModel.id)
                .limit(10)
            )
        ).all()
        hits.append(
            _hit(
                "name_group",
                name_norm,
                name_norm,
                f"同名启用指标 {count} 条：{'、'.join(names)}",
            )
        )
    return hits


async def _index_source_dept_invalid(db: AsyncSession) -> list[RuleHit]:
    stmt = (
        select(IndexLibraryModel, SysDeptModel.name, SysDeptModel.parent_id, SysDeptModel.is_deleted)
        .outerjoin(SysDeptModel, SysDeptModel.id == IndexLibraryModel.source_dept_id)
        .where(
            IndexLibraryModel.is_deleted.is_(False),
            IndexLibraryModel.status == 0,
            IndexLibraryModel.source_dept_id.isnot(None),
            or_(
                SysDeptModel.id.is_(None),
                SysDeptModel.parent_id.isnot(None),
                SysDeptModel.is_deleted.is_(True),
            ),
        )
        .order_by(IndexLibraryModel.id)
        .limit(MAX_HITS_PER_RULE)
    )
    rows = (await db.execute(stmt)).all()
    return [
        _hit(
            "index",
            row[0].id,
            row[0].name,
            f"取数源部门 {row[0].source_dept_id} 不是有效一级部门（当前：{row[1] or '不存在'}）",
        )
        for row in rows
    ]


async def _contract_missing_targets(db: AsyncSession) -> list[RuleHit]:
    target_exists = (
        select(ContractTargetModel.id)
        .where(
            ContractTargetModel.contract_id == ContractModel.id,
            ContractTargetModel.is_deleted.is_(False),
        )
        .exists()
    )
    stmt = (
        select(ContractModel)
        .where(
            ContractModel.is_deleted.is_(False),
            ContractModel.approval_status.in_(
                ("pending_review", "pending_emt", "pending_coo", "pending_ceo", "ceo_approved")
            ),
            ~target_exists,
        )
        .order_by(ContractModel.id)
        .limit(MAX_HITS_PER_RULE)
    )
    rows = (await db.scalars(stmt)).all()
    return [
        _hit(
            "contract",
            row.id,
            f"{row.dept_name or row.dept_id} · {row.approval_status}",
            "已进入审批/已通过的经营合约没有任何目标行",
        )
        for row in rows
    ]


async def _contract_target_missing_index_ref(db: AsyncSession) -> list[RuleHit]:
    stmt = (
        select(ContractTargetModel, ContractModel)
        .join(ContractModel, ContractModel.id == ContractTargetModel.contract_id)
        .where(
            ContractTargetModel.is_deleted.is_(False),
            ContractModel.is_deleted.is_(False),
            ContractTargetModel.source == "library",
            or_(
                ContractTargetModel.index_library_uuid.is_(None),
                ContractTargetModel.index_snapshot.is_(None),
            ),
        )
        .order_by(ContractTargetModel.id)
        .limit(MAX_HITS_PER_RULE)
    )
    rows = (await db.execute(stmt)).all()
    return [
        _hit(
            "contract_target",
            target.id,
            target.index_name or f"合约 {contract.id} 第 {target.seq} 行",
            f"来源为指标库的合约目标缺少指标库稳定引用或指标快照（合约：{contract.dept_name or contract.id}）",
        )
        for target, contract in rows
    ]


async def _summary_calibrated_without_review(db: AsyncSession) -> list[RuleHit]:
    finalized_exists = (
        select(ScoreReviewModel.id)
        .where(
            ScoreReviewModel.is_deleted.is_(False),
            ScoreReviewModel.status == "finalized",
            ScoreReviewModel.period_id == PerfSummaryModel.period_id,
            ScoreReviewModel.dept_id == PerfSummaryModel.dept_id,
        )
        .exists()
    )
    stmt = (
        select(PerfSummaryModel)
        .where(
            PerfSummaryModel.is_deleted.is_(False),
            PerfSummaryModel.status == "calibrated",
            ~finalized_exists,
        )
        .order_by(PerfSummaryModel.id)
        .limit(MAX_HITS_PER_RULE)
    )
    rows = (await db.scalars(stmt)).all()
    return [
        _hit(
            "perf_summary",
            row.id,
            row.dept_name,
            "汇总已校准，但同周期同部门没有 finalized 的得分评审",
        )
        for row in rows
    ]


async def _summary_without_snapshot(db: AsyncSession) -> list[RuleHit]:
    snapshot_exists = (
        select(PerfSummarySnapshotModel.id)
        .where(
            PerfSummarySnapshotModel.is_deleted.is_(False),
            PerfSummarySnapshotModel.period_id == PerfSummaryModel.period_id,
            PerfSummarySnapshotModel.dept_id == PerfSummaryModel.dept_id,
        )
        .exists()
    )
    stmt = (
        select(PerfSummaryModel)
        .where(
            PerfSummaryModel.is_deleted.is_(False),
            PerfSummaryModel.status == "archived",
            ~snapshot_exists,
        )
        .order_by(PerfSummaryModel.id)
        .limit(MAX_HITS_PER_RULE)
    )
    rows = (await db.scalars(stmt)).all()
    return [
        _hit(
            "perf_summary",
            row.id,
            row.dept_name,
            "绩效汇总已归档，但没有对应的组织绩效快照",
        )
        for row in rows
    ]


async def _demo_summary_leak(db: AsyncSession) -> list[RuleHit]:
    stmt = (
        select(PerfSummaryModel)
        .where(
            PerfSummaryModel.is_deleted.is_(False),
            PerfSummaryModel.contract_final_score == 85,
            PerfSummaryModel.goal_score == 80,
            PerfSummaryModel.team_score == 82,
            PerfSummaryModel.ai_score == 78,
            PerfSummaryModel.comprehensive_score == 83,
        )
        .order_by(PerfSummaryModel.id)
        .limit(MAX_HITS_PER_RULE)
    )
    rows = (await db.scalars(stmt)).all()
    return [
        _hit(
            "perf_summary",
            row.id,
            row.dept_name,
            "仍存在旧系统演示常量汇总（85/80/82/78→83）",
        )
        for row in rows
    ]


async def _test_dept_leak(db: AsyncSession) -> list[RuleHit]:
    hits: dict[int, list[str]] = {}
    queries = (
        ("合约", select(ContractModel.dept_id, func.count()).where(
            ContractModel.is_deleted.is_(False),
            ContractModel.dept_id.in_(select(SysDeptModel.id).where(SysDeptModel.name.like("%测试%"))),
        ).group_by(ContractModel.dept_id)),
        ("自评", select(SelfEvalModel.dept_id, func.count()).where(
            SelfEvalModel.is_deleted.is_(False),
            SelfEvalModel.dept_id.in_(select(SysDeptModel.id).where(SysDeptModel.name.like("%测试%"))),
        ).group_by(SelfEvalModel.dept_id)),
        ("得分评审", select(ScoreReviewModel.dept_id, func.count()).where(
            ScoreReviewModel.is_deleted.is_(False),
            ScoreReviewModel.dept_id.in_(select(SysDeptModel.id).where(SysDeptModel.name.like("%测试%"))),
        ).group_by(ScoreReviewModel.dept_id)),
    )
    for label, stmt in queries:
        for dept_id, count in (await db.execute(stmt)).all():
            hits.setdefault(int(dept_id), []).append(f"{label} {count} 条")

    results: list[RuleHit] = []
    for dept_id, parts in list(hits.items())[:MAX_HITS_PER_RULE]:
        name = await db.scalar(select(SysDeptModel.name).where(SysDeptModel.id == dept_id))
        results.append(
            _hit("dept", dept_id, name or f"部门 {dept_id}", f"业务数据仍挂在名称含「测试」的部门：{'、'.join(parts)}")
        )
    return results


async def _feishu_member_count_missing(db: AsyncSession) -> list[RuleHit]:
    latest_batch = await db.scalar(
        select(FeishuDeptModel.sync_batch)
        .where(FeishuDeptModel.sync_batch.isnot(None), FeishuDeptModel.is_deleted.is_(False))
        .order_by(FeishuDeptModel.updated_time.desc(), FeishuDeptModel.id.desc())
        .limit(1)
    )
    if not latest_batch:
        return []
    count = int(
        await db.scalar(
            select(func.count(FeishuDeptModel.id)).where(
                FeishuDeptModel.is_deleted.is_(False),
                FeishuDeptModel.sync_batch == latest_batch,
                FeishuDeptModel.member_count_synced.is_(False),
            )
        )
        or 0
    )
    if count == 0:
        return []
    names = (
        await db.scalars(
            select(FeishuDeptModel.name)
            .where(
                FeishuDeptModel.is_deleted.is_(False),
                FeishuDeptModel.sync_batch == latest_batch,
                FeishuDeptModel.member_count_synced.is_(False),
            )
            .order_by(FeishuDeptModel.id)
            .limit(10)
        )
    ).all()
    return [
        _hit(
            "batch",
            latest_batch,
            latest_batch,
            f"批次 {latest_batch} 有 {count} 个部门缺少成员数（示例：{'、'.join(names)}），页面不能按 0 人展示",
        )
    ]


async def _feishu_sync_stale(db: AsyncSession) -> list[RuleHit]:
    latest = await db.scalar(
        select(func.max(FeishuDeptModel.updated_time)).where(FeishuDeptModel.is_deleted.is_(False))
    )
    if latest is None:
        return [_hit("domain", "feishu_org", "飞书组织", "尚无飞书组织同步批次")]
    if latest.tzinfo is None:
        latest = latest.replace(tzinfo=UTC)
    if datetime.now(UTC) - latest > timedelta(days=7):
        return [
            _hit(
                "domain",
                "feishu_org",
                "飞书组织",
                f"最近飞书组织同步时间为 {latest.isoformat()}，已超过 7 天",
            )
        ]
    return []


QUALITY_RULES: tuple[QualityRule, ...] = (
    QualityRule("index_missing_required", "index_library", "high", _index_missing_required),
    QualityRule("index_duplicate_name", "index_library", "high", _index_duplicate_name),
    QualityRule("index_source_dept_invalid", "index_library", "medium", _index_source_dept_invalid),
    QualityRule("contract_missing_targets", "contract", "high", _contract_missing_targets),
    QualityRule("contract_target_missing_index_ref", "contract", "medium", _contract_target_missing_index_ref),
    QualityRule("summary_calibrated_without_review", "org_performance", "high", _summary_calibrated_without_review),
    QualityRule("summary_without_snapshot", "org_performance", "medium", _summary_without_snapshot),
    QualityRule("demo_summary_leak", "org_performance", "medium", _demo_summary_leak),
    QualityRule("test_dept_leak", "org_performance", "low", _test_dept_leak),
    QualityRule("feishu_member_count_missing", "feishu_org", "low", _feishu_member_count_missing),
    QualityRule("feishu_sync_stale", "feishu_org", "medium", _feishu_sync_stale),
)

RULE_BY_CODE = {rule.code: rule for rule in QUALITY_RULES}
