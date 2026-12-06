"""数据中心 · 状态聚合、同步/快照、数据源与质量扫描业务编排。

事务边界仍在 HTTP 层（`db_getter`），本层只 flush 不 commit。
"""

import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from time import perf_counter
from uuid import uuid4

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.common.enums import RET
from app.config.setting import settings
from app.core.base_schema import AuthSchema, PageResultSchema
from app.core.exceptions import CustomException

from .constants import (
    DATA_DOMAINS,
    DOMAIN_KEYS,
    INTERNAL_DOMAINS,
    PROVIDER_FEISHU_BITABLE,
    PROVIDER_FEISHU_PUSH,
    PROVIDER_INTERNAL,
    QUALITY_IGNORED,
    QUALITY_OPEN,
    QUALITY_RESOLVED,
    QUALITY_SEVERITIES,
    QUALITY_STATUSES,
    SCAN_DOMAIN_ALL,
    SNAPSHOT_STATUS_COMPLETED,
    SNAPSHOT_STATUS_FAILED,
    SNAPSHOT_STATUS_PARTIAL,
    SNAPSHOT_TRIGGER_MANUAL,
    SNAPSHOT_TRIGGER_SYNC,
)
from .metrics import DOMAIN_METRIC_BUILDERS, DomainMetrics, now_utc, snapshot_diff
from .model import DataQualityIssueModel, DataQualityScanModel, DataSnapshotModel, DataSourceModel
from .quality_rules import QUALITY_RULES, RuleHit
from .schema import (
    DataCenterStatusOutSchema,
    DataCenterSummaryOutSchema,
    DataSourceCreateSchema,
    DataSourceOutSchema,
    DataSourceQueryParam,
    DataSourceUpdateSchema,
    DataSourceValidationOutSchema,
    DomainStatusOutSchema,
    QualityHandleSchema,
    QualityIssueOutSchema,
    QualityIssueQueryParam,
    QualityScanOutSchema,
    QualityScanSchema,
    QualitySummaryOutSchema,
    SnapshotOutSchema,
    SnapshotQueryParam,
)


def _checksum(payload: dict) -> str:
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _batch_no(domain: str) -> str:
    return f"dc_{domain}_{datetime.now(UTC).strftime('%Y%m%d%H%M%S')}_{uuid4().hex[:8]}"


def _ensure_aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=UTC)


@dataclass(frozen=True)
class _SourceBrief:
    id: int
    name: str
    enabled: bool
    is_primary: bool
    last_success_at: datetime | None
    last_error: str | None


class DataCenterService:
    """数据中心业务服务。"""

    def __init__(self, auth: AuthSchema, db: AsyncSession) -> None:
        self.auth = auth
        self.db = db

    # ── 目录与数据源 ──────────────────────────────────────────────
    @staticmethod
    def _domain_or_404(domain: str):
        definition = DATA_DOMAINS.get(domain)
        if definition is None:
            raise CustomException(msg="数据域不存在", code=RET.PARAMERR.code)
        return definition

    async def ensure_builtin_sources(self) -> None:
        """幂等补齐四个内置数据源；不创建任何业务数据。"""
        rows = (
            await self.db.execute(
                select(DataSourceModel.domain, DataSourceModel.is_builtin, DataSourceModel.is_primary).where(
                    DataSourceModel.is_deleted.is_(False),
                    DataSourceModel.domain.in_(DOMAIN_KEYS),
                )
            )
        ).all()
        existing_domains = {domain for domain, is_builtin, _ in rows if is_builtin}
        primary_domains = {domain for domain, _, is_primary in rows if is_primary}
        for key, definition in DATA_DOMAINS.items():
            if key in existing_domains:
                continue
            source = DataSourceModel(
                name=definition.label,
                domain=key,
                provider=definition.provider,
                is_builtin=True,
                source_url="",
                field_mapping={},
                config_json={"tables": list(definition.tables), "route": definition.route, "sync_mode": definition.sync_mode},
                sync_interval_seconds=86400,
                enabled=True,
                is_primary=key not in primary_domains,
            )
            self.db.add(source)
        await self.db.flush()

    async def _source_briefs(self) -> dict[str, _SourceBrief]:
        rows = (
            await self.db.scalars(
                select(DataSourceModel)
                .where(DataSourceModel.is_deleted.is_(False))
                .order_by(DataSourceModel.is_builtin.desc(), DataSourceModel.id)
            )
        ).all()
        result: dict[str, _SourceBrief] = {}
        for row in rows:
            current = result.get(row.domain)
            if current is None or (row.is_primary and not current.is_primary) or (row.enabled and not current.enabled):
                result[row.domain] = _SourceBrief(
                    id=row.id,
                    name=row.name,
                    enabled=row.enabled,
                    is_primary=row.is_primary,
                    last_success_at=row.last_success_at,
                    last_error=row.last_error,
                )
        return result

    async def _latest_snapshots(self) -> dict[str, DataSnapshotModel]:
        """一次取回每个数据域的最新快照（窗口函数兼容 PostgreSQL/MySQL）。"""
        snapshot = aliased(DataSnapshotModel)
        ranked = (
            select(
                snapshot.id.label("id"),
                func.row_number()
                .over(
                    partition_by=snapshot.domain,
                    order_by=(snapshot.captured_at.desc(), snapshot.id.desc()),
                )
                .label("rn"),
            )
            .where(
                snapshot.is_deleted.is_(False),
                snapshot.domain.in_(DOMAIN_KEYS),
            )
            .subquery()
        )
        rows = (
            await self.db.scalars(
                select(DataSnapshotModel)
                .join(ranked, ranked.c.id == DataSnapshotModel.id)
                .where(ranked.c.rn == 1)
            )
        ).all()
        return {row.domain: row for row in rows}

    # ── 总览 ──────────────────────────────────────────────────────
    async def status(self) -> DataCenterStatusOutSchema:
        await self.ensure_builtin_sources()
        sources = await self._source_briefs()
        issue_rows = (
            await self.db.execute(
                select(DataQualityIssueModel.domain, func.count())
                .where(DataQualityIssueModel.is_deleted.is_(False), DataQualityIssueModel.status == QUALITY_OPEN)
                .group_by(DataQualityIssueModel.domain)
            )
        ).all()
        open_issues = {str(domain): int(count) for domain, count in issue_rows}
        latest_by_domain = await self._latest_snapshots()
        domains: list[DomainStatusOutSchema] = []
        fresh = 0
        last_sync_at: datetime | None = None
        for key, definition in DATA_DOMAINS.items():
            latest = latest_by_domain.get(key)
            source = sources.get(key)
            captured = _ensure_aware(latest.captured_at) if latest else None
            if captured and (last_sync_at is None or captured > last_sync_at):
                last_sync_at = captured
            if latest is None:
                freshness = "never"
            elif latest.status == SNAPSHOT_STATUS_FAILED:
                freshness = "failed"
            elif captured and (now_utc() - captured).total_seconds() > definition.stale_after_hours * 3600:
                freshness = "stale"
            else:
                freshness = "fresh"
            if freshness == "fresh":
                fresh += 1
            domains.append(
                DomainStatusOutSchema(
                    domain=key,
                    provider=definition.provider,
                    sync_mode=definition.sync_mode,
                    route=definition.route,
                    source_id=source.id if source else None,
                    source_name=source.name if source else None,
                    enabled=source.enabled if source else False,
                    last_snapshot_at=latest.captured_at if latest else None,
                    last_success_at=(source.last_success_at if source and source.last_success_at else latest.captured_at if latest else None),
                    last_error=(source.last_error if source else None) or (latest.error if latest else None),
                    latest_batch=latest.batch_no if latest else None,
                    record_count=latest.record_count if latest else None,
                    freshness=freshness,
                    open_issues=open_issues.get(key, 0),
                    stale_after_hours=definition.stale_after_hours,
                )
            )
        summary = DataCenterSummaryOutSchema(
            domain_total=len(domains),
            fresh_count=fresh,
            stale_count=len(domains) - fresh,
            open_issue_count=sum(open_issues.values()),
            last_sync_at=last_sync_at,
        )
        return DataCenterStatusOutSchema(summary=summary, domains=domains)

    # ── 同步 & 快照 ──────────────────────────────────────────────
    async def _build_metrics(self, domain: str) -> DomainMetrics:
        builder = DOMAIN_METRIC_BUILDERS.get(domain)
        if builder is None:
            raise CustomException(msg="该数据域暂不支持同步", code=RET.PARAMERR.code)
        return await builder(self.db)

    async def _create_snapshot(self, domain: str, trigger: str) -> DataSnapshotModel:
        self._domain_or_404(domain)
        started = perf_counter()
        source = await self.db.scalar(
            select(DataSourceModel)
            .where(
                DataSourceModel.is_deleted.is_(False),
                DataSourceModel.domain == domain,
            )
            .order_by(DataSourceModel.enabled.desc(), DataSourceModel.is_primary.desc(), DataSourceModel.id)
            .limit(1)
        )
        if source is not None and not source.enabled:
            raise CustomException(msg="该数据域的数据源已停用，请先在数据源配置中启用", code=RET.PARAMERR.code)
        if source is not None and source.provider == PROVIDER_FEISHU_BITABLE:
            raise CustomException(
                msg="该域主来源为飞书多维表格，同步将在 Phase 2 启用；请先切换到内置数据源",
                code=RET.PARAMERR.code,
            )
        result = await self._build_metrics(domain)
        previous = await self.db.scalar(
            select(DataSnapshotModel)
            .where(
                DataSnapshotModel.is_deleted.is_(False),
                DataSnapshotModel.domain == domain,
                DataSnapshotModel.status.in_((SNAPSHOT_STATUS_COMPLETED, SNAPSHOT_STATUS_PARTIAL)),
            )
            .order_by(DataSnapshotModel.captured_at.desc(), DataSnapshotModel.id.desc())
            .limit(1)
        )
        snapshot = DataSnapshotModel(
            domain=domain,
            source_id=source.id if source else None,
            batch_no=_batch_no(domain),
            trigger=trigger,
            status=result.status,
            captured_at=now_utc(),
            record_count=result.record_count,
            checksum=_checksum(result.metrics),
            metrics=result.metrics,
            diff_json=snapshot_diff(previous.metrics if previous else None, result.metrics),
            max_business_at=result.max_business_at,
            error=result.error,
            operator_id=self.auth.user.id,
            operator_name=self.auth.user.name or self.auth.user.username or "",
            duration_ms=int((perf_counter() - started) * 1000),
        )
        self.db.add(snapshot)
        await self.db.flush()
        if source is not None and trigger == SNAPSHOT_TRIGGER_SYNC:
            source.last_attempt_at = snapshot.captured_at
            if snapshot.status == SNAPSHOT_STATUS_COMPLETED:
                source.last_success_at = snapshot.captured_at
                source.last_error = None
            else:
                source.last_error = snapshot.error
        return snapshot

    async def sync(self, domain: str) -> SnapshotOutSchema:
        self._domain_or_404(domain)
        await self.ensure_builtin_sources()
        snapshot = await self._create_snapshot(domain, SNAPSHOT_TRIGGER_SYNC)
        return SnapshotOutSchema.model_validate(snapshot)

    async def capture(self, domain: str) -> SnapshotOutSchema:
        if domain not in INTERNAL_DOMAINS:
            raise CustomException(msg="外部数据源请从数据同步发起，不能手工生成快照", code=RET.PARAMERR.code)
        await self.ensure_builtin_sources()
        snapshot = await self._create_snapshot(domain, SNAPSHOT_TRIGGER_MANUAL)
        return SnapshotOutSchema.model_validate(snapshot)

    async def snapshot_page(
        self,
        page_no: int = 1,
        page_size: int = 20,
        search: SnapshotQueryParam | None = None,
    ) -> PageResultSchema[SnapshotOutSchema]:
        stmt = select(DataSnapshotModel).where(DataSnapshotModel.is_deleted.is_(False))
        if search:
            if search.domain:
                stmt = stmt.where(DataSnapshotModel.domain == search.domain)
            if search.status:
                if search.status not in (SNAPSHOT_STATUS_COMPLETED, SNAPSHOT_STATUS_PARTIAL, SNAPSHOT_STATUS_FAILED):
                    raise CustomException(msg="快照状态无效", code=RET.PARAMERR.code)
                stmt = stmt.where(DataSnapshotModel.status == search.status)
            if search.trigger:
                if search.trigger not in (SNAPSHOT_TRIGGER_MANUAL, SNAPSHOT_TRIGGER_SYNC):
                    raise CustomException(msg="快照触发方式无效", code=RET.PARAMERR.code)
                stmt = stmt.where(DataSnapshotModel.trigger == search.trigger)
            if search.keyword:
                stmt = stmt.where(DataSnapshotModel.batch_no.ilike(f"%{search.keyword}%"))
            if search.start_time:
                stmt = stmt.where(DataSnapshotModel.captured_at >= search.start_time)
            if search.end_time:
                stmt = stmt.where(DataSnapshotModel.captured_at <= search.end_time)
        total = int(await self.db.scalar(stmt.with_only_columns(func.count(DataSnapshotModel.id)).order_by(None)) or 0)
        offset = (page_no - 1) * page_size
        rows = (
            await self.db.scalars(
                stmt.order_by(DataSnapshotModel.captured_at.desc(), DataSnapshotModel.id.desc())
                .offset(offset)
                .limit(page_size)
            )
        ).all()
        return PageResultSchema(
            page_no=page_no,
            page_size=page_size,
            total=total,
            has_next=offset + page_size < total,
            items=[SnapshotOutSchema.model_validate(row) for row in rows],
        )

    async def snapshot_detail(self, snapshot_id: int) -> SnapshotOutSchema:
        row = await self.db.scalar(
            select(DataSnapshotModel).where(
                DataSnapshotModel.id == snapshot_id,
                DataSnapshotModel.is_deleted.is_(False),
            )
        )
        if row is None:
            raise CustomException(msg="快照不存在", code=RET.NOT_FOUND.code)
        return SnapshotOutSchema.model_validate(row)

    # ── 质量 ────────────────────────────────────────────────────
    async def _latest_scan(self) -> DataQualityScanModel | None:
        return await self.db.scalar(
            select(DataQualityScanModel)
            .where(DataQualityScanModel.is_deleted.is_(False))
            .order_by(DataQualityScanModel.scanned_at.desc(), DataQualityScanModel.id.desc())
            .limit(1)
        )

    async def quality_summary(self) -> QualitySummaryOutSchema:
        rows = (
            await self.db.execute(
                select(DataQualityIssueModel.status, DataQualityIssueModel.severity, func.count())
                .where(DataQualityIssueModel.is_deleted.is_(False))
                .group_by(DataQualityIssueModel.status, DataQualityIssueModel.severity)
            )
        ).all()
        counts = {(status, severity): int(count) for status, severity, count in rows}
        by_domain = {
            str(domain): int(count)
            for domain, count in (
                await self.db.execute(
                    select(DataQualityIssueModel.domain, func.count())
                    .where(DataQualityIssueModel.is_deleted.is_(False), DataQualityIssueModel.status == QUALITY_OPEN)
                    .group_by(DataQualityIssueModel.domain)
                )
            ).all()
        }
        last_scan = await self._latest_scan()
        return QualitySummaryOutSchema(
            open_count=sum(count for (status, _), count in counts.items() if status == QUALITY_OPEN),
            high_count=counts.get((QUALITY_OPEN, "high"), 0),
            medium_count=counts.get((QUALITY_OPEN, "medium"), 0),
            low_count=counts.get((QUALITY_OPEN, "low"), 0),
            resolved_count=sum(count for (status, _), count in counts.items() if status == QUALITY_RESOLVED),
            ignored_count=sum(count for (status, _), count in counts.items() if status == QUALITY_IGNORED),
            by_domain=by_domain,
            last_scan_at=last_scan.scanned_at if last_scan else None,
            last_scan_domain=last_scan.domain if last_scan else None,
        )

    async def quality_page(
        self,
        page_no: int = 1,
        page_size: int = 20,
        search: QualityIssueQueryParam | None = None,
    ) -> PageResultSchema[QualityIssueOutSchema]:
        stmt = select(DataQualityIssueModel).where(DataQualityIssueModel.is_deleted.is_(False))
        if search:
            if search.domain:
                stmt = stmt.where(DataQualityIssueModel.domain == search.domain)
            if search.rule_code:
                stmt = stmt.where(DataQualityIssueModel.rule_code == search.rule_code)
            if search.severity:
                if search.severity not in QUALITY_SEVERITIES:
                    raise CustomException(msg="严重度无效", code=RET.PARAMERR.code)
                stmt = stmt.where(DataQualityIssueModel.severity == search.severity)
            if search.status:
                if search.status not in QUALITY_STATUSES:
                    raise CustomException(msg="处理状态无效", code=RET.PARAMERR.code)
                stmt = stmt.where(DataQualityIssueModel.status == search.status)
            if search.keyword:
                like = f"%{search.keyword}%"
                stmt = stmt.where(
                    or_(
                        DataQualityIssueModel.target_name.ilike(like),
                        DataQualityIssueModel.detail.ilike(like),
                        DataQualityIssueModel.rule_code.ilike(like),
                    )
                )
        total = int(await self.db.scalar(stmt.with_only_columns(func.count(DataQualityIssueModel.id)).order_by(None)) or 0)
        offset = (page_no - 1) * page_size
        rows = (
            await self.db.scalars(
                stmt.order_by(DataQualityIssueModel.last_seen_at.desc(), DataQualityIssueModel.id.desc())
                .offset(offset)
                .limit(page_size)
            )
        ).all()
        return PageResultSchema(
            page_no=page_no,
            page_size=page_size,
            total=total,
            has_next=offset + page_size < total,
            items=[QualityIssueOutSchema.model_validate(row) for row in rows],
        )

    async def _upsert_issue(self, rule, hit: RuleHit, seen_at: datetime) -> tuple[DataQualityIssueModel, bool]:
        row = await self.db.scalar(
            select(DataQualityIssueModel).where(
                DataQualityIssueModel.domain == rule.domain,
                DataQualityIssueModel.rule_code == rule.code,
                DataQualityIssueModel.target_type == hit.target_type,
                DataQualityIssueModel.target_id == hit.target_id,
                DataQualityIssueModel.is_deleted.is_(False),
            )
        )
        if row is None:
            row = DataQualityIssueModel(
                domain=rule.domain,
                rule_code=rule.code,
                severity=rule.severity,
                target_type=hit.target_type,
                target_id=hit.target_id,
                target_name=hit.target_name,
                detail=hit.detail,
                status=QUALITY_OPEN,
                first_seen_at=seen_at,
                last_seen_at=seen_at,
            )
            self.db.add(row)
            await self.db.flush()
            return row, True
        row.last_seen_at = seen_at
        row.target_name = hit.target_name
        row.detail = hit.detail
        row.severity = rule.severity
        if row.status != QUALITY_IGNORED:
            row.status = QUALITY_OPEN
            row.resolved_at = None
            row.resolved_id = None
            row.resolved_name = None
            row.resolution_note = None
        return row, False

    async def scan(self, data: QualityScanSchema) -> QualityScanOutSchema:
        scan_domain = data.domain or SCAN_DOMAIN_ALL
        if scan_domain != SCAN_DOMAIN_ALL:
            self._domain_or_404(scan_domain)
        started = perf_counter()
        scanned_at = now_utc()
        domains = [scan_domain] if scan_domain != SCAN_DOMAIN_ALL else list(DOMAIN_KEYS)
        issue_count = new_count = resolved_count = 0
        for domain in domains:
            rules = [rule for rule in QUALITY_RULES if rule.domain == domain]
            open_rows = (
                await self.db.scalars(
                    select(DataQualityIssueModel).where(
                        DataQualityIssueModel.is_deleted.is_(False),
                        DataQualityIssueModel.domain == domain,
                        DataQualityIssueModel.status == QUALITY_OPEN,
                    )
                )
            ).all()
            open_by_key = {(row.rule_code, row.target_type, row.target_id): row for row in open_rows}
            seen: set[tuple[str, str, str]] = set()
            for rule in rules:
                hits = await rule.run(self.db)
                for hit in hits:
                    key = (rule.code, hit.target_type, hit.target_id)
                    if key in seen:
                        continue
                    seen.add(key)
                    row, created = await self._upsert_issue(rule, hit, scanned_at)
                    issue_count += 1
                    if created:
                        new_count += 1
                    else:
                        open_by_key.pop(key, None)
            for key, row in open_by_key.items():
                if key in seen:
                    continue
                row.status = QUALITY_RESOLVED
                row.resolved_at = scanned_at
                row.resolved_id = None
                row.resolved_name = None
                row.resolution_note = "最新扫描未再发现，自动关闭"
                resolved_count += 1
        duration_ms = int((perf_counter() - started) * 1000)
        scan = DataQualityScanModel(
            domain=scan_domain,
            status="completed",
            scanned_at=scanned_at,
            duration_ms=duration_ms,
            issue_count=issue_count,
            new_count=new_count,
            resolved_count=resolved_count,
            operator_id=self.auth.user.id,
            operator_name=self.auth.user.name or self.auth.user.username or "",
        )
        self.db.add(scan)
        await self.db.flush()
        return QualityScanOutSchema(
            scan_id=scan.id,
            domain=scan_domain,
            issue_count=issue_count,
            new_count=new_count,
            resolved_count=resolved_count,
            duration_ms=duration_ms,
        )

    async def handle_issue(self, issue_id: int, action: str, data: QualityHandleSchema) -> QualityIssueOutSchema:
        if action not in (QUALITY_RESOLVED, QUALITY_IGNORED):
            raise CustomException(msg="处理动作无效", code=RET.PARAMERR.code)
        row = await self.db.scalar(
            select(DataQualityIssueModel).where(
                DataQualityIssueModel.id == issue_id,
                DataQualityIssueModel.is_deleted.is_(False),
            )
        )
        if row is None:
            raise CustomException(msg="质量问题不存在", code=RET.NOT_FOUND.code)
        row.status = action
        row.resolved_at = now_utc()
        row.resolved_id = self.auth.user.id
        row.resolved_name = self.auth.user.name or self.auth.user.username
        row.resolution_note = data.note.strip() or ("已标记忽略" if action == QUALITY_IGNORED else "已解决")
        await self.db.flush()
        return QualityIssueOutSchema.model_validate(row)

    # ── 数据源 ──────────────────────────────────────────────────
    async def source_page(
        self,
        page_no: int = 1,
        page_size: int = 20,
        search: DataSourceQueryParam | None = None,
    ) -> PageResultSchema[DataSourceOutSchema]:
        await self.ensure_builtin_sources()
        stmt = select(DataSourceModel).where(DataSourceModel.is_deleted.is_(False))
        if search:
            if search.domain:
                stmt = stmt.where(DataSourceModel.domain == search.domain)
            if search.provider:
                stmt = stmt.where(DataSourceModel.provider == search.provider)
            if search.enabled is not None:
                stmt = stmt.where(DataSourceModel.enabled.is_(search.enabled))
            if search.keyword:
                like = f"%{search.keyword}%"
                stmt = stmt.where(or_(DataSourceModel.name.ilike(like), DataSourceModel.source_url.ilike(like)))
        total = int(await self.db.scalar(stmt.with_only_columns(func.count(DataSourceModel.id)).order_by(None)) or 0)
        offset = (page_no - 1) * page_size
        rows = (
            await self.db.scalars(
                stmt.order_by(DataSourceModel.is_builtin.desc(), DataSourceModel.id.asc())
                .offset(offset)
                .limit(page_size)
            )
        ).all()
        return PageResultSchema(
            page_no=page_no,
            page_size=page_size,
            total=total,
            has_next=offset + page_size < total,
            items=[DataSourceOutSchema.model_validate(row) for row in rows],
        )

    def _validate_source_payload(
        self,
        *,
        domain: str,
        provider: str,
        base_token: str | None,
        table_id: str | None,
        view_id: str | None,
        enabled: bool,
        is_primary: bool,
        field_mapping: dict[str, str] | None,
    ) -> None:
        if domain not in DATA_DOMAINS:
            raise CustomException(msg="数据域不存在", code=RET.PARAMERR.code)
        if provider == PROVIDER_INTERNAL:
            raise CustomException(msg="系统内置数据源不允许通过接口创建或改成内置类型", code=RET.PARAMERR.code)
        if provider not in (PROVIDER_FEISHU_BITABLE, PROVIDER_FEISHU_PUSH):
            raise CustomException(msg="数据源类型无效", code=RET.PARAMERR.code)
        if provider == PROVIDER_FEISHU_BITABLE and not all((base_token, table_id, view_id)):
            raise CustomException(msg="飞书多维表格数据源必须填写 Base Token、Table ID 和 View ID", code=RET.PARAMERR.code)
        if is_primary and not enabled:
            raise CustomException(msg="主来源必须启用；请先取消主来源再停用", code=RET.PARAMERR.code)
        if provider == PROVIDER_FEISHU_BITABLE and is_primary:
            raise CustomException(
                msg="飞书多维表格同步将在 Phase 2 启用，当前不能设为主来源",
                code=RET.PARAMERR.code,
            )
        if field_mapping:
            for key, value in field_mapping.items():
                if not key.strip() or not str(value).strip():
                    raise CustomException(msg="字段映射的业务字段和飞书字段 ID 不能为空", code=RET.PARAMERR.code)

    async def source_create(self, data: DataSourceCreateSchema) -> DataSourceOutSchema:
        self._validate_source_payload(
            domain=data.domain,
            provider=data.provider,
            base_token=data.base_token,
            table_id=data.table_id,
            view_id=data.view_id,
            enabled=data.enabled,
            is_primary=data.is_primary,
            field_mapping=data.field_mapping,
        )
        if data.provider != PROVIDER_FEISHU_BITABLE:
            raise CustomException(msg="外部数据源仅支持飞书多维表格类型", code=RET.PARAMERR.code)
        if data.is_primary:
            await self._clear_primary(data.domain)
            await self.db.flush()
        row = DataSourceModel(
            **data.model_dump(),
            is_builtin=False,
            revision=1,
        )
        self.db.add(row)
        await self.db.flush()
        return DataSourceOutSchema.model_validate(row)

    async def _clear_primary(self, domain: str) -> None:
        rows = (
            await self.db.scalars(
                select(DataSourceModel).where(
                    DataSourceModel.domain == domain,
                    DataSourceModel.is_primary.is_(True),
                    DataSourceModel.is_deleted.is_(False),
                )
            )
        ).all()
        for row in rows:
            row.is_primary = False

    async def source_update(self, source_id: int, data: DataSourceUpdateSchema) -> DataSourceOutSchema:
        row = await self._source_or_404(source_id)
        payload = data.model_dump(exclude_unset=True)
        if row.is_builtin:
            forbidden = set(payload) - {"note", "sync_interval_seconds", "enabled"}
            if forbidden:
                raise CustomException(msg="内置数据源只允许修改说明、同步周期和启停", code=RET.PARAMERR.code)
            enabled = bool(payload.get("enabled", row.enabled))
            if row.is_primary and not enabled:
                raise CustomException(msg="主来源必须启用；请先取消主来源再停用", code=RET.PARAMERR.code)
            for key, value in payload.items():
                setattr(row, key, value)
            await self.db.flush()
            return DataSourceOutSchema.model_validate(row)
        if payload.get("provider", row.provider) != PROVIDER_FEISHU_BITABLE:
            raise CustomException(msg="外部数据源仅支持飞书多维表格类型", code=RET.PARAMERR.code)
        domain = str(payload.get("domain", row.domain))
        provider = str(payload.get("provider", row.provider))
        base_token = payload.get("base_token", row.base_token)
        table_id = payload.get("table_id", row.table_id)
        view_id = payload.get("view_id", row.view_id)
        enabled = bool(payload.get("enabled", row.enabled))
        is_primary = bool(payload.get("is_primary", row.is_primary))
        field_mapping = payload.get("field_mapping", row.field_mapping)
        self._validate_source_payload(
            domain=domain,
            provider=provider,
            base_token=base_token,
            table_id=table_id,
            view_id=view_id,
            enabled=enabled,
            is_primary=is_primary,
            field_mapping=field_mapping,
        )
        coordinate_changed = any(
            payload.get(key, getattr(row, key)) != getattr(row, key)
            for key in ("base_token", "table_id", "view_id", "field_mapping")
        )
        if is_primary and not row.is_builtin:
            await self._clear_primary(domain)
            await self.db.flush()
        for key, value in payload.items():
            setattr(row, key, value)
        if coordinate_changed:
            row.revision += 1
            row.last_success_at = None
            row.last_error = None
        await self.db.flush()
        return DataSourceOutSchema.model_validate(row)

    async def _source_or_404(self, source_id: int) -> DataSourceModel:
        row = await self.db.scalar(
            select(DataSourceModel).where(
                DataSourceModel.id == source_id,
                DataSourceModel.is_deleted.is_(False),
            )
        )
        if row is None:
            raise CustomException(msg="数据源不存在", code=RET.NOT_FOUND.code)
        return row

    async def source_delete(self, source_id: int) -> None:
        row = await self._source_or_404(source_id)
        if row.is_builtin:
            raise CustomException(msg="系统内置数据源不允许删除", code=RET.PARAMERR.code)
        row.is_deleted = True
        row.deleted_time = now_utc()
        row.deleted_id = self.auth.user.id
        await self.db.flush()

    async def source_validate(self, source_id: int) -> DataSourceValidationOutSchema:
        row = await self._source_or_404(source_id)
        if row.provider == PROVIDER_INTERNAL:
            result = await self._build_metrics(row.domain)
            return DataSourceValidationOutSchema(
                valid=True,
                record_count=result.record_count,
                message=f"内置数据域读取成功，共 {result.record_count} 条主记录",
            )
        if row.provider == PROVIDER_FEISHU_PUSH:
            result = await self._build_metrics(row.domain)
            return DataSourceValidationOutSchema(
                valid=result.record_count > 0,
                record_count=result.record_count,
                message="飞书组织镜像读取成功" if result.record_count > 0 else (result.error or "尚无飞书组织同步批次"),
            )
        if not (settings.FEISHU_APP_ID and settings.FEISHU_APP_SECRET):
            return DataSourceValidationOutSchema(
                valid=False,
                record_count=0,
                message="飞书应用凭证未配置（FEISHU_APP_ID / FEISHU_APP_SECRET），暂不能连接多维表格",
            )
        return DataSourceValidationOutSchema(
            valid=False,
            record_count=0,
            message="飞书应用凭证已配置，但多维表格连接能力将在 Phase 2 启用；当前仅保存配置",
        )
