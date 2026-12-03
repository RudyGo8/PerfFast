from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import RET
from app.core.base_crud import CRUDBase
from app.core.base_schema import AuthSchema, BatchSetAvailable
from app.core.exceptions import CustomException
from app.modules.perf.contract.model import ContractModel
from app.modules.perf.demand.model import DataDemandModel
from app.modules.perf.index.model import IndexLibraryDeptModel
from app.modules.perf.org.model import DeptProfileModel, EditorAuthModel, UserRoleDeptModel
from app.modules.perf.org_mapping.model import PeriodOrgMappingModel, PeriodRoleGrantModel
from app.modules.perf.review.model import CrossReviewModel, PerfSummaryModel, PresentationScoreModel, ScoreReviewModel, SelfEvalModel
from app.modules.perf.strategy.model import StrategyL1TrackingModel, StrategyL2Model, StrategySupportModel
from app.modules.system.role.model import RoleDeptsModel
from app.modules.system.user.model import UserModel
from app.utils.common_util import (
    get_child_id_map,
    get_child_recursion,
    get_parent_id_map,
    get_parent_recursion,
    search_to_dict,
    traversal_to_tree,
)

from .crud import DeptCRUD
from .model import DeptModel
from .schema import (
    DeptCreateSchema,
    DeptOutSchema,
    DeptQueryParam,
    DeptUpdateSchema,
)


class DeptService:
    """部门管理服务

    提供部门 CRUD、树形结构查询、级联启/禁用等业务能力。
    """

    def __init__(self, auth: AuthSchema, db: AsyncSession) -> None:
        self.auth = auth
        self.db = db

    async def detail(self, id: int) -> DeptOutSchema:
        dept = await DeptCRUD(self.auth, self.db).get_or_404(id=id)
        dept_out = DeptOutSchema.model_validate(dept)
        if dept.parent_id:
            parent = await DeptCRUD(self.auth, self.db).get(id=dept.parent_id)
            if parent:
                dept_out.parent_name = parent.name
        return dept_out

    async def tree(
        self,
        search: DeptQueryParam | None = None,
        order_by: list[dict] | None = None,
    ) -> list[dict]:
        dept_list = await DeptCRUD(self.auth, self.db).get_list(search=search_to_dict(search), order_by=order_by)
        dept_dict_list = [DeptOutSchema.model_validate(dept).model_dump() for dept in dept_list]
        return traversal_to_tree(dept_dict_list)

    async def create(self, data: DeptCreateSchema) -> DeptOutSchema:
        dept = await DeptCRUD(self.auth, self.db).get(name=data.name)
        if dept:
            raise CustomException(msg="创建失败，该数据已存在")
        obj = await DeptCRUD(self.auth, self.db).get(code=data.code)
        if obj:
            raise CustomException(msg="创建失败，编码已存在")

        dept = await DeptCRUD(self.auth, self.db).create(data=data)
        return await self.detail(id=dept.id)

    async def update(self, id: int, data: DeptUpdateSchema) -> DeptOutSchema:
        await DeptCRUD(self.auth, self.db).get_or_404(id=id, msg="更新失败，该数据不存在")
        exist_dept = await DeptCRUD(self.auth, self.db).get(name=data.name)
        if exist_dept and exist_dept.id != id:
            raise CustomException(msg="更新失败，名称已存在")
        exist_code = await DeptCRUD(self.auth, self.db).get(code=data.code)
        if exist_code and exist_code.id != id:
            raise CustomException(msg="更新失败，编码已存在")

        await DeptCRUD(self.auth, self.db).update(id=id, data=data)
        return await self.detail(id=id)

    async def delete(self, ids: list[int], *, enforce_system_scope: bool = True) -> None:
        if not ids:
            raise CustomException(msg="删除失败，删除对象不能为空")

        requested_ids = set(ids)
        locked_ids = await self.db.scalars(select(DeptModel.id).where(DeptModel.id.in_(requested_ids), DeptModel.is_deleted.is_(False)).order_by(DeptModel.id).with_for_update())
        if set(locked_ids) != requested_ids:
            raise CustomException(msg="删除失败，部分部门不存在", code=RET.NOT_FOUND.code)
        dept_crud = DeptCRUD(self.auth, self.db)
        # 绩效兼容入口已单独校验业务部门范围，通用接口继续校验系统数据权限。
        if enforce_system_scope:
            allowed_depts = await dept_crud.get_list(search={"id": ("in", requested_ids)}, load_columns=[DeptModel.id])
            if {dept.id for dept in allowed_depts} != requested_ids:
                raise CustomException(msg="删除失败，部分部门不在数据权限范围内", code=RET.FORBIDDEN.code)
        has_children = select(DeptModel.id).where(DeptModel.parent_id.in_(requested_ids), DeptModel.is_deleted.is_(False)).exists()
        if await self.db.scalar(select(has_children)):
            raise CustomException(msg="存在子部门，不允许删除父部门", code=RET.CONFLICT.code)
        # 画像可能被独立更新，先锁定画像，再检查是否已有责任人关联。
        profile_query = (
            select(DeptProfileModel.id)
            .where(DeptProfileModel.dept_id.in_(requested_ids))
            .order_by(DeptProfileModel.id)
            .with_for_update()
        )
        profile_ids = list(await self.db.scalars(profile_query))
        reference_messages = await self._department_reference_messages(requested_ids)
        if reference_messages:
            details = "。".join(reference_messages[:3]) + "。"
            if len(reference_messages) > 3:
                details += f"另有 {len(reference_messages) - 3} 个部门仍有引用，请分批查看。"
            raise CustomException(msg=f"无法删除部门。{details}", code=RET.CONFLICT.code)

        if profile_ids:
            await CRUDBase(DeptProfileModel, self.auth, self.db).delete(profile_ids)
        await dept_crud.delete(ids=ids)

    async def _department_reference_messages(self, ids: set[int]) -> list[str]:
        # 历史数据仍需关联原部门，查询刻意包含已经软删除的业务记录。
        groups = {
            "用户": (UserModel.dept_id,),
            "周期人员映射": (PeriodOrgMappingModel.dept_id,),
            "编制人授权": (EditorAuthModel.dept_id,),
            "绩效业务数据": (
                ContractModel.dept_id,
                IndexLibraryDeptModel.dept_id,
                SelfEvalModel.dept_id,
                CrossReviewModel.dept_id,
                ScoreReviewModel.dept_id,
                PresentationScoreModel.dept_id,
                PerfSummaryModel.dept_id,
                StrategyL1TrackingModel.dept_id,
                StrategyL2Model.dept_id,
                StrategySupportModel.dept_id,
                DataDemandModel.provider_dept_id,
            ),
        }
        checks = [
            or_(*(select(column).where(column == DeptModel.id).exists() for column in columns))
            for columns in groups.values()
        ]
        profile = select(DeptProfileModel.id).where(DeptProfileModel.dept_id == DeptModel.id)
        historical_profile = profile.where(DeptProfileModel.is_deleted.is_(True)).exists()
        assigned_profile = profile.where(
            DeptProfileModel.is_deleted.is_(False),
            or_(DeptProfileModel.head_id.is_not(None), DeptProfileModel.bp_id.is_not(None), DeptProfileModel.party_a_id.is_not(None)),
        ).exists()
        role_columns = (RoleDeptsModel.dept_id, UserRoleDeptModel.dept_id, PeriodRoleGrantModel.dept_id)
        role_links = or_(assigned_profile, *(select(column).where(column == DeptModel.id).exists() for column in role_columns))
        statement = (
            select(DeptModel.name, historical_profile, role_links, *checks)
            .where(DeptModel.id.in_(ids))
            .order_by(DeptModel.id)
        )
        messages = []
        for name, historical, role_link, *references in await self.db.execute(statement):
            labels = [label for label, found in zip(groups, references, strict=True) if found]
            if role_link:
                message = f"「{name}」还有角色关联，请先解除关联，再删除部门"
                if labels:
                    message += f"。该部门还被{'、'.join(labels)}引用，请一并处理"
                messages.append(message)
            elif labels:
                messages.append(f"「{name}」仍被{'、'.join(labels)}引用，请先处理相关记录")
            elif historical:
                messages.append(f"「{name}」仍关联历史部门画像，无法删除")
        return messages

    async def set_available(self, data: BatchSetAvailable) -> None:
        dept_list = await DeptCRUD(self.auth, self.db).get_list()
        total_ids = []

        if data.status == 0:
            id_map = get_parent_id_map(model_list=dept_list)
            for dept_id in data.ids:
                enable_ids = get_parent_recursion(id=dept_id, id_map=id_map)
                total_ids.extend(enable_ids)
        else:
            id_map = get_child_id_map(model_list=dept_list)
            for dept_id in data.ids:
                disable_ids = get_child_recursion(id=dept_id, id_map=id_map)
                total_ids.extend(disable_ids)

        await DeptCRUD(self.auth, self.db).set(ids=total_ids, status=data.status)
