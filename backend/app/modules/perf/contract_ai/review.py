"""审核视角：按有效业务身份与审批节点选择差异化策略，并归纳历史 EMT 意见。

边界：
- 视角只由服务端从会话身份（``auth.identity``）与合约当前审批节点推导，接口不接收
  任何「以什么身份审核」的参数，前端无法指定身份绕过权限；
- EMT 与运营的差异只体现在「展示哪些既有能力」：运营视角在 EMT 能力之上增加历史意见
  归纳与同类组织对标，两者使用同一份 RulePack 与同一套数据范围；
- 历史意见只做确定性统计与关键词归类，不做语义改写，也不替审批人下结论。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.perf.constants import (
    ACTION_APPROVE,
    ACTION_REJECT,
    ACTION_RESUBMIT,
    ACTION_SUBMIT,
    NODE_EMT,
    ROLE_EMT,
    ROLE_PRESIDENT_OFFICE_OPS,
)
from app.modules.perf.contract.model import ContractApprovalModel, ContractModel
from app.modules.perf.contract.workflow import (
    NODE_COO_REVIEW,
    NODE_COO_SUBMIT,
    NODE_EMT_REVIEW,
    NODE_OPS_REVIEW,
    STATUS_PENDING_COO,
    STATUS_PENDING_EMT,
    STATUS_PENDING_REVIEW,
)
from app.modules.perf.period.model import PeriodModel

MODE_EMT = "emt"
MODE_OPS = "ops"
MODE_GENERAL = "general"

# 能力清单是审核视角的差异说明，不是权限；实际可用数据仍由数据范围与接口鉴权决定。
EMT_CAPABILITIES: tuple[str, ...] = (
    "合约结构与指标质量",
    "权重口径与合计",
    "重复指标识别",
    "目标值可核对性",
    "赋分规则完整性",
    "战略承接匹配",
    "确定性审核简报",
    "审核意见草稿",
)
OPS_EXTRA_CAPABILITIES: tuple[str, ...] = (
    "历史 EMT 意见归纳",
    "同类组织合约对标",
    "指标类型与属性结构检查",
)

STATUS_NODE: dict[str, str] = {
    STATUS_PENDING_EMT: NODE_EMT_REVIEW,
    STATUS_PENDING_REVIEW: NODE_OPS_REVIEW,
    STATUS_PENDING_COO: NODE_COO_REVIEW,
}
NODE_LABEL: dict[str, str] = {
    NODE_EMT_REVIEW: "分管EMT审批",
    NODE_OPS_REVIEW: "总裁办运营审批",
    NODE_COO_SUBMIT: "运营提交COO审批",
    NODE_COO_REVIEW: "COO审批",
}

# 历史意见关键词归类：只按文本是否提及规则主题计数，不做语义判断。
OPINION_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("权重", ("权重", "占比", "合计")),
    ("目标值", ("目标值", "目标", "口径")),
    ("重复", ("重复", "相同指标")),
    ("定义", ("定义", "公式", "衡量")),
    ("战略", ("战略", "承接")),
    ("指标库", ("指标库", "停用", "版本")),
    ("部门职责", ("部门", "职责")),
)


@dataclass(frozen=True)
class ReviewMode:
    role: str
    label: str
    capabilities: tuple[str, ...]
    identity_kind: str
    identity_role: str
    node: str
    node_label: str
    at_node: bool
    reason: str


def resolve_review_mode(
    *,
    identity: dict[str, Any] | None,
    is_admin: bool,
    approval_status: str,
) -> ReviewMode:
    """由会话身份 + 合约审批节点推导审核视角；没有任何客户端入参参与。"""
    identity = identity if isinstance(identity, dict) else {}
    kind = str(identity.get("kind") or "")
    role = str(identity.get("role_code") or "")
    node = STATUS_NODE.get(approval_status, "")
    node_label = NODE_LABEL.get(node, "")

    if is_admin:
        return ReviewMode(
            role=MODE_GENERAL,
            label="通用审核",
            capabilities=EMT_CAPABILITIES,
            identity_kind=kind,
            identity_role=role,
            node=node,
            node_label=node_label,
            at_node=False,
            reason="当前为系统管理员身份，使用通用审核口径；分管 EMT 和总裁办运营按其业务授权查看对应审核视角",
        )
    if role == ROLE_PRESIDENT_OFFICE_OPS:
        return ReviewMode(
            role=MODE_OPS,
            label="总裁办运营审核",
            capabilities=EMT_CAPABILITIES + OPS_EXTRA_CAPABILITIES,
            identity_kind=kind,
            identity_role=role,
            node=node,
            node_label=node_label,
            at_node=node in (NODE_OPS_REVIEW, NODE_COO_SUBMIT),
            reason="当前身份为总裁办运营，覆盖 EMT 全部审核能力，并追加历史意见归纳与同类组织对标",
        )
    if role == ROLE_EMT:
        return ReviewMode(
            role=MODE_EMT,
            label="分管EMT审核",
            capabilities=EMT_CAPABILITIES,
            identity_kind=kind,
            identity_role=role,
            node=node,
            node_label=node_label,
            at_node=node == NODE_EMT_REVIEW,
            reason="当前身份为分管EMT，输出合约结构、指标质量与目标值审查",
        )
    return ReviewMode(
        role=MODE_GENERAL,
        label="通用审核",
        capabilities=EMT_CAPABILITIES,
        identity_kind=kind,
        identity_role=role,
        node=node,
        node_label=node_label,
        at_node=False,
        reason="当前业务身份不在 EMT / 总裁办运营审核视角内，只展示通用确定性结果",
    )


def _iso(value: datetime | None) -> str:
    return value.isoformat() if value else ""


def _categories(comments: list[str]) -> list[dict[str, Any]]:
    counts = []
    for label, keywords in OPINION_KEYWORDS:
        count = sum(1 for text in comments if any(word in text for word in keywords))
        if count:
            counts.append({"key": label, "count": count})
    return sorted(counts, key=lambda item: item["count"], reverse=True)


def _empty_opinions(reason: str) -> dict[str, Any]:
    """没有可归纳意见时的统一结构，不返回任何伪造统计。"""
    return {
        "available": False,
        "reason": reason,
        "total": 0,
        "approve": 0,
        "reject": 0,
        "categories": [],
        "items": [],
        "warnings": [],
    }


async def emt_opinion_summary(
    db: AsyncSession,
    *,
    contract_id: int,
    dept_id: int,
    limit: int = 10,
) -> dict[str, Any]:
    """归纳本部门（含当前合约）历史 EMT 审批意见与处理情况。

    处理情况均为确定性判定：该轮之后是否重新提交、后续轮次是否改动过目标行、
    合约最终审批状态。没有意见时返回 ``available=False``，不编造历史。
    """
    peers = (
        await db.execute(
            select(ContractModel.id, ContractModel.approval_status, PeriodModel.period_code)
            .join(PeriodModel, PeriodModel.id == ContractModel.period_id)
            .where(
                ContractModel.dept_id == dept_id,
                ContractModel.is_deleted.is_(False),
                ContractModel.id != contract_id,
            )
            .order_by(PeriodModel.period_code.desc(), ContractModel.id.desc())
            .limit(limit)
        )
    ).all()
    contracts = {
        int(row[0]): {"approval_status": row[1] or "", "period_code": row[2] or ""}
        for row in peers
    }
    current = await db.get(ContractModel, contract_id)
    if current is not None:
        period_code = await db.scalar(select(PeriodModel.period_code).where(PeriodModel.id == current.period_id))
        contracts[int(current.id)] = {
            "approval_status": current.approval_status or "",
            "period_code": period_code or "",
        }
    if not contracts:
        return _empty_opinions("没有可归纳的历史 EMT 审核意见")

    records = list(
        (
            await db.execute(
                select(ContractApprovalModel)
                .where(
                    ContractApprovalModel.contract_id.in_(sorted(contracts)),
                    ContractApprovalModel.is_deleted.is_(False),
                )
                .order_by(ContractApprovalModel.operated_time.desc(), ContractApprovalModel.id.desc())
            )
        ).scalars()
    )
    by_contract: dict[int, list[ContractApprovalModel]] = {}
    for record in records:
        by_contract.setdefault(int(record.contract_id), []).append(record)

    items: list[dict[str, Any]] = []
    comments: list[str] = []
    approve = reject = 0
    for record in records:
        if (record.node or "") != NODE_EMT:
            continue
        info = contracts.get(int(record.contract_id), {})
        later = [row for row in by_contract.get(int(record.contract_id), []) if (row.round or 1) > (record.round or 1)]
        if record.action == ACTION_REJECT:
            reject += 1
        elif record.action == ACTION_APPROVE:
            approve += 1
        handling = {
            "resubmitted": any((row.action or "") in (ACTION_SUBMIT, ACTION_RESUBMIT) for row in later),
            "adjusted": any(bool(row.adjustments) or bool(row.target_diffs) for row in later),
            "final_status": info.get("approval_status", ""),
        }
        text = (record.comment or "").strip()
        if text:
            comments.append(text)
        items.append(
            {
                "contract_id": int(record.contract_id),
                "period_code": info.get("period_code", ""),
                "round": int(record.round or 1),
                "action": record.action or "",
                "operator_name": record.operator_name or "",
                "operated_time": _iso(record.operated_time),
                "comment": text,
                "handling": handling,
            }
        )
        if len(items) >= limit:
            break

    if not items:
        return _empty_opinions("本部门历史合约没有 EMT 审批意见")
    warnings = []
    if not comments:
        warnings.append("历史 EMT 记录没有填写意见正文，只统计处理动作")
    return {
        "available": True,
        "reason": "",
        "total": len(items),
        "approve": approve,
        "reject": reject,
        "categories": _categories(comments),
        "items": items,
        "warnings": warnings + ["意见分类按关键词归类，未经语义分析，仅作复核线索"],
    }
