"""经营合约 AI 结果缓存（P7）。

只存「服务端确定性生成」的审查与简报结果，用于版本绑定缓存与失效判断：
``content_hash`` 覆盖合约内容、指标库/战略快照与 RulePack 版本，任何一项变化都会
让旧结果变成 ``stale``，不会被新版本合约复用。这里不存审批状态，也不参与审批机。
"""

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base_model import JSONType, ModelMixin, UserMixin


class ContractAiReportModel(ModelMixin, UserMixin):
    """审查/简报缓存行（kind = review / brief）。"""

    __tablename__: str = "biz_contract_ai_report"
    __table_args__ = (
        Index("ix_biz_contract_ai_report_lookup", "contract_id", "kind", "is_deleted", "created_time"),
        {"comment": "经营合约 AI 审查/简报缓存"},
    )

    contract_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("biz_contract.id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
        index=True,
        comment="合约ID",
    )
    period_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("biz_period.id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
        index=True,
        comment="考核周期ID",
    )
    kind: Mapped[str] = mapped_column(
        String(20), nullable=False, default="review", comment="类型（review/brief）"
    )
    content_hash: Mapped[str] = mapped_column(
        String(64), nullable=False, default="", comment="合约内容+数据快照+规则版本摘要"
    )
    rule_version: Mapped[str] = mapped_column(
        String(40), nullable=False, default="", comment="RulePack 版本"
    )
    version_no: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0", comment="生成时的冻结版本号（0=草稿）"
    )
    payload: Mapped[dict] = mapped_column(JSONType, nullable=False, comment="审查/简报结果")
    operator_name: Mapped[str] = mapped_column(
        String(100), nullable=False, default="", comment="生成人姓名快照"
    )
    generated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, comment="生成时间"
    )
