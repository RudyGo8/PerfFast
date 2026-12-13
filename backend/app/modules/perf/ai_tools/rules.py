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
# 待办类问法：只认待办与审批事项本身，不用「审批」单字，避免把审批进度问题误判为待办。
TODO_WORDS = re.compile(r"(待办|待我审批|待审批事项|审批事项|今天(该|先|要)做什么|今日重点|优先级)")

TODO_GOAL = "todo_summary"
NAVIGATION_GOAL = "navigate"


def _match_navigation(text: str, history: list[str], context: dict) -> bool:
    if NAVIGATION_PREFIX.match(text):
        return True
    return bool(NAVIGATION_PAGE.search(text) and NAVIGATION_HINT.search(text))


def _decide_navigation(text: str, history: list[str], context: dict) -> IntentDecision:
    # 原句作为导航查询词：页面名称必须由菜单匹配，规则不解析具体路由。
    return IntentDecision(intent="execute", goal=NAVIGATION_GOAL, tools=["perf_navigate"], parameters={"query": text})


def _match_todo(text: str, history: list[str], context: dict) -> bool:
    return bool(TODO_WORDS.search(text))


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
    register_business_rule("perf_workbench_brief", _match_brief, _decide_brief)
    register_business_rule("perf_contract_targets", _on_target_page, _target_question)
    register_business_rule("perf_navigation", _match_navigation, _decide_navigation)
    register_business_rule("perf_todo", _match_todo, _decide_todo)
