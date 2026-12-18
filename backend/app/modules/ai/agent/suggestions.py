"""角色化快捷提问：按当前身份权限与页面场景生成确定性引导，不调用模型。

规则只引用真实权限标识与已有能力（待办、合约、指标、评价、战略、制度、导航），
权限来自会话（``AuthSchema.permissions``），页面来自前端发布的 ``page_context.page``；
前端传入的角色、部门等字段不参与授权判定。
"""

from dataclasses import dataclass

from app.core.admin import has_admin_privilege
from app.core.base_schema import AuthSchema
from app.core.locale import english


@dataclass(frozen=True)
class SuggestionRule:
    """一条快捷提问：label 是按钮文案，prompt 是实际发送的问题。"""

    id: str
    label: str
    prompt: str
    permission: str = ""
    pages: tuple[str, ...] = ()


# 页面级提问在前，通用提问在后；同类只取一次，最多返回 MAX_SUGGESTIONS 条。
RULES: tuple[SuggestionRule, ...] = (
    SuggestionRule(
        "page_contract",
        "本页合约情况",
        "总结当前页面这个考核周期的经营合约进度，并指出需要我处理的异常。",
        "module_perf:contract:query",
        (
            "ModulePerfContractTarget",
            "ModulePerfContractApproval",
            "ModulePerfContractSummary",
            "ModulePerfMyContract",
        ),
    ),
    SuggestionRule(
        "page_index",
        "指标口径",
        "帮我在指标库里找到相关指标，并说明指标口径与适用部门。",
        "module_perf:index:query",
        ("ModulePerfIndexLibrary", "ModulePerfIndexManagement"),
    ),
    SuggestionRule(
        "page_metric_recommend",
        "指标推荐",
        "按我所在部门推荐适合的绩效指标，并说明推荐依据。",
        "module_perf:index:query",
        ("ModulePerfIndexLibrary", "ModulePerfIndexManagement"),
    ),
    SuggestionRule(
        "page_inbox",
        "待办优先级",
        "按优先级排序我的待办，并说明哪些有逾期风险。",
        "module_perf:inbox:query",
        ("ModulePerfInbox",),
    ),
    SuggestionRule(
        "todo",
        "我的待办",
        "我的待办有哪些？按优先级列出，并说明有没有逾期风险。",
        "module_perf:inbox:query",
    ),
    SuggestionRule(
        "contract",
        "合约进度",
        "本季度经营合约的审批和签约进度如何？",
        "module_perf:contract:query",
    ),
    SuggestionRule(
        "index",
        "找指标",
        "帮我找一下指标库里的经营合约相关指标。",
        "module_perf:index:query",
    ),
    SuggestionRule(
        "summary",
        "绩效汇总",
        "这个周期各部门的绩效汇总得分是多少？",
        "module_perf:review:query",
    ),
    SuggestionRule(
        "strategy",
        "战略跟踪",
        "当前战略主题的季度监控进展如何？",
        "module_perf:strategy:query",
    ),
    SuggestionRule(
        "knowledge",
        "查制度",
        "经营合约管理制度的审批流程是什么？",
        "module_ai:rag:query",
    ),
)

EN_SUGGESTIONS = {
    "page_contract": {
        "label": "Contract overview",
        "prompt": "Summarize the business contract progress for the current assessment period on this page and point out anomalies I need to handle."
    },
    "page_index": {
        "label": "Metric definitions",
        "prompt": "Find relevant metrics in the metric library and explain their definitions and applicable departments."
    },
    "page_metric_recommend": {
        "label": "Metric recommendations",
        "prompt": "Recommend suitable performance metrics for my department and explain the basis."
    },
    "page_inbox": {
        "label": "To-do priorities",
        "prompt": "Sort my to-dos by priority and identify which carry overdue risk."
    },
    "todo": {
        "label": "My to-dos",
        "prompt": "What are my to-dos? List them by priority and flag any overdue risks."
    },
    "contract": {
        "label": "Contract progress",
        "prompt": "How is the approval and signing progress of this quarter's business contracts?"
    },
    "index": {
        "label": "Find metrics",
        "prompt": "Find business contract related metrics in the metric library."
    },
    "summary": {
        "label": "Performance summary",
        "prompt": "What are the performance summary scores of each department in this period?"
    },
    "strategy": {
        "label": "Strategy tracking",
        "prompt": "What is the quarterly tracking progress of the current strategy themes?"
    },
    "knowledge": {
        "label": "Policies",
        "prompt": "What is the approval process in the business contract management policy?"
    }
}

MAX_SUGGESTIONS = 4


def build_suggestions(
    auth: AuthSchema, page_context: dict | None, *, limit: int = MAX_SUGGESTIONS
) -> list[dict]:
    """当前身份可用的快捷提问；无权限的能力不出现在引导里。"""
    page = str((page_context or {}).get("page") or "")
    permissions = set(auth.permissions or [])
    is_admin = has_admin_privilege(auth)
    page_rules = [rule for rule in RULES if page and page in rule.pages]
    ordered = page_rules + [rule for rule in RULES if not rule.pages]
    seen: set[str] = set()
    items: list[dict] = []
    for rule in ordered:
        if rule.id in seen:
            continue
        seen.add(rule.id)
        if rule.permission and not (is_admin or rule.permission in permissions):
            continue
        copy = EN_SUGGESTIONS.get(rule.id) if english() else None
        items.append({"id": rule.id, **(copy or {"label": rule.label, "prompt": rule.prompt})})
        if len(items) >= limit:
            break
    return items
