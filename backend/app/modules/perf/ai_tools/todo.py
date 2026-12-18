"""待办智能助理：只读汇总、风险识别与优先级排序。

约束：

- 待办数据只来自 ``perf/inbox``（与待办中心同一查询构造与权限口径），不复制状态机；
- 截止口径只使用真实字段：考核周期结束日期（``biz_period.end_date``）与待办提交时间；
  没有周期或结束日期时风险为 ``unknown``，不臆造单条待办的截止时间；
- 风险与优先级由确定性规则计算，模型只负责理解问题与解释结果，不参与打分；
- 只查询与建议，不审批、不提交、不修改任何业务状态。
"""

from __future__ import annotations

from datetime import UTC, date, datetime

from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.config.setting import settings
from app.core.database import async_db_session
from app.core.locale import english, localize
from app.core.logger import logger
from app.modules.ai.harness.artifact import build_navigation, register_artifact_extractor
from app.modules.ai.harness.tools.registry import TOOL_REGISTRY, ToolSpec
from app.modules.perf.inbox.constants import KIND_TODO, PERM_INBOX_QUERY
from app.modules.perf.inbox.schema import InboxItemSchema, InboxQueryParam
from app.modules.perf.inbox.service import InboxService
from app.modules.perf.period.model import PeriodModel

from .context import error_payload, fact, ok_payload, resolve_scope, tool_auth
from .navigation import accessible_pages

TODO_BRIEF_TOOL = "perf_todo_brief"

RISK_OVERDUE = "overdue"
RISK_DUE_SOON = "due_soon"
RISK_NORMAL = "normal"
RISK_UNKNOWN = "unknown"
RISK_LABELS = {
    RISK_OVERDUE: "已逾期",
    RISK_DUE_SOON: "即将到期",
    RISK_NORMAL: "周期内",
    RISK_UNKNOWN: "无周期截止",
}
PRIORITY_HIGH = "high"
PRIORITY_MEDIUM = "medium"
PRIORITY_LOW = "low"
PRIORITY_LABELS = {PRIORITY_HIGH: "高", PRIORITY_MEDIUM: "中", PRIORITY_LOW: "低"}

# 即将到期的判定窗口（天）：考核周期结束前 DUE_SOON_DAYS 天内仍未处理。
DUE_SOON_DAYS = 7
# 流程类型权重：越靠近「结果直接影响绩效」的审批权重越高；未列出的类型按 DEFAULT_TYPE_WEIGHT。
FLOW_WEIGHTS = {
    "initial_review": 6,
    "contract": 6,
    "review": 5,
    "contract_sign": 4,
    "index_change": 3,
}
DEFAULT_TYPE_WEIGHT = 2


class TodoBriefInput(BaseModel):
    limit: int = Field(default=20, ge=1, le=50, description="分析条数上限")
    risk_only: bool = Field(default=False, description="只看逾期或即将到期的待办")
    flow_type: str | None = Field(default=None, max_length=50, description="流程类型（业务类型）")


def _waiting_days(submitted_at, today: date) -> int | None:
    if not isinstance(submitted_at, datetime):
        return None
    moment = submitted_at if submitted_at.tzinfo else submitted_at.replace(tzinfo=UTC)
    return max(0, (today - moment.date()).days)


def _risk(period_end: date | None, today: date) -> str:
    if period_end is None:
        return RISK_UNKNOWN
    if period_end < today:
        return RISK_OVERDUE
    if (period_end - today).days <= DUE_SOON_DAYS:
        return RISK_DUE_SOON
    return RISK_NORMAL


def assess(item: InboxItemSchema, *, period_end: date | None, today: date) -> dict:
    """单条待办的风险与优先级：全部来自真实字段与固定规则，可复算。"""
    waiting = _waiting_days(item.submitted_at, today)
    risk = _risk(period_end, today)
    score = {RISK_OVERDUE: 100, RISK_DUE_SOON: 60}.get(risk, 20)
    reasons = [f"风险：{RISK_LABELS[risk]}"]
    if waiting is not None and waiting >= 3:
        score += 30 if waiting >= 14 else 20 if waiting >= 7 else 10
        reasons.append(f"已等待 {waiting} 天")
    if item.round_no >= 2:
        score += 10
        reasons.append(f"第 {item.round_no} 轮待处理")
    weight = FLOW_WEIGHTS.get(item.biz_type, DEFAULT_TYPE_WEIGHT)
    score += weight
    reasons.append(f"流程类型权重 {weight}")
    priority = PRIORITY_HIGH if score >= 100 else PRIORITY_MEDIUM if score >= 60 else PRIORITY_LOW
    return {
        "risk": risk,
        "risk_label": RISK_LABELS[risk],
        "priority": priority,
        "priority_label": PRIORITY_LABELS[priority],
        "score": score,
        "waiting_days": waiting,
        "period_end": period_end.isoformat() if period_end else "",
        "reasons": reasons,
    }


def _path(detail_path: str | None, allowed: set[str], fallback: str) -> str:
    """跳转路径必须是当前用户可访问的页面；业务详情页不可达时回落到待办中心。"""
    if detail_path and detail_path in allowed:
        return detail_path
    return fallback


def _answer(summary: dict, rows: list[dict], inbox_path: str) -> str:
    if english():
        if not summary["total"]:
            return "You have no pending tasks."
        lines = [
            f"Pending tasks: {summary['total']}. Analyzed: {summary['analyzed']}. "
            f"Overdue: {summary['overdue']}. Due soon: {summary['due_soon']}. High priority: {summary['high']}."
        ]
        top = [row for row in rows if row["priority"] == PRIORITY_HIGH][:3] or rows[:3]
        if top:
            lines.append("Handle first:")
            for index, row in enumerate(top, start=1):
                wait = f" (waiting days: {row['waiting_days']})" if row["waiting_days"] is not None else ""
                lines.append(f"{index}. {row['title']}{wait}")
        if inbox_path:
            lines.append(f"View all tasks in the approvals inbox ({inbox_path}).")
        return "\n".join(lines)
    if not summary["total"]:
        return "你当前没有待办事项。"
    parts = [f"你有 {summary['total']} 条待办（已分析 {summary['analyzed']} 条）"]
    parts.append(
        f"其中已逾期 {summary['overdue']} 条、即将到期 {summary['due_soon']} 条、高优先级 {summary['high']} 条"
    )
    lines = ["，".join(parts) + "。"]
    top = [row for row in rows if row["priority"] == PRIORITY_HIGH][:3] or rows[:3]
    if top:
        lines.append("优先处理：")
        for index, row in enumerate(top, start=1):
            waiting = f"｜已等待 {row['waiting_days']} 天" if row["waiting_days"] is not None else ""
            lines.append(
                f"{index}. {row['title']}（{row['biz_type_label']}｜{row['status_label']}｜"
                f"{row['risk_label']}{waiting}）"
            )
    if inbox_path:
        lines.append(f"可以在「审批待办中心」({inbox_path}) 查看全部并处理。")
    return "\n".join(lines)


async def _todo_brief(**kwargs) -> dict:
    data = TodoBriefInput(**kwargs)
    scope = resolve_scope()
    try:
        async with async_db_session() as db:
            auth = tool_auth()
            page = await InboxService(auth, db).page(
                KIND_TODO,
                page_no=1,
                page_size=data.limit,
                search=InboxQueryParam(flow_type=data.flow_type),
            )
            period_ids = {item.period_id for item in page.items if item.period_id}
            ends: dict[int, date | None] = {}
            if period_ids:
                rows = (
                    await db.execute(
                        select(PeriodModel.id, PeriodModel.end_date).where(PeriodModel.id.in_(period_ids))
                    )
                ).all()
                ends = {row.id: row.end_date for row in rows}
            pages = await accessible_pages(db, auth)

        today = datetime.now(UTC).date()
        allowed = {page_item["path"] for page_item in pages}
        inbox_path = next(
            (item["path"] for item in pages if item["permission"] == PERM_INBOX_QUERY), ""
        )
        rows = []
        for item in page.items:
            assessed = assess(item, period_end=ends.get(item.period_id), today=today)
            rows.append(
                {
                    "key": item.key,
                    "title": item.title,
                    "biz_type": item.biz_type,
                    "biz_type_label": item.biz_type_label,
                    "biz_id": item.biz_id,
                    "status_label": item.status_label,
                    "node_label": item.node_label or "",
                    "submitter_name": item.submitter_name or "",
                    "submitted_at": str(item.submitted_at or ""),
                    "period_code": item.period_code or "",
                    "path": _path(item.detail_path, allowed, inbox_path),
                    **assessed,
                }
            )
        rows.sort(key=lambda row: (-row["score"], row["key"]))
        if data.risk_only:
            rows = [row for row in rows if row["risk"] in {RISK_OVERDUE, RISK_DUE_SOON}]
        summary = {
            "total": page.total,
            "analyzed": len(page.items),
            "overdue": sum(1 for row in rows if row["risk"] == RISK_OVERDUE),
            "due_soon": sum(1 for row in rows if row["risk"] == RISK_DUE_SOON),
            "high": sum(1 for row in rows if row["priority"] == PRIORITY_HIGH),
        }
        links = (
            [{"title": "审批待办中心", "path": inbox_path, "reason": "查看并处理全部待办"}]
            if inbox_path
            else []
        )
        return ok_payload(
            scope,
            {"summary": summary, "items": rows, "links": links},
            # 待办是「审批引擎 + 业务表投影」的联合视图，没有单一物理表，用逻辑来源标识。
            source_table="perf_inbox",
            facts=[
                fact("我的待办总数", "当前身份", summary["total"], "条"),
                fact("待办逾期数", localize(f"已分析 {summary['analyzed']} 条", f"Analyzed {summary['analyzed']} tasks"), summary["overdue"], "条"),
                fact("待办即将到期数", localize(f"已分析 {summary['analyzed']} 条", f"Analyzed {summary['analyzed']} tasks"), summary["due_soon"], "条"),
                fact("高优先级待办数", localize(f"已分析 {summary['analyzed']} 条", f"Analyzed {summary['analyzed']} tasks"), summary["high"], "条"),
            ],
            warnings=["风险与优先级按考核周期结束日期与等待时长确定性计算，不替代业务审批判断。"],
            answer=_answer(summary, rows, inbox_path),
        )
    except Exception as exc:
        logger.warning(f"绩效工具失败 tool={TODO_BRIEF_TOOL} 错误类型={type(exc).__name__}")
        return error_payload(exc)


@register_artifact_extractor(TODO_BRIEF_TOOL)
def _todo_navigation(payload: dict):
    """待办结果附带可跳转入口；无权限入口时为空，不影响其余产物。"""
    if payload.get("status") != "ok":
        return []
    links = (payload.get("data") or {}).get("links") or []
    if not links:
        return []
    return [
        build_navigation(
            [
                {"title": link["title"], "path": link["path"], "reason": link.get("reason") or "", "permission": PERM_INBOX_QUERY}
                for link in links
            ],
            title="待办入口",
        )
    ]


def register_todo_tool() -> None:
    """注册待办摘要工具；重复调用保持幂等。"""
    if TOOL_REGISTRY.get(TODO_BRIEF_TOOL) is None:
        tool = StructuredTool.from_function(
            coroutine=_todo_brief,
            name=TODO_BRIEF_TOOL,
            description="汇总我的待办，按确定性规则计算逾期风险与优先级并给出处理顺序；只读，不执行审批。",
            args_schema=TodoBriefInput,
        )
        TOOL_REGISTRY.register(
            ToolSpec(
                name=TODO_BRIEF_TOOL,
                tool=tool,
                description="汇总我的待办，按确定性规则计算逾期风险与优先级并给出处理顺序；只读，不执行审批。",
                tags=["绩效", "待办", "审批", "只读"],
                required_permissions=frozenset({PERM_INBOX_QUERY}),
                side_effect="read",
                timeout_seconds=settings.AI_HARNESS_TOOL_TIMEOUT_SECONDS,
                output_schema=None,
                evidence_domains=frozenset({"perf"}),
            )
        )
