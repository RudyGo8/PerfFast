"""绩效域确定性意图规则：目标制定、待办摘要与页面导航不调用模型识别意图。

规则只做关键词与句式匹配，命中后仍由服务端按工具注册表、权限与实体校验生成计划；
未命中时照常交给模型分类，不影响其他问法。
"""

import re

from app.modules.ai.agent.rules import register_business_rule
from app.modules.ai.harness.intent import IntentDecision

# 「打开/进入/跳转」类指令，或「页面/菜单位置」配合找位置的说法，才按导航处理；
# 单独出现「当前页面」多是问该页数据，不能当作导航。
NAVIGATION_PREFIX = re.compile(r"^\s*(打开|进入|跳转到|跳到|带我去|带我进入|帮我打开|帮我进入)")
NAVIGATION_PAGE = re.compile(r"(页面|界面|菜单位置)")
NAVIGATION_HINT = re.compile(r"(在哪|哪里|怎么去|怎么进|入口|菜单|打开|进入|跳转)")
# 「系统/知识库有哪些页面」是找入口；「这个页面有哪些指标」是在问数据，不算导航。
NAVIGATION_LIST = re.compile(r"(系统|平台|知识库|菜单|后台|模块).{0,6}(有哪些|有什么)(页面|界面)|(有哪些|有什么)(页面|界面)")
# 待办类问法：只认待办与审批事项本身，不用「审批」单字，避免把审批进度问题误判为待办。
TODO_WORDS = re.compile(r"(待办|待我审批|待审批事项|审批事项|今天(该|先|要)做什么|今日重点|优先级)")
# 「优先级」「审批事项」也常出现在方法论提问里：没有第一人称或当天线索时交给模型分类。
TODO_METHOD = re.compile(r"(如何|怎么|怎样|为什么|什么是|方法论|原则|最佳实践|依据|口径|标准)")
TODO_PERSONAL = re.compile(r"(我的|待我|待办|我这边|今天(该|先|要)|今日重点)")

TODO_GOAL = "todo_summary"
NAVIGATION_GOAL = "navigate"
INDEX_GOAL = "index_count"
# 指标库/指标中心的数量问法：模型容易在列表工具与受控查询之间摇摆，固定到列表工具。
INDEX_LIST = re.compile(r"(指标库|指标中心|指标管理)")
INDEX_COUNT = re.compile(r"(多少|几个|几项|总数|数量)")
INDEX_ANALYTICS = re.compile(r"(未达标|达成|评分|得分|缺失|证据|贡献|趋势|风险|逾期|评价)")


def _match_risk_followup(text: str, history: list[str], context: dict) -> bool:
    """前端从风险条目发起的追问：页面已给出风险名称、对象与证据。"""
    page = context.get("page_context")
    return isinstance(page, dict) and page.get("followup") == "risk"


def _decide_risk_followup(text: str, history: list[str], context: dict) -> IntentDecision:
    # 只查风险规则包，不再让模型识别意图或扩展工具；周期/部门沿用页面范围。
    page = context.get("page_context") or {}
    parameters = {
        key: page[key]
        for key in ("period_code", "dept_id", "org_type")
        if page.get(key) not in (None, "")
    }
    return IntentDecision(intent="execute", goal="risk_followup", tools=["perf_analytics_risks"], parameters=parameters)


# 推荐追问是简报里固定的几类问题：直接指定确定性工具，省掉意图识别与完整规划。
_INSIGHT_FOLLOWUP_TOOLS = {
    "fail": ("perf_analytics_risks",),
    "missing": ("perf_data_query",),
    "target": ("perf_data_query",),
    "summary": ("perf_analytics_overview",),
}


def _match_insight_followup(text: str, history: list[str], context: dict) -> bool:
    page = context.get("page_context")
    return isinstance(page, dict) and page.get("followup") == "insight"


def _decide_insight_followup(text: str, history: list[str], context: dict) -> IntentDecision:
    page = context.get("page_context") or {}
    tools = list(_INSIGHT_FOLLOWUP_TOOLS.get(str(page.get("followup_id") or ""), ("perf_data_query",)))
    parameters = {
        key: page[key]
        for key in ("period_code", "dept_id", "org_type")
        if page.get(key) not in (None, "")
    }
    return IntentDecision(intent="execute", goal="insight_followup", tools=tools, parameters=parameters)


def _match_data_followup(text: str, history: list[str], context: dict) -> bool:
    """数据智能里的异常「问 AI」：异常对象、现象与建议已随页面上下文提供。"""
    page = context.get("page_context")
    return isinstance(page, dict) and page.get("followup") == "data"


def _decide_data_followup(text: str, history: list[str], context: dict) -> IntentDecision:
    # 页面已给出诊断结果，不再查工具或做多步规划，直接基于上下文组织回答。
    return IntentDecision(intent="general", goal="data_followup")


def _match_navigation(text: str, history: list[str], context: dict) -> bool:
    if re.fullmatch(r"我(?:想要|要|想)填(?:写|报)?自评[。！!]?|open self-assessment", text.strip(), re.I):
        return True
    if NAVIGATION_PREFIX.match(text):
        return True
    if NAVIGATION_LIST.search(text):
        return True
    return bool(NAVIGATION_PAGE.search(text) and NAVIGATION_HINT.search(text))


def _decide_navigation(text: str, history: list[str], context: dict) -> IntentDecision:
    # 原句作为导航查询词：页面名称必须由菜单匹配，规则不解析具体路由。
    return IntentDecision(intent="execute", goal=NAVIGATION_GOAL, tools=["perf_navigate"], parameters={"query": text})


def _match_index_count(text: str, history: list[str], context: dict) -> bool:
    # 「未达标指标有多少」属于分析，不是指标库清单，交给模型分类。
    return bool(INDEX_LIST.search(text) and INDEX_COUNT.search(text) and not INDEX_ANALYTICS.search(text))


def _decide_index_count(text: str, history: list[str], context: dict) -> IntentDecision:
    return IntentDecision(intent="execute", goal=INDEX_GOAL, tools=["perf_query_indexes"])


def _match_todo(text: str, history: list[str], context: dict) -> bool:
    if not TODO_WORDS.search(text):
        return False
    # 方法论提问（怎么排优先级、如何设计审批规则）不带第一人称时不是待办查询。
    return not (TODO_METHOD.search(text) and not TODO_PERSONAL.search(text))


def _decide_todo(text: str, history: list[str], context: dict) -> IntentDecision:
    return IntentDecision(intent="execute", goal=TODO_GOAL, tools=["perf_todo_brief"])


_TARGET_HELP = re.compile(
    r"^(?:请问|请教一下)?(?:经营合约(?:编制)?|合约编制|目标制定|这个页面|这里|这些指标)?"
    r"(?:怎么|如何|怎样)(?:填(?:写|报)?|编制|制定)(?:经营合约|目标|指标)?[呢呀啊嘛吗哦嗯?？。！!]*$"
)
_TARGET_COUNT = re.compile(
    r"^(?:请问|帮我看看|帮我查一下)?(?:当前|本期|这个|本部门|该|这里|这份)?"
    r"(?:目标制定|合约|经营合约|页面|目标|指标|合约指标|目标指标|目标制定指标)?(?:一共|共|总共)?"
    r"(?:有)?(?:多少|几)(?:个|项|条)?(?:目标|指标|合约指标)?[呢呀啊吗嗯?？。！!]*$"
)


def _on_target_page(text: str, history: list[str], context: dict) -> bool:
    page = context.get("page_context")
    return isinstance(page, dict) and page.get("path") == "/contract/target"


def _target_question(text: str, history: list[str], context: dict) -> IntentDecision | None:
    query = re.sub(r"\s+", "", text)
    if _TARGET_HELP.fullmatch(query):
        topic = "guide"
    elif _TARGET_COUNT.fullmatch(query) and ("目标" in query or "指标" in query):
        topic = "count"
    else:
        return None
    return IntentDecision(intent="execute", goal="contract_targets", tools=["perf_contract_context"],
                          parameters={"target_question": topic})


def _match_brief(text: str, history: list[str], context: dict) -> bool:
    return text.strip() in {"生成工作台简报", "生成工作台智能简报", "工作台简报"}


def _decide_brief(text: str, history: list[str], context: dict) -> IntentDecision:
    return IntentDecision(intent="execute", goal="workbench_brief", tools=["perf_workbench_brief"])


def register_perf_intent_rules() -> None:
    """登记绩效域规则；重复调用保持幂等。导航优先，避免「打开待办中心」被当成待办摘要。"""
    # 洞察追问必须先匹配：只依赖前端标记，不能被「审批/待办」等关键词规则抢走。
    register_business_rule("perf_insight_risk", _match_risk_followup, _decide_risk_followup)
    register_business_rule("perf_insight_followup", _match_insight_followup, _decide_insight_followup)
    register_business_rule("perf_data_followup", _match_data_followup, _decide_data_followup)
    register_business_rule("perf_workbench_brief", _match_brief, _decide_brief)
    register_business_rule("perf_contract_targets", _on_target_page, _target_question)
    register_business_rule("perf_navigation", _match_navigation, _decide_navigation)
    register_business_rule("perf_index_count", _match_index_count, _decide_index_count)
    register_business_rule("perf_todo", _match_todo, _decide_todo)
