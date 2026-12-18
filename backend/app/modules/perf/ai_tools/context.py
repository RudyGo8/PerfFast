"""绩效业务工具的可信上下文：身份、页面范围、标准载荷与证据事实。

工具只读：所有业务数据都经由现有 Service 查询，权限与数据范围由 Service 内部判定；
这里仅把 Harness 的执行身份还原成 Service 需要的 ``AuthSchema``，并统一返回结构。
"""

import re
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from pydantic import ValidationError

from app.common.enums import RET
from app.core.base_schema import AuthSchema, CoreUserSchema
from app.core.exceptions import CustomException
from app.core.locale import english
from app.modules.ai.harness.contracts import current_run
from app.modules.ai.harness.evidence import Fact

PERF_DOMAIN = "perf"


def tool_auth() -> AuthSchema:
    """从当前 RunContext 还原业务身份；权限仍以登录态重新加载的结果为准。"""
    ctx = current_run.get()
    if ctx is None:
        raise PermissionError("工具缺少可信执行上下文")
    scope = dict(ctx.resolved_scope or {})
    identity = dict(scope.get("identity") or {})
    user = CoreUserSchema(
        id=ctx.principal.user_id,
        username=ctx.principal.username,
        is_superuser=ctx.principal.is_superuser,
        dept_id=identity.get("dept_id"),
    )
    return AuthSchema(
        user=user,
        is_admin=ctx.principal.is_superuser,
        permissions=list(ctx.principal.permissions),
        # 菜单授权范围随执行身份一起传递：导航类工具据此只返回可进入的页面。
        menu_ids=list(ctx.principal.menu_ids),
        identity=None if scope.get("identity", {}) is None else identity,
        allowed_role_codes=scope.get("allowed_role_codes"),
    )


def _as_int(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return None
    return parsed if parsed > 0 else None


def page_defaults() -> dict[str, Any]:
    """页面上下文里的部门/周期作为缺省值；显式参数优先。"""
    ctx = current_run.get()
    scope = dict(ctx.resolved_scope or {}) if ctx else {}
    page = dict(scope.get("page_context") or {})
    filters = dict(page.get("filters") or {})
    identity = dict(scope.get("identity") or {})
    # 页面既有扁平字段也有 filters；org_scope 表示多部门范围，工具按授权范围自行裁剪。
    return {
        "dept_id": _as_int(filters.get("dept_id"))
        or _as_int(page.get("dept_id"))
        or identity.get("dept_id"),
        "dept_name": filters.get("dept_name") or page.get("dept_name") or None,
        "dept_ids": page.get("org_scope") if isinstance(page.get("org_scope"), list) else None,
        "period_id": _as_int(filters.get("period_id")) or _as_int(page.get("period_id")),
        "period_code": filters.get("period_code") or page.get("period_code") or None,
    }


_YEAR_ONLY = re.compile(r"^\d{4}$")


def _period_code(value: Any) -> str | None:
    """模型常把年度当周期编码传入（如 2026）；这不是周期，按页面/当前周期执行。"""
    code = str(value or "").strip()
    return None if not code or _YEAR_ONLY.fullmatch(code) else code


def resolve_scope(*, dept_id: int | None = None, period_id: int | None = None, period_code: str | None = None) -> dict[str, Any]:
    defaults = page_defaults()
    return {
        "dept_id": dept_id if dept_id is not None else defaults["dept_id"],
        "period_id": period_id if period_id is not None else defaults["period_id"],
        "period_code": _period_code(period_code) or defaults["period_code"],
        "identity": dict((current_run.get().resolved_scope or {}).get("identity") or {}) if current_run.get() else {},
    }


def facts_extractor(payload: dict):
    """业务工具统一的事实提取：结构不合法的条目跳过，交给证据册记警告。

    事实值必须是可核验的有限数值；缺失值/文案值在事实生成端已被 ``fact`` 过滤，
    这里再兜一层，避免任何单条坏事实中断整轮回答。
    """
    for item in payload.get("facts") or []:
        if not isinstance(item, dict):
            continue
        try:
            yield Fact.model_validate(item)
        except ValidationError:
            continue


# Translate known business labels only. Unknown names and financial scales stay intact.
_METRICS_EN = {
    "我的待办总数": "My pending tasks",
    "待办逾期数": "Overdue tasks",
    "待办即将到期数": "Tasks due soon",
    "高优先级待办数": "High-priority tasks",
    "待办/已办任务数量": "Task count",
    "考核周期数量": "Assessment periods",
    "组织部门数量": "Departments",
    "组织用户数量": "Users",
    "指标数量": "Metrics",
    "指标总数": "Total metrics",
    "指标版本": "Metric version",
    "指标条数": "Metric rows",
    "指标历史使用次数": "Historical metric uses",
    "指标达成率": "Metric attainment",
    "指标健康度": "Metric health",
    "指标检索命中数": "Matching metrics",
    "指标推荐数量": "Recommended metrics",
    "经营合约数量": "Business contracts",
    "合约目标条数": "Contract targets",
    "当前合约指标数": "Current contract metrics",
    "战略主题数量": "Strategic themes",
    "战略承接数量": "Linked strategies",
    "自评指标数量": "Self-assessment metrics",
    "评价指标条数": "Evaluation metrics",
    "自评加权得分": "Weighted self-assessment score",
    "初审加权得分": "Weighted initial review score",
    "最终得分": "Final score",
    "综合得分均值": "Average overall score",
    "权重合计": "Total weight",
    "团队管理指标权重": "Team management weight",
    "强制阻断规则数": "Blocking rules",
    "审查规则总数": "Review rules",
    "提示规则数": "Warnings",
    "未评估规则数": "Unassessed rules",
    "同比增长率": "Year-over-year growth",
    "环比变化": "Change from previous period",
}
_SCOPES_EN = {
    "当前身份": "Current role", "当前范围": "Current scope", "全部": "All",
    "当前年度": "Current year", "当前部门": "Current department", "工作台": "Workspace",
}
_UNITS_EN = {
    "条": "records", "个": "items", "项": "items", "份": "documents", "人": "people",
    "次": "times", "分": "points", "版": "version", "天": "days", "元": "yuan", "万元": "ten thousand yuan",
}


def fact(metric: str, subject: str, value: Any, unit: str = "", period: str = "") -> dict[str, Any] | None:
    """业务事实：数值由 Service 返回，证据册按 ``required_domains`` 复核来源。

    没有可核验数值（``None`` / ``—`` / 非数值文案）时不产事实：缺失数据不是 0，
    也不能把「未评估」「未匹配」当成已核验的数值事实。
    """
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    if not number.is_finite():
        return None
    if english():
        metric = _METRICS_EN.get(metric, metric)
        subject = _SCOPES_EN.get(subject, subject)
        unit = _UNITS_EN.get(unit, unit)
    return {
        "metric": metric,
        "subject": subject,
        "value": str(value),
        "unit": unit,
        "period": period,
        "required_domains": [PERF_DOMAIN],
        "path": "",
    }


def provenance(source_table: str, batch: str | None = None) -> list[dict[str, Any]]:
    """只读查询的来源：实时库表快照，批次用周期或 live 标识。"""
    return [
        {
            "domain": PERF_DOMAIN,
            "source_system": "perf_fast",
            "source_table": source_table,
            "snapshot_at": datetime.now(UTC).isoformat(),
            "batch_id": batch or "live",
        }
    ]


def ok_payload(
    scope: dict[str, Any],
    data: dict[str, Any],
    *,
    source_table: str,
    facts: list[dict[str, Any]] | None = None,
    warnings: list[str] | None = None,
    answer: str | None = None,
) -> dict[str, Any]:
    payload = {
        "status": "ok",
        "scope": scope,
        "data": data,
        # 不可核验的数值（缺失/未评估）在 fact() 处返回 None，这里统一剔除。
        "facts": [item for item in (facts or []) if item],
        "provenance": provenance(source_table, batch=str(scope.get("period_code") or scope.get("period_id") or "live")),
        "warnings": warnings or [],
    }
    if answer:
        payload["answer"] = answer
    return payload


def error_payload(exc: Exception) -> dict[str, Any]:
    """业务错误转步骤结果：权限不足进入 permission_denied，其余按无效结果处理。"""
    if isinstance(exc, CustomException):
        message = exc.msg
        error_type = "permission_denied" if exc.code == RET.FORBIDDEN.code else "invalid_result"
    elif isinstance(exc, PermissionError):
        message = str(exc) or "无权限执行该查询"
        error_type = "permission_denied"
    else:
        message = "业务查询失败，未取得可核验结果"
        error_type = "invalid_result"
    return {"status": "error", "error": message, "error_type": error_type, "data": {}, "facts": [], "provenance": []}
