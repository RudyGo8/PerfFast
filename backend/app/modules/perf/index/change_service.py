"""指标变更审批 · 业务编排。

实现旧系统 `index-change-approval.service.ts` 的三轮状态机与终态落地：
1. 提交：`pending_ops`，第 1 轮；
2. 通过：总裁办运营 → 分管 EMT → COO，末轮通过后写指标库；
3. 驳回：任一环节直接终态 `rejected`，候选收录单同步驳回。

审批动作按 `(id, current_round)` 校验并发：请求里的 `round` 与库内不一致即拒绝，
避免两个审批人同时点通过导致跳轮。
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import RET
from app.core.base_schema import AuthSchema, PageResultSchema
from app.core.exceptions import CustomException
from app.modules.perf.org.scope import get_user_role_codes
from app.modules.system.dept.model import DeptModel

from .constants import (
    CHANGE_ACTIVE_STATUSES,
    CHANGE_CREATE,
    CHANGE_DELETE,
    CHANGE_UPDATE,
    INDEX_CODE_SEQ_WIDTH,
    ROUND_NAME,
    ROUND_ROLE,
    STATUS_APPROVED,
    STATUS_PENDING_COO,
    STATUS_PENDING_EMT,
    STATUS_PENDING_OPS,
    STATUS_REJECTED,
    index_code_prefix,
    normalize_index_type,
)
from .model import IndexChangeModel, IndexCodeSequenceModel, IndexLibraryDeptModel, IndexLibraryModel, IndexLibraryVersionModel
from .schema import IndexChangeOutSchema, IndexChangeQueryParam

# 审批轮次写入的字段前缀
_ROUND_FIELDS = {
    1: ("ops_approver_id", "ops_approver_name", "ops_approved_at", "ops_reject_reason"),
    2: ("emt_approver_id", "emt_approver_name", "emt_approved_at", "emt_reject_reason"),
    3: ("coo_approver_id", "coo_approver_name", "coo_approved_at", "coo_reject_reason"),
}


def _now() -> datetime:
    return datetime.now(UTC)


async def allocate_index_code(db: AsyncSession, index_type: str) -> str:
    """按指标类型分配编号（前缀 + 3 位流水），提交申请时调用。

    并发安全来自数据库本身：编号流水表按前缀单行，PostgreSQL/SQLite 走
    ``INSERT ... ON CONFLICT DO UPDATE ... RETURNING``，其它方言用
    ``SELECT ... FOR UPDATE`` + ``UPDATE``（同 Frappe `tabSeries`）。
    流水只增不减：申请驳回、指标废弃都不回退，编号不复用。
    """
    prefix = index_code_prefix(index_type)
    while True:
        sequence = await _next_code_sequence(db, prefix)
        code = f"{prefix}{sequence:0{INDEX_CODE_SEQ_WIDTH}d}"
        # 兜底：流水表落后于存量编号（历史导入/人工维护）时跳过已占用编号
        taken = await db.scalar(select(IndexLibraryModel.id).where(IndexLibraryModel.code == code).limit(1))
        if taken is None:
            return code


async def _next_code_sequence(db: AsyncSession, prefix: str) -> int:
    """取下一个流水号；同一前缀的并发取号由数据库串行化。"""
    dialect = db.get_bind().dialect.name
    if dialect == "postgresql":
        from sqlalchemy.dialects.postgresql import insert as dialect_insert
    elif dialect == "sqlite":
        from sqlalchemy.dialects.sqlite import insert as dialect_insert
    else:
        dialect_insert = None

    if dialect_insert is not None:
        statement = (
            dialect_insert(IndexCodeSequenceModel)
            .values(prefix=prefix, current_value=1)
            .on_conflict_do_update(
                index_elements=[IndexCodeSequenceModel.prefix],
                set_={"current_value": IndexCodeSequenceModel.current_value + 1},
            )
            .returning(IndexCodeSequenceModel.current_value)
        )
        return int(await db.scalar(statement) or 0)

    statement = select(IndexCodeSequenceModel).where(IndexCodeSequenceModel.prefix == prefix).with_for_update()
    row = (await db.execute(statement)).scalars().first()
    if row is None:
        try:
            async with db.begin_nested():
                db.add(IndexCodeSequenceModel(prefix=prefix, current_value=1))
                await db.flush()
            return 1
        except IntegrityError:
            # 并发首次取号：对方已插入流水行，锁住它后继续自增
            row = (await db.execute(statement)).scalars().first()
    if row is None:
        raise CustomException(msg="指标编号分配失败，请重试", code=RET.SERVERERR.code)
    row.current_value += 1
    await db.flush()
    return row.current_value


def index_snapshot(index: IndexLibraryModel, dept_ids: list[int]) -> dict[str, Any]:
    """指标快照：变更单 before/after 与版本记录的公共结构（键名沿用旧系统 camelCase）。"""
    return {
        "name": index.name,
        "code": index.code,
        "indexType": normalize_index_type(index.index_type),
        "attribute": index.attribute,
        "category": index.category,
        "depts": index.depts,
        "deptIds": dept_ids,
        "dataSourceId": index.source_dept_id,
        "definition": index.definition,
        "targetRef": index.target_ref,
        "history": index.history,
        "status": index.status,
        "version": index.version,
    }


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def index_version_snapshot(
    index: IndexLibraryModel,
    dept_pairs: list[tuple[int, str]],
    source_dept_name: str | None,
    *,
    captured_at: datetime | None = None,
) -> dict[str, Any]:
    """版本快照：完整指标字段 + 部门关联 + 取数源；键名沿用旧系统 camelCase。"""
    return {
        "uuid": index.uuid,
        "name": index.name,
        "code": index.code,
        "indexType": normalize_index_type(index.index_type),
        "attribute": index.attribute,
        "category": index.category,
        "depts": index.depts,
        "deptsTruncated": index.depts_truncated,
        "deptIds": [dept_id for dept_id, _ in dept_pairs],
        "deptNames": [name for _, name in dept_pairs],
        "dataSourceId": index.source_dept_id,
        "dataSourceName": source_dept_name,
        "definition": index.definition,
        "targetRef": index.target_ref,
        "history": index.history,
        "status": index.status,
        "version": index.version,
        "effectiveAt": _iso(index.effective_at),
        "expiredAt": _iso(index.expired_at),
        "creatorId": index.creator_id,
        "creatorName": index.creator_name,
        "sortOrder": index.sort_order,
        "capturedAt": (captured_at or _now()).isoformat(),
    }


def build_change_description(before: dict[str, Any] | None, after: dict[str, Any]) -> dict[str, Any] | None:
    """OpenMetadata 风格差异：fieldsAdded / fieldsUpdated / fieldsDeleted。"""
    if before is None:
        return None
    added: list[dict[str, Any]] = []
    updated: list[dict[str, Any]] = []
    deleted: list[dict[str, Any]] = []
    for key in sorted(set(before) | set(after)):
        if key == "capturedAt":
            continue
        if key not in before:
            added.append({"name": key, "newValue": after.get(key)})
        elif key not in after:
            deleted.append({"name": key, "oldValue": before.get(key)})
        elif before.get(key) != after.get(key):
            updated.append({"name": key, "oldValue": before.get(key), "newValue": after.get(key)})
    return {
        "previousVersion": before.get("version"),
        "fieldsAdded": added,
        "fieldsUpdated": updated,
        "fieldsDeleted": deleted,
    }


async def create_change_record(
    db: AsyncSession,
    *,
    applicant_id: int | None,
    applicant_name: str | None,
    change_type: str,
    index_name: str | None,
    before_data: dict[str, Any] | None = None,
    after_data: dict[str, Any] | None = None,
    index_id: int | None = None,
    is_pending_inclusion: bool = False,
    total_rounds: int = 3,
    status: str = STATUS_PENDING_OPS,
    applied_at: datetime | None = None,
    source_uuid: str | None = None,
    base_version: int | None = None,
) -> IndexChangeModel:
    """创建审批单（新增/修改/删除申请与候选收录共用）。"""
    obj = IndexChangeModel(
        change_type=change_type,
        index_id=index_id,
        index_name=index_name,
        before_data=before_data,
        after_data=after_data,
        status=status,
        base_version=base_version,
        current_round=1,
        total_rounds=total_rounds,
        is_pending_inclusion=is_pending_inclusion,
        applied_at=applied_at,
        applicant_id=applicant_id,
        applicant_name=applicant_name,
        created_id=applicant_id,
        updated_id=applicant_id,
    )
    if source_uuid:
        obj.uuid = source_uuid
    db.add(obj)
    await db.flush()
    await db.refresh(obj)
    return obj


async def validate_index_depts(db: AsyncSession, dept_ids: list[int]) -> list[str]:
    """校验推荐应用组织：只能选一级部门；空值表示通用。返回按 ID 排序的部门名称。"""
    if not dept_ids:
        return []
    try:
        ids = sorted({int(dept_id) for dept_id in dept_ids})
    except (TypeError, ValueError) as exc:
        raise CustomException(msg="推荐应用组织包含无效部门", code=RET.PARAMERR.code) from exc
    rows = (
        await db.execute(
            select(DeptModel.id, DeptModel.name, DeptModel.parent_id).where(
                DeptModel.id.in_(ids),
                DeptModel.is_deleted.is_(False),  # noqa: E712
            )
        )
    ).all()
    found = {dept_id: (name, parent_id) for dept_id, name, parent_id in rows}
    missing = sorted(set(ids) - set(found))
    if missing:
        raise CustomException(msg=f"部门不存在: {missing}", code=RET.PARAMERR.code)
    nested = sorted(dept_id for dept_id, (_, parent_id) in found.items() if parent_id is not None)
    if nested:
        raise CustomException(msg=f"推荐应用组织仅支持一级部门: {nested}", code=RET.PARAMERR.code)
    return [found[dept_id][0] for dept_id in ids]


class IndexChangeService:
    """指标变更审批服务。"""

    def __init__(self, auth: AuthSchema, db: AsyncSession) -> None:
        self.auth = auth
        self.db = db

    async def page(
        self,
        page_no: int = 1,
        page_size: int = 10,
        search: IndexChangeQueryParam | None = None,
    ) -> PageResultSchema[IndexChangeOutSchema]:
        conditions = [IndexChangeModel.is_deleted.is_(False)]  # noqa: E712
        if search:
            if search.index_name:
                conditions.append(IndexChangeModel.index_name.ilike(f"%{search.index_name}%"))
            if search.change_type:
                conditions.append(IndexChangeModel.change_type == search.change_type)
            if search.status:
                conditions.append(IndexChangeModel.status == search.status)
            if search.is_pending_inclusion is not None:
                conditions.append(IndexChangeModel.is_pending_inclusion.is_(search.is_pending_inclusion))
            if search.applicant_name:
                conditions.append(IndexChangeModel.applicant_name.ilike(f"%{search.applicant_name}%"))

        total = (await self.db.execute(select(func.count()).select_from(IndexChangeModel).where(*conditions))).scalar() or 0
        stmt = select(IndexChangeModel).where(*conditions).order_by(IndexChangeModel.created_time.desc(), IndexChangeModel.id.desc()).offset((page_no - 1) * page_size).limit(page_size)
        rows = (await self.db.execute(stmt)).scalars().all()
        return PageResultSchema[IndexChangeOutSchema](
            page_no=page_no,
            page_size=page_size,
            total=total,
            has_next=page_no * page_size < total,
            items=[IndexChangeOutSchema.model_validate(row) for row in rows],
        )

    async def detail(self, id: int) -> IndexChangeOutSchema:
        obj = await self._get_or_404(id)
        return IndexChangeOutSchema.model_validate(obj)

    async def approve(self, id: int, round_no: int | None) -> IndexChangeOutSchema:
        """审批通过并推进轮次；末轮通过后在当前事务内落地指标库。

        终态 `approved` 的重复请求直接返回原审批单：同一申请重复落地幂等，
        不会重复生成版本或指标。
        """
        obj = await self._get_or_404(id, for_update=True)
        if obj.status == STATUS_APPROVED:
            return IndexChangeOutSchema.model_validate(obj)
        if obj.status not in CHANGE_ACTIVE_STATUSES:
            raise CustomException(msg="当前状态不允许审批", code=RET.CONFLICT.code)
        self._assert_round(obj, round_no)

        current_round = obj.current_round
        await self._assert_approver(current_round)
        now = _now()
        id_field, name_field, at_field, _ = _ROUND_FIELDS[current_round]
        setattr(obj, id_field, self.auth.user.id)
        setattr(obj, name_field, self.auth.user.name)
        setattr(obj, at_field, now)

        if current_round >= obj.total_rounds:
            obj.status = STATUS_APPROVED
            await self._apply_approved(obj)
        else:
            obj.current_round = current_round + 1
            obj.status = STATUS_PENDING_EMT if obj.current_round == 2 else STATUS_PENDING_COO

        obj.updated_id = self.auth.user.id
        await self.db.flush()
        await self.db.refresh(obj)
        return IndexChangeOutSchema.model_validate(obj)

    async def reject(self, id: int, round_no: int | None, reason: str) -> IndexChangeOutSchema:
        """审批驳回：直接终态，候选收录单保持同一行（状态转 rejected）。"""
        obj = await self._get_or_404(id, for_update=True)
        if obj.status not in CHANGE_ACTIVE_STATUSES:
            raise CustomException(msg="当前状态不允许审批", code=RET.CONFLICT.code)
        self._assert_round(obj, round_no)

        current_round = obj.current_round
        await self._assert_approver(current_round)
        id_field, name_field, _, reason_field = _ROUND_FIELDS[current_round]
        setattr(obj, id_field, self.auth.user.id)
        setattr(obj, name_field, self.auth.user.name)
        setattr(obj, reason_field, reason)
        obj.status = STATUS_REJECTED
        obj.updated_id = self.auth.user.id
        await self.db.flush()
        await self.db.refresh(obj)
        return IndexChangeOutSchema.model_validate(obj)

    # ------------------------------------------------------------------ #
    # 审批辅助
    # ------------------------------------------------------------------ #
    async def _get_or_404(self, id: int, for_update: bool = False) -> IndexChangeModel:
        stmt = select(IndexChangeModel).where(IndexChangeModel.id == id, IndexChangeModel.is_deleted.is_(False))  # noqa: E712
        if for_update:
            stmt = stmt.with_for_update()
        obj = (await self.db.execute(stmt)).scalars().first()
        if obj is None:
            raise CustomException(msg="审批记录不存在", code=RET.NOT_FOUND.code)
        return obj

    @staticmethod
    def _assert_round(obj: IndexChangeModel, round_no: int | None) -> None:
        """请求携带的轮次必须与库内一致，防止基于旧页面重复审批。"""
        if round_no is not None and round_no != obj.current_round:
            raise CustomException(
                msg=f"当前审批轮次为第 {obj.current_round} 轮，请刷新后重试",
                code=RET.CONFLICT.code,
            )
        if obj.current_round not in ROUND_ROLE:
            raise CustomException(msg="审批轮次异常", code=RET.CONFLICT.code)

    async def _assert_approver(self, current_round: int) -> None:
        """校验当前轮次的业务职责；管理员也不能代行审批。"""
        roles = await get_user_role_codes(self.auth, self.db)
        required = ROUND_ROLE[current_round]
        if required not in roles:
            raise CustomException(msg=f"您没有{ROUND_NAME[current_round]}权限", code=RET.FORBIDDEN.code)

    # ------------------------------------------------------------------ #
    # 终态落地
    # ------------------------------------------------------------------ #
    async def _apply_approved(self, obj: IndexChangeModel) -> None:
        """审批通过后的幂等副作用：写指标库 / 更新指标 / 停用指标 / 收录候选。"""
        if obj.is_pending_inclusion:
            await self._apply_inclusion(obj)
        elif obj.change_type == CHANGE_CREATE:
            await self._apply_create(obj)
        elif obj.change_type == CHANGE_UPDATE:
            await self._apply_update(obj)
        elif obj.change_type == CHANGE_DELETE:
            await self._apply_delete(obj)
        else:
            raise CustomException(msg=f"未知变更类型：{obj.change_type}", code=RET.BAD_REQUEST.code)

    async def _apply_create(self, obj: IndexChangeModel) -> None:
        """新增落地：每张审批单生成独立指标，不按名称合并（同名是不同指标）。"""
        after = obj.after_data or {}
        name = str(after.get("name") or obj.index_name or "").strip()
        if not name:
            raise CustomException(msg="审批单缺少指标名称，无法落地", code=RET.BAD_REQUEST.code)

        index_type = normalize_index_type(str(after.get("indexType") or ""))
        source_dept_id, source_dept_name = await self._resolve_source_dept(after)
        now = _now()
        index = IndexLibraryModel(
            name=name,
            code=await self._reserved_or_new_code(after, index_type),
            index_type=index_type,
            attribute=after.get("attribute"),
            category=str(after.get("category") or "未分类"),
            source_dept_id=source_dept_id,
            definition=after.get("definition"),
            target_ref=after.get("targetRef"),
            history=after.get("history"),
            status=int(after.get("status") if after.get("status") is not None else 0),
            version=1,
            effective_at=now,
            sort_order=await self._next_sort_order(),
            creator_id=obj.applicant_id,
            creator_name=obj.applicant_name,
            created_id=obj.applicant_id,
            updated_id=self.auth.user.id,
        )
        self.db.add(index)
        await self.db.flush()
        await self._sync_depts(index, after.get("deptIds"))
        obj.index_id = index.id
        await self._write_version(index, obj, CHANGE_CREATE, now, source_dept_name)

    async def _apply_update(self, obj: IndexChangeModel) -> None:
        """修改落地：校验基准版本、锁定指标行；类型锁定，状态/生效/失效时间不由申请单改写。"""
        index = await self._get_index_or_404(obj.index_id, for_update=True)
        self._assert_base_version(obj, index)
        before_snapshot = await self._previous_version_snapshot(index)
        after = obj.after_data or {}
        for field, column in (
            ("name", "name"),
            ("category", "category"),
            ("definition", "definition"),
            ("targetRef", "target_ref"),
            ("history", "history"),
        ):
            if field in after:
                setattr(index, column, after[field])
        if "attribute" in after:
            index.attribute = after["attribute"]
        if "dataSourceId" in after:
            source_dept_id, source_dept_name = await self._resolve_source_dept(after)
            index.source_dept_id = source_dept_id
        else:
            source_dept_name = None
        if "deptIds" in after:
            await self._sync_depts(index, after.get("deptIds"))
        now = _now()
        index.version += 1
        index.updated_id = self.auth.user.id
        await self.db.flush()
        await self._write_version(index, obj, CHANGE_UPDATE, now, source_dept_name, before_snapshot=before_snapshot)

    async def _apply_delete(self, obj: IndexChangeModel) -> None:
        """废弃落地：逻辑失效，保留历史指标与版本；基准版本不符时拒绝覆盖。"""
        index = await self._get_index_or_404(obj.index_id, for_update=True)
        self._assert_base_version(obj, index)
        before_snapshot = await self._previous_version_snapshot(index)
        now = _now()
        index.status = 1
        index.expired_at = now
        index.version += 1
        index.updated_id = self.auth.user.id
        await self.db.flush()
        await self._write_version(index, obj, CHANGE_DELETE, now, before_snapshot=before_snapshot)

    async def _apply_inclusion(self, obj: IndexChangeModel) -> None:
        """待确认指标收录：通过后落指标库并回填 index_id；同名候选也是独立指标。"""
        after = obj.after_data or {}
        name = str(after.get("name") or obj.index_name or "").strip()
        if not name:
            raise CustomException(msg="候选缺少指标名称，无法收录", code=RET.BAD_REQUEST.code)

        source = after.get("sourceContractName") or after.get("sourceDeptName") or "未知"
        history = f"由待确认指标库收录，来源：{source}"
        index_type = normalize_index_type(str(after.get("indexType") or ""))
        source_dept_id, source_dept_name = await self._resolve_source_dept(after)
        now = _now()
        index = IndexLibraryModel(
            name=name,
            code=await self._reserved_or_new_code(after, index_type),
            index_type=index_type,
            attribute=after.get("attribute"),
            category=str(after.get("category") or "未分类"),
            source_dept_id=source_dept_id,
            definition=after.get("definition") or after.get("measurementDimension") or "",
            target_ref=after.get("annualTargetValue") or "",
            history=history,
            status=0,
            version=1,
            effective_at=now,
            sort_order=await self._next_sort_order(),
            creator_id=obj.applicant_id,
            creator_name=obj.applicant_name or after.get("creatorName"),
            created_id=obj.applicant_id,
            updated_id=self.auth.user.id,
        )
        self.db.add(index)
        await self.db.flush()
        obj.index_id = index.id
        await self._write_version(index, obj, CHANGE_CREATE, now, source_dept_name, reason="待确认指标收录")

    async def _resolve_source_dept(self, after: dict[str, Any]) -> tuple[int | None, str | None]:
        """取数源部门：审批期间部门可能被删除，落库前重新校验，失效则置空。"""
        raw_id = after.get("dataSourceId")
        if raw_id is None:
            return None, None
        try:
            dept_id = int(raw_id)
        except (TypeError, ValueError):
            return None, None
        name = await self.db.scalar(
            select(DeptModel.name).where(DeptModel.id == dept_id, DeptModel.is_deleted.is_(False))  # noqa: E712
        )
        return (dept_id, name) if name else (None, None)

    async def _write_version(
        self,
        index: IndexLibraryModel,
        obj: IndexChangeModel,
        change_type: str,
        effective_from: datetime,
        source_dept_name: str | None = None,
        *,
        before_snapshot: dict[str, Any] | None = None,
        reason: str | None = None,
    ) -> IndexLibraryVersionModel:
        """写不可变版本行：版本号取指标当前版本，调用前必须已把 `version` 推进到目标值。

        `(index_id, version)` 唯一约束 + 同一申请复用检查共同保证重复落地幂等。
        """
        existing = await self.db.scalar(
            select(IndexLibraryVersionModel).where(
                IndexLibraryVersionModel.index_id == index.id,
                IndexLibraryVersionModel.version == index.version,
            )
        )
        if existing is not None:
            if existing.change_id == obj.id:
                return existing
            raise CustomException(msg="指标版本已被其他变更占用，请刷新后重试", code=RET.CONFLICT.code)

        dept_pairs = [
            (dept_id, name)
            for dept_id, name in (
                await self.db.execute(
                    select(IndexLibraryDeptModel.dept_id, DeptModel.name)
                    .join(DeptModel, DeptModel.id == IndexLibraryDeptModel.dept_id)
                    .where(IndexLibraryDeptModel.index_id == index.id)
                    .order_by(IndexLibraryDeptModel.dept_id)
                )
            ).all()
        ]
        if source_dept_name is None and index.source_dept_id is not None:
            source_dept_name = await self.db.scalar(select(DeptModel.name).where(DeptModel.id == index.source_dept_id))
        snapshot = index_version_snapshot(index, dept_pairs, source_dept_name)
        if before_snapshot is None and change_type in (CHANGE_UPDATE, CHANGE_DELETE) and isinstance(obj.before_data, dict):
            # 存量指标没有历史版本时，退化为申请提交时的变更前快照
            before_snapshot = obj.before_data
        change_reason = str((obj.after_data or {}).get("changeReason") or reason or "").strip()
        if not change_reason:
            change_reason = {
                CHANGE_CREATE: "新增指标",
                CHANGE_UPDATE: "指标变更",
                CHANGE_DELETE: "指标废弃",
            }[change_type]
        row = IndexLibraryVersionModel(
            index_id=index.id,
            version=index.version,
            change_id=obj.id,
            change_type=change_type,
            snapshot=snapshot,
            before_snapshot=before_snapshot,
            diff=build_change_description(before_snapshot, snapshot),
            change_reason=change_reason,
            operator_id=self.auth.user.id,
            operator_name=self.auth.user.name,
            effective_from=effective_from,
        )
        self.db.add(row)
        await self.db.flush()
        return row

    async def _previous_version_snapshot(self, index: IndexLibraryModel) -> dict[str, Any] | None:
        """落地前的当前版本快照（调用时 `index.version` 尚未 +1），用作 before_snapshot。"""
        snapshot = await self.db.scalar(
            select(IndexLibraryVersionModel.snapshot)
            .where(
                IndexLibraryVersionModel.index_id == index.id,
                IndexLibraryVersionModel.version == index.version,
            )
            .limit(1)
        )
        return snapshot if isinstance(snapshot, dict) else None

    @staticmethod
    def _assert_base_version(obj: IndexChangeModel, index: IndexLibraryModel) -> None:
        """申请基准版本必须等于指标当前版本，防止旧申请覆盖新版本。"""
        if obj.base_version is not None and index.version != obj.base_version:
            raise CustomException(
                msg=f"指标已更新到 V{index.version}，当前申请基于 V{obj.base_version}，请驳回后重新发起",
                code=RET.CONFLICT.code,
            )

    async def _reserved_or_new_code(self, after: dict[str, Any], index_type: str) -> str:
        """优先复用提交申请时预留的编号；旧在途申请（无编号）落地时补分配。"""
        code = str(after.get("code") or "").strip()
        if code and code.startswith(index_code_prefix(index_type)):
            return code
        return await allocate_index_code(self.db, index_type)

    async def _get_index_or_404(self, index_id: int | None, *, for_update: bool = False) -> IndexLibraryModel:
        if index_id is None:
            raise CustomException(msg="审批单缺少指标关联，无法落地", code=RET.BAD_REQUEST.code)
        stmt = select(IndexLibraryModel).where(
            IndexLibraryModel.id == index_id,
            IndexLibraryModel.is_deleted.is_(False),  # noqa: E712
        )
        if for_update:
            stmt = stmt.with_for_update()
        index = (await self.db.execute(stmt)).scalars().first()
        if index is None:
            raise CustomException(msg="指标不存在或已删除", code=RET.NOT_FOUND.code)
        return index

    async def _next_sort_order(self) -> int:
        max_order = (await self.db.execute(select(func.max(IndexLibraryModel.sort_order)))).scalar() or 0
        return int(max_order) + 1

    async def _sync_depts(self, index: IndexLibraryModel, dept_ids: Any) -> None:
        """全量替换指标适用范围，并把部门名称写入 `depts` 原文快照。"""
        if dept_ids is None:
            return
        names = await validate_index_depts(self.db, list(dept_ids))
        ids = sorted({int(dept_id) for dept_id in dept_ids})

        await self.db.execute(delete(IndexLibraryDeptModel).where(IndexLibraryDeptModel.index_id == index.id))
        for dept_id in ids:
            self.db.add(IndexLibraryDeptModel(index_id=index.id, dept_id=dept_id))
        index.depts = "、".join(names) if names else None
        index.depts_truncated = False


__all__ = ["IndexChangeService", "allocate_index_code", "create_change_record", "index_snapshot", "validate_index_depts"]
