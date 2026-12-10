"""绩效业务 · 字段权限服务。

语义（与旧系统文档化行为对齐，见 P1 字段权限规格）：
- 配置维度只有「角色」与「人员」两级，同一条配置对该对象全局生效；
- 优先级：人员级 > 角色级；同级（多角色 / 多行）取权重最大（最宽松）；
- 未配置按职责基线处理，其余隐藏；
- 保存是按对象**全量覆盖**，事务边界由 `db_getter` 的请求级事务提供。
"""

from collections.abc import Collection
from typing import Final

from pydantic import BaseModel
from sqlalchemy import and_, delete, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import RET
from app.core.admin import has_admin_privilege
from app.core.base_schema import AuthSchema
from app.core.exceptions import CustomException
from app.modules.perf.constants import (
    ALL_ROLES,
    LEVEL_EDIT,
    LEVEL_HIDDEN,
    LEVEL_READ,
    LEVEL_WEIGHT,
    TARGET_TYPE_ROLE,
    TARGET_TYPE_USER,
)
from app.modules.perf.org.field_perm_meta import FIELD_PERMISSION_OBJECTS, OBJECT_FIELD_CODES
from app.modules.perf.org.model import FieldPermissionModel

from .field_perm_schema import (
    FieldPermissionInitOutSchema,
    FieldPermissionOutSchema,
    FieldPermissionSaveSchema,
)

BASELINE_EDIT_ROLES: Final = {
    # 战略管理在合约页核验战略指标（目标值/权重/属性/取数源），指标类型由角色写范围收窄。
    "contract_target": frozenset({"dept_head", "editor", "president_office_ops", "finance", "hrbp", "strategy_admin"}),
    "self_evaluation": frozenset({"dept_head", "editor", "president_office_ops", "finance", "hrbp"}),
    "score_review": frozenset({"emt", "coo", "president_office_ops"}),
    "data_collection": frozenset({"data_provider", "editor", "president_office_ops"}),
    "perf_summary": frozenset({"coo", "ceo", "president_office_ops"}),
}


def _baseline(object_code: str, field: str, roles: Collection[str], maintenance: bool = False) -> str:
    if maintenance:
        return LEVEL_EDIT
    role_set = set(roles)
    writers = BASELINE_EDIT_ROLES.get(object_code, frozenset())
    if object_code == "self_evaluation" and field not in {
        "selfEvalDesc", "progressGrade", "itemScore", "actualValue", "attachments",
    }:
        writers = frozenset()
    elif object_code == "perf_summary" and field not in {"finalScore", "specialNote"}:
        writers = frozenset()
    elif object_code == "data_collection" and field not in {
        "updateNotes", "dataAttachments", "dataLinks", "remark", "status",
    }:
        # 数据提供人负责填报与提交（status 随填报动作流转），其余基础信息段归运营。
        writers = writers - {"data_provider", "editor"}
    elif object_code == "contract_target":
        if field == "scoreCeiling":
            writers = writers & {"president_office_ops"}
        elif field in {"indexName", "indexType", "measureDim"}:
            # 财务/人力BP 只维护目标值与权重；指标定义字段归被考核人/编制人/运营。
            writers = writers & {"dept_head", "editor", "president_office_ops"}
        elif field not in {"yearTarget", "weight", "attribute", "dataSourceDept"}:
            writers = frozenset()
    if role_set & writers:
        return LEVEL_EDIT
    return LEVEL_READ if role_set.intersection(ALL_ROLES) else LEVEL_HIDDEN


_LEVEL_BY_WEIGHT: Final[dict[int, str]] = {weight: level for level, weight in LEVEL_WEIGHT.items()}


class FieldPermService:
    """字段权限服务"""

    def __init__(self, auth: AuthSchema, db: AsyncSession) -> None:
        self.auth = auth
        self.db = db

    @staticmethod
    def get_objects() -> list[dict]:
        """返回 5 个对象 / 39 个字段的只读元数据。"""
        return FIELD_PERMISSION_OBJECTS

    async def get_list(self, object_code: str) -> list[FieldPermissionOutSchema]:
        """按对象返回全部配置行。"""
        self._ensure_object_code(object_code)
        rows = (
            (
                await self.db.execute(
                    select(FieldPermissionModel)
                    .where(FieldPermissionModel.object_code == object_code, FieldPermissionModel.is_deleted == False)  # noqa: E712
                    .order_by(
                        FieldPermissionModel.field_code.asc(),
                        FieldPermissionModel.target_type.asc(),
                        FieldPermissionModel.target_value.asc(),
                    )
                )
            )
            .scalars()
            .all()
        )
        return [FieldPermissionOutSchema.model_validate(row) for row in rows]

    async def save(self, data: FieldPermissionSaveSchema) -> list[FieldPermissionOutSchema]:
        """按对象全量覆盖：先删该对象全部行，再插入入参（同一事务）。

        配置行不参与逻辑删除：全量替换需要复用同一组唯一键
        `(object_code, field_code, target_type, target_value)`，软删除会与重新插入冲突，
        因此这里做物理替换（与旧系统 PUT 语义一致）。
        """
        field_codes = self._ensure_object_code(data.object_code)
        invalid_fields = sorted({item.field_code for item in data.items if item.field_code not in field_codes})
        if invalid_fields:
            raise CustomException(msg=f"字段不属于业务对象 {data.object_code}: {', '.join(invalid_fields)}")

        await self.db.execute(delete(FieldPermissionModel).where(FieldPermissionModel.object_code == data.object_code))
        operator_id = self.auth.user.id
        self.db.add_all(
            [
                FieldPermissionModel(
                    object_code=data.object_code,
                    field_code=item.field_code,
                    target_type=item.target_type,
                    target_value=item.target_value,
                    permission_level=item.permission_level,
                    created_id=operator_id,
                    updated_id=operator_id,
                )
                for item in data.items
            ]
        )
        await self.db.flush()
        return await self.get_list(data.object_code)

    async def init_defaults(self) -> FieldPermissionInitOutSchema:
        """幂等物化标准职责基线，已存在的配置跳过。"""
        existing_rows = (
            await self.db.execute(
                select(
                    FieldPermissionModel.object_code,
                    FieldPermissionModel.field_code,
                    FieldPermissionModel.target_value,
                ).where(FieldPermissionModel.target_type == TARGET_TYPE_ROLE)
            )
        ).all()
        existing = {(object_code, field_code, target_value) for object_code, field_code, target_value in existing_rows}

        operator_id = self.auth.user.id
        new_rows: list[FieldPermissionModel] = []
        for obj in FIELD_PERMISSION_OBJECTS:
            object_code = obj["object_code"]
            for field in obj["fields"]:
                for role_code in ALL_ROLES:
                    if (object_code, field["field_code"], role_code) in existing:
                        continue
                    new_rows.append(
                        FieldPermissionModel(
                            object_code=object_code,
                            field_code=field["field_code"],
                            target_type=TARGET_TYPE_ROLE,
                            target_value=role_code,
                            permission_level=_baseline(object_code, field["field_code"], {role_code}),
                            created_id=operator_id,
                            updated_id=operator_id,
                        )
                    )
        self.db.add_all(new_rows)
        await self.db.flush()
        return FieldPermissionInitOutSchema(inserted=len(new_rows))

    @staticmethod
    def _ensure_object_code(object_code: str) -> frozenset[str]:
        """校验对象码属于硬编码元数据，返回该对象的合法字段码集合。"""
        field_codes = OBJECT_FIELD_CODES.get(object_code)
        if field_codes is None:
            raise CustomException(msg=f"未知业务对象: {object_code}")
        return field_codes


async def get_field_permissions(
    db: AsyncSession,
    object_code: str,
    user_id: int | None,
    role_codes: Collection[str] | None,
    *,
    maintenance: bool = False,
) -> dict[str, str]:
    """解析某用户在某业务对象上的字段权限，供 P3/P4 服务端裁剪复用。

    参数:
    - db: 数据库会话（只读查询，不写入）。
    - object_code: 业务对象编码（`constants.OBJECT_*`）。
    - user_id: 用户ID；人员级配置按 `str(user_id)` 匹配 `target_value`。
    - role_codes: 用户已授予的业务角色码集合。

    返回:
    - dict[str, str]: 该对象全部字段的权限级别；未配置的字段使用标准职责基线。
    """
    field_codes = OBJECT_FIELD_CODES.get(object_code)
    if not field_codes:
        return {}

    conditions = []
    if role_codes:
        conditions.append(
            and_(
                FieldPermissionModel.target_type == TARGET_TYPE_ROLE,
                FieldPermissionModel.target_value.in_(sorted(set(role_codes))),
            )
        )
    if user_id:
        conditions.append(
            and_(
                FieldPermissionModel.target_type == TARGET_TYPE_USER,
                FieldPermissionModel.target_value == str(user_id),
            )
        )
    if not conditions:
        return {field: _baseline(object_code, field, (), maintenance) for field in field_codes}

    rows = (
        await db.execute(
            select(
                FieldPermissionModel.field_code,
                FieldPermissionModel.target_type,
                FieldPermissionModel.permission_level,
            ).where(
                FieldPermissionModel.object_code == object_code,
                FieldPermissionModel.is_deleted == False,  # noqa: E712
                or_(*conditions),
            )
        )
    ).all()

    # 人员级与角色级分别取权重最大者，最终人员级无条件覆盖角色级
    role_best: dict[str, int] = {}
    user_best: dict[str, int] = {}
    for field_code, target_type, permission_level in rows:
        weight = LEVEL_WEIGHT.get(permission_level, LEVEL_WEIGHT[LEVEL_HIDDEN])
        best = user_best if target_type == TARGET_TYPE_USER else role_best
        if weight > best.get(field_code, -1):
            best[field_code] = weight

    result: dict[str, str] = {}
    for field_code in field_codes:
        if field_code in user_best:
            result[field_code] = _LEVEL_BY_WEIGHT[user_best[field_code]]
        elif field_code in role_best:
            result[field_code] = _LEVEL_BY_WEIGHT[role_best[field_code]]
        else:
            result[field_code] = _baseline(object_code, field_code, role_codes or (), maintenance)
    return result


async def effective_field_permissions(db: AsyncSession, auth: AuthSchema, object_code: str) -> dict[str, str]:
    """Load effective permissions once per object in the current request."""
    from app.modules.perf.org.scope import get_user_role_codes

    cache = db.info.setdefault("field_permissions", {})
    key = (auth.user.id, repr(auth.identity), auth.allowed_role_codes, object_code)
    if key not in cache:
        role_codes = await get_user_role_codes(auth, db)
        cache[key] = await get_field_permissions(db, object_code, auth.user.id, role_codes, maintenance=has_admin_privilege(auth))
    return cache[key]


def mask_hidden_fields[T: BaseModel](item: T, levels: dict[str, str], fields: dict[str, tuple[str, ...]]) -> T:
    """Redact the response model without mutating the underlying ORM row."""
    hidden = {
        name: None
        for code, names in fields.items()
        if levels.get(code) == "hidden"
        for name in names
        if name in type(item).model_fields
    }
    return item.model_copy(update=hidden) if hidden else item


def assert_editable_fields(levels: dict[str, str], fields: Collection[str]) -> None:
    forbidden = sorted(field for field in fields if levels.get(field, LEVEL_HIDDEN) != LEVEL_EDIT)
    if forbidden:
        raise CustomException(msg=f"当前身份不可修改字段：{', '.join(forbidden)}", code=RET.FORBIDDEN.code)
