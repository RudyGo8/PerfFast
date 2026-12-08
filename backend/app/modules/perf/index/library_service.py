"""指标库 · 业务编排。

指标新增/修改/删除都**不直接落库**，而是生成 `biz_index_change` 审批单，
由指标变更审批页按三轮流程通过后才写入指标库（复刻旧系统口径）。
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import RET
from app.core.admin import has_admin_privilege
from app.core.base_schema import AuthSchema, PageResultSchema
from app.core.exceptions import CustomException
from app.modules.perf.audit.audit_service import record_audit_log
from app.modules.perf.constants import AUDIT_MODULE_INDEX, AUDIT_TYPE_EXPORT
from app.modules.perf.org.model import DeptProfileModel
from app.modules.system.dept.model import DeptModel
from app.utils.excel_util import ExcelUtil

from .change_service import (
    acquire_transaction_lock,
    allocate_index_code,
    applicant_identity,
    apply_direct_change,
    create_change_record,
    current_period_id,
    index_change_read_conditions,
    index_snapshot,
    request_fingerprint,
    resolve_responsible_dept,
    validate_index_depts,
    validate_required_fields,
    validate_source_dept,
)
from .constants import (
    CHANGE_ACTIVE_STATUSES,
    CHANGE_CREATE,
    CHANGE_DELETE,
    CHANGE_UPDATE,
    INDEX_ATTRIBUTES,
    INDEX_DEPTS_GENERAL,
    INDEX_TYPES,
    STATUS_APPROVED,
    STATUS_PENDING_WORKFLOW,
    WORKFLOW_SCENE_CREATE,
    WORKFLOW_SCENE_DELETE,
    WORKFLOW_SCENE_UPDATE,
    index_type_filter_values,
    normalize_index_name,
    normalize_index_type,
)
from .model import IndexChangeModel, IndexLibraryDeptModel, IndexLibraryModel, IndexLibraryVersionModel
from .schema import (
    IndexChangeOutSchema,
    IndexContractRefSchema,
    IndexCreateSchema,
    IndexDeptOption,
    IndexDuplicateApplication,
    IndexDuplicateItem,
    IndexDuplicateOutSchema,
    IndexMetaItem,
    IndexMetaOutSchema,
    IndexOutSchema,
    IndexQueryParam,
    IndexUpdateSchema,
    IndexVersionOutSchema,
)
from .workflow_adapter import (
    approval_round_count,
    require_index_workflow,
    start_index_change_workflow,
)

EXPORT_ROW_LIMIT = 20000

# 列表与导出共用的排序，页面顺序与台账顺序保持一致
_LIBRARY_ORDER = (
    IndexLibraryModel.sort_order.asc(),
    IndexLibraryModel.name.asc(),
    IndexLibraryModel.id.asc(),
)


def usable_index_conditions(now: datetime):
    """指标可被新业务引用的统一 SQL 条件。"""
    return (
        IndexLibraryModel.is_deleted.is_(False),
        IndexLibraryModel.status == 0,
        or_(IndexLibraryModel.effective_at.is_(None), IndexLibraryModel.effective_at <= now),
        or_(IndexLibraryModel.expired_at.is_(None), IndexLibraryModel.expired_at > now),
    )


class IndexLibraryService:
    """指标库查询与变更申请。"""

    def __init__(self, auth: AuthSchema, db: AsyncSession) -> None:
        self.auth = auth
        self.db = db

    def _conditions(self, search: IndexQueryParam | None) -> list[Any]:
        """列表与导出共用的筛选条件，保证台账与页面口径一致。"""
        conditions = [IndexLibraryModel.is_deleted.is_(False)]  # noqa: E712
        if search:
            if search.keyword:
                # 关键词统一命中名称/编号/定义，合约选指标与指标库列表共用一套口径
                keyword = f"%{search.keyword}%"
                conditions.append(
                    or_(
                        IndexLibraryModel.name.ilike(keyword),
                        IndexLibraryModel.code.ilike(keyword),
                        IndexLibraryModel.definition.ilike(keyword),
                    )
                )
            if search.name:
                conditions.append(IndexLibraryModel.name.ilike(f"%{search.name}%"))
            if search.code:
                conditions.append(IndexLibraryModel.code.ilike(f"%{search.code}%"))
            if search.index_type:
                # 简称与旧全称都命中（旧库仍存「团队管理与个人成长指标」）
                conditions.append(IndexLibraryModel.index_type.in_(index_type_filter_values(search.index_type)))
            if search.attribute_unset:
                # 「未设默认」：属性为空（历史数据可能落空串，一并算未设置）
                conditions.append(
                    or_(IndexLibraryModel.attribute.is_(None), IndexLibraryModel.attribute == "")
                )
            elif search.attribute:
                conditions.append(IndexLibraryModel.attribute == search.attribute)
            if search.category:
                conditions.append(IndexLibraryModel.category == search.category)
            if search.status is not None:
                conditions.append(IndexLibraryModel.status == search.status)
            if search.usable:
                # 可选口径：启用且在生效期内（ERPNext disabled 语义：停用项不进入新单据选择）
                conditions.extend(usable_index_conditions(datetime.now(UTC))[1:])
            if search.dept_id is not None:
                # 推荐应用组织为空 = 通用，适用于全部部门，按部门筛选时一并命中
                conditions.append(
                    or_(
                        IndexLibraryModel.id.in_(select(IndexLibraryDeptModel.index_id).where(IndexLibraryDeptModel.dept_id == search.dept_id)),
                        IndexLibraryModel.depts.is_(None),
                        IndexLibraryModel.depts == INDEX_DEPTS_GENERAL,
                    )
                )
            if search.source_dept_id is not None:
                conditions.append(IndexLibraryModel.source_dept_id == search.source_dept_id)
        return conditions

    async def page(
        self,
        page_no: int = 1,
        page_size: int = 10,
        search: IndexQueryParam | None = None,
    ) -> PageResultSchema[IndexOutSchema]:
        conditions = self._conditions(search)
        total = (await self.db.execute(select(func.count()).select_from(IndexLibraryModel).where(*conditions))).scalar() or 0
        stmt = (
            select(IndexLibraryModel)
            .where(*conditions)
            .order_by(*_LIBRARY_ORDER)
            .offset((page_no - 1) * page_size)
            .limit(page_size)
        )
        rows = (await self.db.execute(stmt)).scalars().all()
        return PageResultSchema[IndexOutSchema](
            page_no=page_no,
            page_size=page_size,
            total=total,
            has_next=page_no * page_size < total,
            items=await self._to_out_list(rows),
        )

    async def export_list(self, search: IndexQueryParam | None = None) -> bytes:
        """按当前筛选条件导出指标台账（xlsx，最多 `EXPORT_ROW_LIMIT` 行）。"""
        rows = (
            await self.db.execute(
                select(IndexLibraryModel)
                .where(*self._conditions(search))
                .order_by(*_LIBRARY_ORDER)
                .limit(EXPORT_ROW_LIMIT)
            )
        ).scalars().all()
        if not rows:
            raise CustomException(msg="当前条件下没有可导出的指标", code=RET.NOT_FOUND.code)

        items = await self._to_out_list(rows)
        data: list[dict[str, Any]] = [
            {
                "code": item.code or "",
                "name": item.name,
                "index_type": item.index_type,
                "attribute": item.attribute or "",
                "depts": item.depts or "",
                "source_dept_name": item.source_dept_name or "",
                "usage_count": item.usage_count,
                "status": "启用" if item.status == 0 else "停用",
                "effective_at": item.effective_at or "",
                "creator_name": item.creator_name or "",
                "version": f"v{item.version}",
                "definition": item.definition or "",
                "target_ref": item.target_ref or "",
                "history": item.history or "",
            }
            for item in items
        ]
        mapping = {
            "code": "指标编号",
            "name": "指标名称",
            "index_type": "指标类型",
            "attribute": "指标属性",
            "depts": "推荐应用组织",
            "source_dept_name": "取数源",
            "usage_count": "历史使用频次",
            "status": "状态",
            "effective_at": "生效时间",
            "creator_name": "创建人",
            "version": "版本",
            "definition": "指标定义与计算公式",
            "target_ref": "目标参考",
            "history": "历史沿革",
        }
        await record_audit_log(
            self.db,
            operator_id=self.auth.user.id if self.auth.user else None,
            operator_name=self.auth.user.name if self.auth.user else "",
            operation_module=AUDIT_MODULE_INDEX,
            operation_type=AUDIT_TYPE_EXPORT,
            target_type="index_library",
            target_name="指标台账",
            change_summary=f"导出指标台账 {len(items)} 条",
        )
        return await ExcelUtil.aexport_list2excel(list_data=data, mapping_dict=mapping)

    async def detail(self, id: int) -> IndexOutSchema:
        row = await self._get_or_404(id)
        items = await self._to_out_list([row])
        return items[0]

    async def contract_refs(self, id: int) -> list[IndexContractRefSchema]:
        """近两期经营合约引用明细（指标详情抽屉展示）。

        合约目标行同时存在自增 ID 与稳定 UUID 两种引用写法，两种都计入；
        按考核周期取引用该指标的最近两期，期内按合约更新时间倒序。
        """
        # 跨模块只读统计：与 `_usage_counts` 同样用局部导入，避免模块间循环依赖
        from app.modules.perf.contract.model import ContractModel, ContractTargetModel
        from app.modules.perf.period.model import PeriodModel

        index = await self._get_or_404(id)
        refs = [str(index.id)] + ([index.uuid] if index.uuid else [])
        rows = (
            await self.db.execute(
                select(
                    ContractModel.id,
                    ContractModel.dept_name,
                    ContractModel.sign_status,
                    ContractModel.updated_time,
                    PeriodModel.id.label("period_id"),
                    PeriodModel.period_code,
                    PeriodModel.name.label("period_name"),
                    PeriodModel.start_date,
                )
                .join(ContractTargetModel, ContractTargetModel.contract_id == ContractModel.id)
                .join(PeriodModel, PeriodModel.id == ContractModel.period_id)
                .where(
                    ContractTargetModel.index_library_id.in_(refs),
                    ContractTargetModel.is_deleted.is_(False),  # noqa: E712
                    ContractModel.is_deleted.is_(False),  # noqa: E712
                )
                .distinct()
                .order_by(PeriodModel.start_date.desc().nulls_last(), ContractModel.updated_time.desc())
            )
        ).all()

        recent_periods: list[int] = []
        for row in rows:
            if row.period_id not in recent_periods:
                recent_periods.append(row.period_id)
                if len(recent_periods) == 2:
                    break
        return [
            IndexContractRefSchema(
                contract_id=row.id,
                period_id=row.period_id,
                period_code=row.period_code,
                period_name=row.period_name,
                dept_name=row.dept_name,
                sign_status=row.sign_status,
                updated_time=row.updated_time,
            )
            for row in rows
            if row.period_id in recent_periods
        ]

    async def versions(self, id: int) -> list[IndexVersionOutSchema]:
        """指标版本历史（新版本在前），供指标详情抽屉与合约引用核对。"""
        await self._get_or_404(id)
        rows = (
            await self.db.execute(
                select(IndexLibraryVersionModel)
                .where(
                    IndexLibraryVersionModel.index_id == id,
                    IndexLibraryVersionModel.is_deleted.is_(False),  # noqa: E712
                )
                .order_by(IndexLibraryVersionModel.version.desc())
            )
        ).scalars().all()
        return [IndexVersionOutSchema.model_validate(row) for row in rows]

    async def _to_out_list(self, rows: list[IndexLibraryModel]) -> list[IndexOutSchema]:
        """批量补部门/取数源/使用频次，列表与详情共用，避免逐行查询。"""
        ids = [row.id for row in rows]
        dept_map = await self._dept_pairs_by_index(ids)
        source_names = await self._dept_name_map({row.source_dept_id for row in rows if row.source_dept_id})
        usage = await self._usage_counts(rows)
        return [
            IndexOutSchema.from_model(
                row,
                dept_map.get(row.id),
                source_dept_name=source_names.get(row.source_dept_id) if row.source_dept_id else None,
                usage_count=usage.get(row.id, 0),
            )
            for row in rows
        ]

    async def _usage_counts(self, rows: list[IndexLibraryModel]) -> dict[int, int]:
        """历史使用频次 = 已签约经营合约引用该指标的次数（导航P2「按合约定义使用次数抓取」）。"""
        if not rows:
            return {}
        # 跨模块只读统计：合约目标既可能存指标自增 ID，也可能存稳定 UUID，两者都计入。
        from app.modules.perf.contract.model import ContractModel, ContractTargetModel

        refs: dict[str, int] = {}
        for row in rows:
            refs[str(row.id)] = row.id
            if row.uuid:
                refs[row.uuid] = row.id
        # 同一合约可能同时用自增 ID / UUID 引用同一指标，先取去重对再按指标归并，
        # 保证「按已定稿合约去重」不会被引用形式重复计数。
        counted = (
            await self.db.execute(
                select(ContractTargetModel.contract_id, ContractTargetModel.index_library_id)
                .join(ContractModel, ContractModel.id == ContractTargetModel.contract_id)
                .where(
                    ContractTargetModel.index_library_id.in_(list(refs)),
                    ContractTargetModel.is_deleted.is_(False),  # noqa: E712
                    ContractModel.is_deleted.is_(False),  # noqa: E712
                    # 与 contract_service.SIGN_BOTH 一致：仅双方签署完成的合约计入使用次数
                    ContractModel.sign_status == "both_signed",
                )
                .distinct()
            )
        ).all()
        contracts_by_index: dict[int, set[int]] = {}
        for contract_id, ref in counted:
            index_id = refs.get(str(ref))
            if index_id is not None:
                contracts_by_index.setdefault(index_id, set()).add(contract_id)
        return {index_id: len(contract_ids) for index_id, contract_ids in contracts_by_index.items()}

    async def meta(self) -> IndexMetaOutSchema:
        """筛选/表单选项：4 类标准类型 + 库内分类 + 考核部门。"""
        raw_type_counts = (
            await self.db.execute(
                select(IndexLibraryModel.index_type, func.count())
                .where(IndexLibraryModel.is_deleted.is_(False), IndexLibraryModel.status == 0)  # noqa: E712
                .group_by(IndexLibraryModel.index_type)
            )
        ).all()
        type_counts: dict[str, int] = {}
        for raw_name, count in raw_type_counts:
            label = normalize_index_type(raw_name)
            type_counts[label] = type_counts.get(label, 0) + int(count)
        category_rows = (
            await self.db.execute(
                select(IndexLibraryModel.category, func.count())
                .where(IndexLibraryModel.is_deleted.is_(False), IndexLibraryModel.status == 0)  # noqa: E712
                .group_by(IndexLibraryModel.category)
                .order_by(func.count().desc(), IndexLibraryModel.category.asc())
            )
        ).all()
        dept_rows = (
            await self.db.execute(
                select(DeptModel.id, DeptModel.name)
                .join(DeptProfileModel, DeptProfileModel.dept_id == DeptModel.id)
                .where(
                    DeptModel.is_deleted.is_(False),  # noqa: E712
                    DeptModel.status == 0,
                    # 推荐应用组织只允许一级部门（取数源与推荐组织共用该选项）
                    DeptModel.parent_id.is_(None),
                )
                .order_by(DeptModel.id)
            )
        ).all()
        return IndexMetaOutSchema(
            types=[IndexMetaItem(label=name, count=int(type_counts.get(name, 0))) for name in INDEX_TYPES],
            attributes=list(INDEX_ATTRIBUTES),
            categories=[IndexMetaItem(label=category, count=int(count)) for category, count in category_rows],
            depts=[IndexDeptOption(value=dept_id, label=name) for dept_id, name in dept_rows],
        )

    async def create_application(self, data: IndexCreateSchema) -> IndexChangeOutSchema:
        """新增指标申请：查重 → 分配编号 → 提交审批，审批通过后按预留编号落库。

        - `request_id`：客户端幂等键，同一申请人重复提交且内容一致时返回原申请；
        - 同名指标：生效库内不允许重名，命中生效指标直接拒绝（已废弃不阻断），
          只能对已有指标发起变更；命中在途新增申请同样拒绝；
        - 管理员直接新增：需求明确的管理员业务路径，先留审批痕再按同一套幂等落地逻辑
          写入指标库，不启动流程；管理员切换到业务身份后仍按该身份的流程提交。
        """
        applicant_id = self.auth.user.id
        responsible_dept_id, responsible_dept_name = await resolve_responsible_dept(
            self.db, self.auth, data.responsible_dept_id
        )
        dept_names = await validate_index_depts(self.db, data.dept_ids)
        source_dept_name = await validate_source_dept(self.db, data.source_dept_id)
        period_id = await current_period_id(self.db)
        fingerprint = request_fingerprint(
            WORKFLOW_SCENE_CREATE,
            {
                "name": data.name,
                "index_type": data.index_type,
                "attribute": data.attribute,
                "category": data.category,
                "dept_ids": sorted(data.dept_ids),
                "source_dept_id": data.source_dept_id,
                "responsible_dept_id": responsible_dept_id,
                "definition": data.definition,
                "target_ref": data.target_ref,
                "history": data.history,
                "change_reason": data.change_reason,
            },
        )
        if data.request_id:
            await acquire_transaction_lock(self.db, f"perf:index:request:{applicant_id}:{data.request_id}")
            existing = await self._find_by_request_id(data.request_id)
            if existing is not None:
                self._assert_request_id_matches(existing, fingerprint)
                return await self._change_out(existing)

        name_norm = normalize_index_name(data.name)
        await acquire_transaction_lock(self.db, f"perf:index:name:{name_norm}")
        duplicate = await self._duplicate_snapshot(data.name)
        if duplicate.has_in_flight:
            raise CustomException(
                msg="该指标已有待审批的新增申请，请勿重复提交",
                code=RET.CONFLICT.code,
                data=duplicate.model_dump(),
            )
        if duplicate.matches:
            # 1207 评审口径：生效库内不允许重名（已废弃不阻断），同名只能对已有指标发起变更
            first = duplicate.matches[0]
            raise CustomException(
                msg=f"指标名称「{first.name}」（{first.code or '无编号'}）已存在生效指标，不能重复新增，请对已有指标发起变更",
                code=RET.CONFLICT.code,
                data=duplicate.model_dump(),
            )

        # 管理员直接新增不需要流程定义；普通申请在分配编号前就要求场景流程已配置。
        workflow = None if has_admin_privilege(self.auth) else await require_index_workflow(
            self.db, WORKFLOW_SCENE_CREATE
        )
        after: dict[str, Any] = {
            "code": await allocate_index_code(self.db, data.index_type),
            "name": data.name,
            "indexType": data.index_type,
            "attribute": data.attribute,
            "category": data.category or "未分类",
            "depts": "、".join(dept_names) if dept_names else None,
            "deptIds": data.dept_ids,
            "ownerDeptId": responsible_dept_id,
            "ownerDeptName": responsible_dept_name,
            "creatorId": applicant_id,
            "creatorName": self.auth.user.name,
            "dataSourceId": data.source_dept_id,
            "dataSourceName": source_dept_name,
            "definition": data.definition,
            "targetRef": data.target_ref,
            "history": data.history,
            "changeReason": data.change_reason,
        }
        validate_required_fields(after)
        applicant_dept_name, applicant_role_names, identity = await applicant_identity(self.db, self.auth)
        common = {
            "applicant_id": applicant_id,
            "applicant_name": self.auth.user.name,
            "change_type": CHANGE_CREATE,
            "index_name": data.name,
            "after_data": after,
            "applied_at": datetime.now(UTC),
            "name_norm": name_norm,
            "request_id": data.request_id,
            "request_fingerprint": fingerprint,
            "period_id": period_id,
            "responsible_dept_id": responsible_dept_id,
            "responsible_dept_name": responsible_dept_name,
            "index_creator_id": applicant_id,
            "index_creator_name": self.auth.user.name,
            "applicant_dept_name": applicant_dept_name,
            "applicant_role_names": applicant_role_names,
            "applicant_identity": identity,
        }
        if workflow is None:
            obj = await create_change_record(
                self.db,
                **common,
                total_rounds=0,
                current_round=0,
                status=STATUS_APPROVED,
                history_action="direct_create",
            )
            await apply_direct_change(self.db, self.auth, obj)
            await self.db.refresh(obj)
            return await self._change_out(obj)

        obj = await create_change_record(
            self.db,
            **common,
            total_rounds=approval_round_count(workflow[1]),
            status=STATUS_PENDING_WORKFLOW,
        )
        await start_index_change_workflow(
            self.db,
            self.auth,
            obj,
            definition_code=workflow[0].code,
            dept_id=responsible_dept_id,
            period_id=period_id,
        )
        return await self._change_out(obj)

    async def update_application(self, id: int, data: IndexUpdateSchema) -> IndexChangeOutSchema:
        """修改指标申请：before/after 双快照，审批通过后按 after 覆盖。"""
        applicant_id = self.auth.user.id
        payload = data.model_dump(exclude_unset=True)
        fingerprint_payload = {
            key: value for key, value in payload.items() if key != "request_id"
        }
        if "dept_ids" in fingerprint_payload and fingerprint_payload["dept_ids"] is not None:
            fingerprint_payload["dept_ids"] = sorted(fingerprint_payload["dept_ids"])
        fingerprint = request_fingerprint(
            WORKFLOW_SCENE_UPDATE, {"index_id": id, **fingerprint_payload}
        )
        if data.request_id:
            await acquire_transaction_lock(self.db, f"perf:index:request:{applicant_id}:{data.request_id}")
            existing = await self._find_by_request_id(data.request_id)
            if existing is not None:
                self._assert_request_id_matches(existing, fingerprint)
                return await self._change_out(existing)

        index = await self._get_or_404(id)
        if index.status != 0:
            raise CustomException(msg="指标已停用，无法提交修改申请", code=RET.CONFLICT.code)
        if data.index_type is not None and normalize_index_type(data.index_type) != normalize_index_type(index.index_type):
            raise CustomException(msg="指标类型入库后不可修改", code=RET.PARAMERR.code)
        new_name = (data.name or "").strip()
        if new_name and normalize_index_name(new_name) != normalize_index_name(index.name):
            await acquire_transaction_lock(self.db, f"perf:index:name:{normalize_index_name(new_name)}")
            duplicate = await self._duplicate_snapshot(new_name)
            others = [match for match in duplicate.matches if match.id != index.id]
            if others:
                # 1207 评审口径：生效库内不允许重名，改名同样受约束
                first = others[0]
                raise CustomException(
                    msg=f"指标名称「{first.name}」（{first.code or '无编号'}）已被其他生效指标占用，请换一个名称",
                    code=RET.CONFLICT.code,
                    data=duplicate.model_dump(),
                )

        before = index_snapshot(index, await self._dept_ids(id))
        after = dict(before)

        field_map = {
            "name": "name",
            "index_type": "indexType",
            "attribute": "attribute",
            "category": "category",
            "definition": "definition",
            "target_ref": "targetRef",
            "history": "history",
            "change_reason": "changeReason",
        }
        for source_field, target_field in field_map.items():
            if source_field in payload:
                after[target_field] = payload[source_field]
        if "category" in payload:
            after["category"] = payload["category"] or "未分类"
        if data.dept_ids is not None:
            dept_names = await validate_index_depts(self.db, data.dept_ids)
            after["deptIds"] = data.dept_ids
            after["depts"] = "、".join(dept_names) if dept_names else None
        if "source_dept_id" in payload:
            after["dataSourceId"] = data.source_dept_id
            after["dataSourceName"] = await validate_source_dept(self.db, data.source_dept_id)
        validate_required_fields(after)

        # 责任部门默认沿用指标归属；显式选择优先，存量指标没有归属部门时才退到发起人/取数源。
        responsible_dept_id, responsible_dept_name = await resolve_responsible_dept(
            self.db,
            self.auth,
            data.responsible_dept_id or index.owner_dept_id,
            fallback_id=index.source_dept_id,
        )
        after["ownerDeptId"] = responsible_dept_id
        after["ownerDeptName"] = responsible_dept_name
        creator_id = index.creator_id or applicant_id
        creator_name = index.creator_name or self.auth.user.name
        after["creatorId"] = creator_id
        after["creatorName"] = creator_name
        applicant_dept_name, applicant_role_names, identity = await applicant_identity(self.db, self.auth)
        period_id = await current_period_id(self.db)
        workflow = None if has_admin_privilege(self.auth) else await require_index_workflow(
            self.db, WORKFLOW_SCENE_UPDATE
        )
        common = {
            "applicant_id": applicant_id,
            "applicant_name": self.auth.user.name,
            "change_type": CHANGE_UPDATE,
            "index_id": index.id,
            "index_name": str(after.get("name") or index.name),
            "before_data": before,
            "after_data": after,
            "applied_at": datetime.now(UTC),
            "base_version": index.version,
            "name_norm": normalize_index_name(str(after.get("name") or index.name)),
            "request_id": data.request_id,
            "request_fingerprint": fingerprint,
            "period_id": period_id,
            "responsible_dept_id": responsible_dept_id,
            "responsible_dept_name": responsible_dept_name,
            "index_creator_id": creator_id,
            "index_creator_name": creator_name,
            "applicant_dept_name": applicant_dept_name,
            "applicant_role_names": applicant_role_names,
            "applicant_identity": identity,
        }
        if workflow is None:
            obj = await create_change_record(
                self.db,
                **common,
                total_rounds=0,
                current_round=0,
                status=STATUS_APPROVED,
                history_action="direct_update",
            )
            await apply_direct_change(self.db, self.auth, obj)
            await self.db.refresh(obj)
            return await self._change_out(obj)
        obj = await create_change_record(
            self.db,
            **common,
            total_rounds=approval_round_count(workflow[1]),
            status=STATUS_PENDING_WORKFLOW,
        )
        await start_index_change_workflow(
            self.db,
            self.auth,
            obj,
            definition_code=workflow[0].code,
            dept_id=responsible_dept_id,
            period_id=period_id,
        )
        return await self._change_out(obj)

    async def delete_applications(self, ids: list[int], reason: str | None = None) -> list[str]:
        """删除指标申请：每个指标生成一张审批单，通过后置为停用（逻辑删除）。

        废弃原因记录到审批单快照与操作历史；返回新生成的申请单号。
        """
        if not ids:
            raise CustomException(msg="请选择要删除的指标", code=RET.PARAMERR.code)
        workflow = None if has_admin_privilege(self.auth) else await require_index_workflow(
            self.db, WORKFLOW_SCENE_DELETE
        )
        applicant_dept_name, applicant_role_names, identity = await applicant_identity(self.db, self.auth)
        period_id = await current_period_id(self.db)
        deprecate_reason = (reason or "").strip()
        change_nos: list[str] = []
        for index_id in sorted(set(ids)):
            index = await self._get_or_404(index_id)
            if index.status == 1:
                continue
            active_delete = await self.db.scalar(
                select(IndexChangeModel.id).where(
                    IndexChangeModel.index_id == index.id,
                    IndexChangeModel.change_type == CHANGE_DELETE,
                    IndexChangeModel.status.in_(CHANGE_ACTIVE_STATUSES),
                    IndexChangeModel.is_deleted.is_(False),  # noqa: E712
                )
            )
            if active_delete is not None:
                continue
            before = index_snapshot(index, await self._dept_ids(index_id))
            responsible_dept_id, responsible_dept_name = await resolve_responsible_dept(
                self.db,
                self.auth,
                index.owner_dept_id,
                fallback_id=index.source_dept_id,
            )
            creator_id = index.creator_id or self.auth.user.id
            creator_name = index.creator_name or self.auth.user.name
            fingerprint = request_fingerprint(
                WORKFLOW_SCENE_DELETE,
                {"index_id": index.id, "base_version": index.version, "name": index.name},
            )
            after = {**before, "changeReason": deprecate_reason} if deprecate_reason else before
            common = {
                "applicant_id": self.auth.user.id,
                "applicant_name": self.auth.user.name,
                "change_type": CHANGE_DELETE,
                "index_id": index.id,
                "index_name": index.name,
                "before_data": before,
                "after_data": after,
                "applied_at": datetime.now(UTC),
                "base_version": index.version,
                "name_norm": normalize_index_name(index.name),
                "request_fingerprint": fingerprint,
                "period_id": period_id,
                "responsible_dept_id": responsible_dept_id,
                "responsible_dept_name": responsible_dept_name,
                "index_creator_id": creator_id,
                "index_creator_name": creator_name,
                "applicant_dept_name": applicant_dept_name,
                "applicant_role_names": applicant_role_names,
                "applicant_identity": identity,
                "history_reason": f"指标废弃：{deprecate_reason}" if deprecate_reason else "指标废弃",
            }
            if workflow is None:
                obj = await create_change_record(
                    self.db,
                    **common,
                    total_rounds=0,
                    current_round=0,
                    status=STATUS_APPROVED,
                    history_action="direct_delete",
                )
                await apply_direct_change(self.db, self.auth, obj)
            else:
                obj = await create_change_record(
                    self.db,
                    **common,
                    total_rounds=approval_round_count(workflow[1]),
                    status=STATUS_PENDING_WORKFLOW,
                )
                await start_index_change_workflow(
                    self.db,
                    self.auth,
                    obj,
                    definition_code=workflow[0].code,
                    dept_id=responsible_dept_id,
                    period_id=period_id,
                )
            change_nos.append(obj.change_no)
        return change_nos

    async def check_duplicate(self, name: str) -> IndexDuplicateOutSchema:
        """指标查重：归一化名称精确匹配指标库，并返回在途新增申请。

        只做提示与确认，不做静默合并；AI 语义查重入口见 `semantic_duplicates`（P9）。
        """
        result = await self._duplicate_snapshot(name)
        result.semantic_matches = await self.semantic_duplicates(name)
        return result

    async def exact_duplicates(self, name: str) -> IndexDuplicateOutSchema:
        """只做归一化精确查重，不触发向量检索；供 AI 查重与既有查重共用。"""
        return await self._duplicate_snapshot(name)

    async def semantic_duplicates(self, name: str) -> list[IndexDuplicateItem]:
        """AI 语义查重：复用 RAG pgvector；未启用或无相似项时返回空列表。"""
        from app.modules.perf.index_ai.semantic import IndexSemanticCatalog

        return await IndexSemanticCatalog.semantic_duplicates(self.db, name)

    async def _duplicate_snapshot(self, name: str, exclude_change_id: int | None = None) -> IndexDuplicateOutSchema:
        """名称归一后精确比对；只比对生效中指标，已废弃指标不阻断收录。"""
        norm = normalize_index_name(name)
        library_rows = (
            await self.db.execute(
                select(IndexLibraryModel)
                .where(
                    IndexLibraryModel.is_deleted.is_(False),  # noqa: E712
                    IndexLibraryModel.status == 0,
                    or_(IndexLibraryModel.name_norm == norm, IndexLibraryModel.name_norm.is_(None)),
                )
                .order_by(IndexLibraryModel.id)
            )
        ).scalars().all()
        matches = [
            IndexDuplicateItem(
                id=row.id,
                uuid=row.uuid,
                name=row.name,
                code=row.code,
                index_type=normalize_index_type(row.index_type),
                definition=row.definition,
                status=row.status,
                version=row.version,
            )
            for row in library_rows
            if normalize_index_name(row.name) == norm
        ]

        application_rows = (
            await self.db.execute(
                select(IndexChangeModel)
                .where(
                    IndexChangeModel.is_deleted.is_(False),  # noqa: E712
                    IndexChangeModel.change_type == CHANGE_CREATE,
                    IndexChangeModel.status.in_(CHANGE_ACTIVE_STATUSES),
                    or_(IndexChangeModel.name_norm == norm, IndexChangeModel.name_norm.is_(None)),
                )
                .order_by(IndexChangeModel.applied_at.desc(), IndexChangeModel.id.desc())
            )
        ).scalars().all()
        conflicts = [
            row for row in application_rows
            if row.id != exclude_change_id
            and normalize_index_name(row.index_name or (row.after_data or {}).get("name")) == norm
        ]
        visible_ids: set[int] = set()
        if conflicts:
            visible_ids = set(await self.db.scalars(
                select(IndexChangeModel.id).where(
                    IndexChangeModel.id.in_([row.id for row in conflicts]),
                    *await index_change_read_conditions(self.auth, self.db),
                )
            ))
        applications = [
            IndexDuplicateApplication(
                id=row.id,
                change_no=row.change_no,
                index_name=row.index_name,
                change_type=row.change_type,
                status=row.status,
                applicant_name=row.applicant_name,
                applied_at=row.applied_at,
            )
            for row in conflicts
            if row.id in visible_ids
        ]
        return IndexDuplicateOutSchema(
            name=name,
            normalized_name=norm,
            matches=matches,
            has_in_flight=bool(conflicts),
            applications=applications,
        )

    async def _change_out(self, obj: IndexChangeModel) -> IndexChangeOutSchema:
        from .workflow_adapter import workflow_instance_for_change

        instance = await workflow_instance_for_change(self.db, obj.id)
        return IndexChangeOutSchema.model_validate(obj).model_copy(
            update={"workflow_instance_id": instance.id if instance else None}
        )

    @staticmethod
    def _assert_request_id_matches(existing: IndexChangeModel, fingerprint: str) -> None:
        """同一幂等键必须对应同一份请求内容；内容变化时拒绝而不是返回旧单据。"""
        if existing.request_fingerprint and existing.request_fingerprint != fingerprint:
            raise CustomException(msg="幂等键已用于不同内容的申请，请更换 request_id", code=RET.CONFLICT.code)

    async def _find_by_request_id(self, request_id: str | None) -> IndexChangeModel | None:
        """客户端幂等：同一申请人 + 同一 request_id 只保留一张申请单。"""
        if not request_id:
            return None
        return (
            await self.db.execute(
                select(IndexChangeModel)
                .where(
                    IndexChangeModel.applicant_id == self.auth.user.id,
                    IndexChangeModel.request_id == request_id,
                    IndexChangeModel.is_deleted.is_(False),  # noqa: E712
                )
                .order_by(IndexChangeModel.id)
                .limit(1)
            )
        ).scalars().first()

    # ------------------------------------------------------------------ #
    # 内部辅助
    # ------------------------------------------------------------------ #
    async def _get_or_404(self, id: int) -> IndexLibraryModel:
        stmt = select(IndexLibraryModel).where(
            IndexLibraryModel.id == id,
            IndexLibraryModel.is_deleted.is_(False),  # noqa: E712
        )
        row = (await self.db.execute(stmt)).scalars().first()
        if row is None:
            raise CustomException(msg="指标不存在", code=RET.NOT_FOUND.code)
        return row

    async def _dept_name_map(self, dept_ids: set[int]) -> dict[int, str]:
        if not dept_ids:
            return {}
        rows = (
            await self.db.execute(
                select(DeptModel.id, DeptModel.name)
                .join(DeptProfileModel, DeptProfileModel.dept_id == DeptModel.id)
                .where(
                    DeptModel.id.in_(sorted(dept_ids)),
                    DeptModel.is_deleted.is_(False),  # noqa: E712
                )
            )
        ).all()
        result: dict[int, str] = {}
        for dept_id, name in rows:
            result[dept_id] = name
        return result

    async def _dept_ids(self, index_id: int) -> list[int]:
        rows = (await self.db.execute(select(IndexLibraryDeptModel.dept_id).where(IndexLibraryDeptModel.index_id == index_id).order_by(IndexLibraryDeptModel.dept_id))).scalars().all()
        return list(rows)

    async def _dept_pairs_by_index(self, index_ids: list[int]) -> dict[int, list[tuple[int, str]]]:
        """批量取指标 → 部门对，避免列表页 N+1。"""
        if not index_ids:
            return {}
        rows = (
            await self.db.execute(
                select(IndexLibraryDeptModel.index_id, DeptModel.id, DeptModel.name)
                .join(DeptModel, DeptModel.id == IndexLibraryDeptModel.dept_id)
                .where(IndexLibraryDeptModel.index_id.in_(index_ids))
                .order_by(IndexLibraryDeptModel.index_id, DeptModel.id)
            )
        ).all()
        result: dict[int, list[tuple[int, str]]] = {}
        for index_id, dept_id, dept_name in rows:
            result.setdefault(index_id, []).append((dept_id, dept_name))
        return result


__all__ = ["IndexLibraryService"]
