"""周期人员映射及其来源专用授权。"""

from typing import Any

from sqlalchemy import ForeignKey, Integer
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base_model import JSONType, MappedBase


class PeriodOrgMappingModel(MappedBase):
    __tablename__ = "biz_period_org_mapping"

    period_id: Mapped[int] = mapped_column(ForeignKey("biz_period.id", ondelete="RESTRICT"), primary_key=True)
    row_number: Mapped[int] = mapped_column(Integer, primary_key=True)
    dept_id: Mapped[int] = mapped_column(ForeignKey("sys_dept.id", ondelete="RESTRICT"), index=True)
    source: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False)


class PeriodRoleGrantModel(MappedBase):
    """该表只承载从映射表确认的授权。全局和手动授权仍存入原有关联。"""

    __tablename__ = "biz_period_role_grant"

    period_id: Mapped[int] = mapped_column(ForeignKey("biz_period.id", ondelete="RESTRICT"), primary_key=True)
    dept_id: Mapped[int] = mapped_column(ForeignKey("sys_dept.id", ondelete="RESTRICT"), primary_key=True, index=True)
    role_id: Mapped[int] = mapped_column(ForeignKey("sys_role.id", ondelete="RESTRICT"), primary_key=True, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("sys_user.id", ondelete="RESTRICT"), index=True)
