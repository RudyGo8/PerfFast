"""绩效业务只读工具：复用现有 Service 与权限/数据范围。

禁止在工具内直接写 SQL；所有查询都调用对应业务 Service，AuthSchema 来自
Harness 的执行身份（权限在任务恢复时重新加载）。工具统一返回
``status/scope/data/provenance/facts``，数值事实供证据册核验。
"""

from typing import Any

from app.config.setting import settings
from app.core.database import async_db_session
from app.core.logger import logger
from app.modules.ai.harness.evidence import EXTRACTORS, register_evidence_extractor
from app.modules.ai.harness.tools.registry import TOOL_REGISTRY, ToolSpec
from app.modules.perf.contract.contract_schema import ContractQueryParam
from app.modules.perf.contract.contract_service import ContractService
from app.modules.perf.dashboard.dashboard_service import DashboardService
from app.modules.perf.inbox.schema import InboxQueryParam
from app.modules.perf.inbox.service import InboxService
from app.modules.perf.index.library_service import IndexLibraryService
from app.modules.perf.index.schema import IndexQueryParam
from app.modules.perf.org.dept_schema import DeptQueryParam
from app.modules.perf.org.dept_service import DeptService
from app.modules.perf.org.user_schema import PerfUserQueryParam
from app.modules.perf.org.user_service import PerfUserService
from app.modules.perf.period.period_schema import PeriodQueryParam
from app.modules.perf.period.period_service import PeriodService
from app.modules.perf.review.schema import SummaryQueryParam
from app.modules.perf.review.service import ReviewService, SummaryService
from app.modules.perf.strategy.strategy_schema import StrategyTreeQueryParam
from app.modules.perf.strategy.strategy_service import StrategyService
from langchain_core.tools import StructuredTool

from .agents import register_perf_agents
from .analytics import register_analytics_tools
from .context import error_payload, fact
from .context import facts_extractor as _facts_extractor
from .context import ok_payload, resolve_scope, tool_auth
from .contract import register_contract_tools
from .evaluation import register_evaluation_tools
from .memory_sources import register_perf_memory_sources
from .metric import register_metric_tools
from .navigation import NAVIGATION_TOOL, register_navigation_tool
from .rules import register_perf_intent_rules
from .schemas import (
    ContractDetailInput,
    ContractQueryInput,
    InboxQueryInput,
    IndexDetailInput,
    IndexQueryInput,
    OrgQueryInput,
    PerfToolResult,
    PeriodQueryInput,
    ReviewQueryInput,
    StrategyQueryInput,
    SummaryQueryInput,
    UserQueryInput,
    WorkbenchBriefInput,
)
from .todo import TODO_BRIEF_TOOL, register_todo_tool

PERF_DOMAIN = frozenset({"perf"})


def _dump(item: Any) -> dict:
    return item.model_dump(mode="json") if hasattr(item, "model_dump") else dict(item)


def _count_tree(nodes: list[dict]) -> int:
    return sum(1 + _count_tree(node.get("children") or []) for node in nodes)


async def _query_periods(**kwargs) -> dict:
    data = PeriodQueryInput(**kwargs)
    scope = resolve_scope()
    try:
        async with async_db_session() as db:
            result = await PeriodService(tool_auth(), db).page(
                1,
                data.limit,
                PeriodQueryParam(
                    period_code=data.period_code, is_current=data.current_only
                ),
            )
        return ok_payload(
            scope,
            {"items": [_dump(item) for item in result.items], "total": result.total},
            source_table="biz_period",
            facts=[fact("考核周期数量", "全部", result.total, "个")],
        )
    except Exception as exc:
        logger.warning(
            f"绩效工具失败 tool=perf_query_periods 错误类型={type(exc).__name__}"
        )
        return error_payload(exc)


async def _query_org(**kwargs) -> dict:
    data = OrgQueryInput(**kwargs)
    scope = resolve_scope()
    try:
        async with async_db_session() as db:
            tree = await DeptService(tool_auth(), db).tree(
                DeptQueryParam(name=data.keyword, status=data.status)
            )
        count = _count_tree(tree)
        return ok_payload(
            scope,
            {"items": tree, "total": count},
            source_table="sys_dept",
            facts=[fact("组织部门数量", "全部", count, "个")],
        )
    except Exception as exc:
        logger.warning(
            f"绩效工具失败 tool=perf_query_org 错误类型={type(exc).__name__}"
        )
        return error_payload(exc)


async def _query_users(**kwargs) -> dict:
    data = UserQueryInput(**kwargs)
    scope = resolve_scope(dept_id=data.dept_id)
    try:
        async with async_db_session() as db:
            result = await PerfUserService(tool_auth(), db).page(
                1,
                data.limit,
                PerfUserQueryParam(
                    name=data.keyword, dept_id=scope["dept_id"], status=data.status
                ),
            )
        return ok_payload(
            scope,
            {"items": [_dump(item) for item in result.items], "total": result.total},
            source_table="sys_user",
            facts=[fact("组织用户数量", "当前范围", result.total, "人")],
        )
    except Exception as exc:
        logger.warning(
            f"绩效工具失败 tool=perf_query_users 错误类型={type(exc).__name__}"
        )
        return error_payload(exc)


async def _query_indexes(**kwargs) -> dict:
    data = IndexQueryInput(**kwargs)
    scope = resolve_scope(dept_id=data.dept_id)
    try:
        async with async_db_session() as db:
            result = await IndexLibraryService(tool_auth(), db).page(
                1,
                data.limit,
                IndexQueryParam(
                    keyword=data.keyword,
                    index_type=data.index_type,
                    category=data.category,
                    dept_id=scope["dept_id"],
                    status=data.status,
                ),
            )
        return ok_payload(
            scope,
            {"items": [_dump(item) for item in result.items], "total": result.total},
            source_table="biz_index_library",
            facts=[fact("指标数量", "当前范围", result.total, "个")],
        )
    except Exception as exc:
        logger.warning(
            f"绩效工具失败 tool=perf_query_indexes 错误类型={type(exc).__name__}"
        )
        return error_payload(exc)


async def _index_detail(**kwargs) -> dict:
    data = IndexDetailInput(**kwargs)
    scope = resolve_scope()
    try:
        async with async_db_session() as db:
            item = await IndexLibraryService(tool_auth(), db).detail(data.index_id)
        payload = _dump(item)
        facts = [
            fact("指标版本", payload.get("name", ""), payload.get("version", 0), "版"),
            fact(
                "指标历史使用次数",
                payload.get("name", ""),
                payload.get("usage_count", 0),
                "次",
            ),
        ]
        return ok_payload(
            scope, {"item": payload}, source_table="biz_index_library", facts=facts
        )
    except Exception as exc:
        logger.warning(
            f"绩效工具失败 tool=perf_index_detail 错误类型={type(exc).__name__}"
        )
        return error_payload(exc)


APPROVAL_STATUS_LABELS = {
    "draft": "草稿",
    "pending_review": "待初审",
    "pending_emt": "待分管EMT审批",
    "pending_coo": "待COO审批",
    "pending_ceo": "待CEO审批",
    "ceo_approved": "已审批通过",
    "rejected": "已驳回",
}
SIGN_STATUS_LABELS = {
    "unsigned": "未签约",
    "sign_initiated": "发起签约",
    "party_b_signed": "乙方已签",
    "both_signed": "双方已签",
    "sign_rejected": "签约驳回",
}


def _status_facts(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """按审批/签约状态计数：审批进度类问题直接引用可核验的数值事实。"""
    facts: list[dict[str, Any]] = []
    for field, label, labels in (
        ("approval_status", "审批状态", APPROVAL_STATUS_LABELS),
        ("sign_status", "签约状态", SIGN_STATUS_LABELS),
    ):
        counts: dict[str, int] = {}
        for item in items:
            status = str(item.get(field) or "")
            counts[status] = counts.get(status, 0) + 1
        for status, count in counts.items():
            if status:
                facts.append(
                    fact(
                        f"{label}·{labels.get(status, status)}", "当前范围", count, "份"
                    )
                )
    return facts


async def _query_contracts(**kwargs) -> dict:
    data = ContractQueryInput(**kwargs)
    scope = resolve_scope(
        dept_id=data.dept_id, period_id=data.period_id, period_code=data.period_code
    )
    try:
        async with async_db_session() as db:
            result = await ContractService(tool_auth(), db).page(
                1,
                data.limit,
                ContractQueryParam(
                    period_id=scope["period_id"],
                    period_code=scope["period_code"],
                    dept_id=scope["dept_id"],
                    keyword=data.keyword,
                    approval_status=data.approval_status,
                    sign_status=data.sign_status,
                ),
            )
        items = [_dump(item) for item in result.items]
        facts = [fact("经营合约数量", "当前范围", result.total, "份")]
        # 只有取全了范围才有状态分布，被 limit 截断时不再给不完整的分组数字。
        if items and len(items) >= result.total:
            facts.extend(_status_facts(items))
        return ok_payload(
            scope,
            {"items": items, "total": result.total},
            source_table="biz_contract",
            facts=facts,
        )
    except Exception as exc:
        logger.warning(
            f"绩效工具失败 tool=perf_query_contracts 错误类型={type(exc).__name__}"
        )
        return error_payload(exc)


async def _contract_detail(**kwargs) -> dict:
    data = ContractDetailInput(**kwargs)
    scope = resolve_scope()
    try:
        async with async_db_session() as db:
            item = await ContractService(tool_auth(), db).detail(data.contract_id)
        payload = _dump(item)
        facts = [
            fact(
                "合约目标条数",
                payload.get("dept_name") or str(data.contract_id),
                payload.get("target_count", 0),
                "条",
            ),
        ]
        return ok_payload(
            scope, {"item": payload}, source_table="biz_contract", facts=facts
        )
    except Exception as exc:
        logger.warning(
            f"绩效工具失败 tool=perf_contract_detail 错误类型={type(exc).__name__}"
        )
        return error_payload(exc)


async def _query_strategy(**kwargs) -> dict:
    data = StrategyQueryInput(**kwargs)
    scope = resolve_scope()
    try:
        async with async_db_session() as db:
            tree = await StrategyService(tool_auth(), db).tree(
                StrategyTreeQueryParam(
                    year=data.year, period=data.period, quarter=data.quarter
                )
            )
        items = [_dump(item) for item in tree]
        return ok_payload(
            scope,
            {"items": items, "total": len(items)},
            source_table="biz_strategy",
            facts=[fact("战略主题数量", "当前年度", len(items), "个")],
        )
    except Exception as exc:
        logger.warning(
            f"绩效工具失败 tool=perf_query_strategy 错误类型={type(exc).__name__}"
        )
        return error_payload(exc)


async def _query_reviews(**kwargs) -> dict:
    data = ReviewQueryInput(**kwargs)
    scope = resolve_scope(dept_id=data.dept_id, period_code=data.period_code)
    try:
        async with async_db_session() as db:
            result = await ReviewService(tool_auth(), db).list_self_eval(
                scope["period_code"], scope["dept_id"]
            )
        payload = _dump(result)
        groups = payload.get("groups") or []
        item_count = sum(len(group.get("items") or []) for group in groups)
        return ok_payload(
            scope,
            {"review": payload, "total": item_count},
            source_table="biz_perf_self_eval",
            facts=[
                fact(
                    "自评指标数量",
                    payload.get("dept_name") or "当前部门",
                    item_count,
                    "项",
                )
            ],
        )
    except Exception as exc:
        logger.warning(
            f"绩效工具失败 tool=perf_query_reviews 错误类型={type(exc).__name__}"
        )
        return error_payload(exc)


async def _query_summary(**kwargs) -> dict:
    data = SummaryQueryInput(**kwargs)
    scope = resolve_scope(period_code=data.period_code)
    try:
        async with async_db_session() as db:
            result = await SummaryService(tool_auth(), db).page(
                1,
                data.limit,
                SummaryQueryParam(
                    period_code=scope["period_code"],
                    dept_type=data.dept_type,
                    keyword=data.keyword,
                    status=data.status,
                ),
            )
        items = [_dump(item) for item in result.items]
        facts = []
        for item in items:
            subject = item.get("dept_name") or str(item.get("dept_id", ""))
            period = item.get("period_code") or scope["period_code"] or ""
            for field, label in (
                ("comprehensive_score", "综合得分"),
                ("final_score", "绩效最终得分"),
            ):
                value = item.get(field)
                if value is not None:
                    facts.append(fact(label, subject, value, "分", period))
        return ok_payload(
            scope,
            {"items": items, "total": result.total},
            source_table="biz_perf_summary",
            facts=facts,
        )
    except Exception as exc:
        logger.warning(
            f"绩效工具失败 tool=perf_query_summary 错误类型={type(exc).__name__}"
        )
        return error_payload(exc)


async def _query_inbox(**kwargs) -> dict:
    data = InboxQueryInput(**kwargs)
    scope = resolve_scope(period_id=data.period_id)
    try:
        async with async_db_session() as db:
            result = await InboxService(tool_auth(), db).page(
                data.kind,
                page_no=1,
                page_size=data.limit,
                search=InboxQueryParam(
                    keyword=data.keyword,
                    flow_type=data.flow_type,
                    period_id=scope["period_id"],
                    dept_id=scope["dept_id"],
                ),
            )
        return ok_payload(
            scope,
            {"items": [_dump(item) for item in result.items], "total": result.total},
            # 待办是「审批引擎 + 业务表投影」的联合视图，没有单一物理表，用逻辑来源标识。
            source_table="perf_inbox",
            facts=[fact("待办/已办任务数量", data.kind, result.total, "条")],
        )
    except Exception as exc:
        logger.warning(
            f"绩效工具失败 tool=perf_query_inbox 错误类型={type(exc).__name__}"
        )
        return error_payload(exc)


async def _workbench_brief() -> dict:
    try:
        async with async_db_session() as db:
            dashboard = await DashboardService(tool_auth(), db).get_dashboard()
        period = dashboard.welcome.period_code or ""
        values = {row.key: row.value for row in dashboard.kpis}
        facts = []
        for row in dashboard.kpis:
            if row.value is not None:
                facts.append(
                    fact(row.label, "工作台", round(row.value, 1), row.unit, period)
                )
        return ok_payload(
            resolve_scope(period_code=period),
            {"kpis": values},
            source_table="dashboard",
            facts=facts,
            answer=dashboard.brief,
        )
    except Exception as exc:
        return error_payload(exc)


_FACTS_EXTRACTOR = None


_TOOL_DEFS: tuple[tuple[str, str, type, type, frozenset[str], Any, list[str]], ...] = (
    (
        "perf_workbench_brief",
        "读取当前工作台简报，包括个人待办、待审批、逾期任务和合约签约率。",
        WorkbenchBriefInput,
        PerfToolResult,
        frozenset({"module_perf:dashboard:query"}),
        _workbench_brief,
        ["绩效", "工作台", "只读"],
    ),
    (
        "perf_query_periods",
        "只读查询考核周期列表（编码、名称、当前周期）。不修改周期。",
        PeriodQueryInput,
        PerfToolResult,
        frozenset({"module_perf:period:query"}),
        _query_periods,
        ["绩效", "周期", "只读"],
    ),
    (
        "perf_query_org",
        "只读查询组织部门树（含业务画像），受当前身份数据范围限制。",
        OrgQueryInput,
        PerfToolResult,
        frozenset({"module_perf:dept:query"}),
        _query_org,
        ["绩效", "组织", "部门", "只读"],
    ),
    (
        "perf_query_users",
        "只读查询组织用户；缺省部门取页面上下文或当前业务身份部门。",
        UserQueryInput,
        PerfToolResult,
        frozenset({"module_perf:user:query"}),
        _query_users,
        ["绩效", "组织", "用户", "只读"],
    ),
    (
        "perf_query_indexes",
        "只读查询指标库（名称/编号/定义/类型/分类），不创建或修改指标。",
        IndexQueryInput,
        PerfToolResult,
        frozenset({"module_perf:index:query"}),
        _query_indexes,
        ["绩效", "指标库", "只读"],
    ),
    (
        "perf_index_detail",
        "只读查询单个指标详情与版本/使用次数。",
        IndexDetailInput,
        PerfToolResult,
        frozenset({"module_perf:index:query"}),
        _index_detail,
        ["绩效", "指标", "详情", "只读"],
    ),
    (
        "perf_query_contracts",
        "只读查询经营合约列表；周期/部门缺省取页面上下文或当前身份。",
        ContractQueryInput,
        PerfToolResult,
        frozenset({"module_perf:contract:query"}),
        _query_contracts,
        ["绩效", "经营合约", "只读"],
    ),
    (
        "perf_contract_detail",
        "只读查询经营合约详情与目标条数。",
        ContractDetailInput,
        PerfToolResult,
        frozenset({"module_perf:contract:query"}),
        _contract_detail,
        ["绩效", "经营合约", "详情", "只读"],
    ),
    (
        "perf_query_strategy",
        "只读查询战略主题/策略树；季度监控编辑范围仍按业务身份收口。",
        StrategyQueryInput,
        PerfToolResult,
        frozenset({"module_perf:strategy:query"}),
        _query_strategy,
        ["绩效", "战略", "只读"],
    ),
    (
        "perf_query_reviews",
        "只读查询部门自评表与指标项；缺省部门取页面上下文或当前身份。",
        ReviewQueryInput,
        PerfToolResult,
        frozenset({"module_perf:review:query"}),
        _query_reviews,
        ["绩效", "评价", "自评", "只读"],
    ),
    (
        "perf_query_summary",
        "只读查询绩效汇总得分（综合/最终得分），用于解释结果与口径。",
        SummaryQueryInput,
        PerfToolResult,
        frozenset({"module_perf:review:query"}),
        _query_summary,
        ["绩效", "汇总", "得分", "只读"],
    ),
    (
        "perf_query_inbox",
        "只读查询我的待办/已办/发起/抄送，不执行审批动作。",
        InboxQueryInput,
        PerfToolResult,
        frozenset({"module_perf:inbox:query"}),
        _query_inbox,
        ["绩效", "审批", "待办", "只读"],
    ),
)

TOOL_NAMES: tuple[str, ...] = tuple(item[0] for item in _TOOL_DEFS)

# 详情类工具的实体参数：计划校验时不得超出意图已确认的对象。
_ENTITY_KEYS: dict[str, frozenset[str]] = {
    "perf_index_detail": frozenset({"index_id"}),
    "perf_contract_detail": frozenset({"contract_id"}),
}


def register_perf_tools() -> None:
    """注册绩效只读工具与统一事实提取器；重复调用保持幂等。"""
    for (
        name,
        description,
        input_schema,
        output_schema,
        permissions,
        coroutine,
        tags,
    ) in _TOOL_DEFS:
        if TOOL_REGISTRY.get(name) is not None:
            continue
        tool = StructuredTool.from_function(
            coroutine=coroutine,
            name=name,
            description=description,
            args_schema=input_schema,
        )
        TOOL_REGISTRY.register(
            ToolSpec(
                name=name,
                tool=tool,
                description=description,
                tags=list(tags),
                required_permissions=permissions,
                side_effect="read",
                timeout_seconds=settings.AI_HARNESS_TOOL_TIMEOUT_SECONDS,
                entity_keys=_ENTITY_KEYS.get(name, frozenset()),
                output_schema=output_schema,
                evidence_domains=PERF_DOMAIN,
            )
        )
    # 导航与待办摘要同样走统一事实提取（导航无事实，返回空集合）。
    for name in (*TOOL_NAMES, NAVIGATION_TOOL, TODO_BRIEF_TOOL):
        if name not in EXTRACTORS:
            register_evidence_extractor(name)(_facts_extractor)
    register_navigation_tool()
    register_todo_tool()
    register_metric_tools()
    register_contract_tools()
    register_evaluation_tools()
    register_analytics_tools()
    register_perf_intent_rules()
    register_perf_agents()
    # 记忆关联指标/合约时的来源校验；登记一次，检索期按对象类型批量调用。
    register_perf_memory_sources()
