"""绩效域确定性意图规则：待办摘要与页面导航不调用模型识别意图。

规则只做关键词与句式匹配，命中后仍由服务端按工具注册表、权限与实体校验生成计划；
未命中时照常交给模型分类，不影响其他问法。
"""

import re

from app.modules.ai.agent.rules import register_business_rule
from app.modules.ai.harness.intent import IntentDecision

# 「打开/进入/跳转」类指令，或明确提到「页面/菜单」，才按导航处理。
NAVIGATION_PREFIX = re.compile(r"^\s*(打开|进入|跳转到|跳到|带我去|带我进入|帮我打开|帮我进入)")
NAVIGATION_PAGE = re.compile(r"(页面|界面|菜单位置)")
# 待办类问法：只认待办与审批事项本身，不用「审批」单字，避免把审批进度问题误判为待办。
TODO_WORDS = re.compile(r"(待办|待我审批|待审批事项|审批事项|今天(该|先|要)做什么|今日重点|优先级)")

TODO_GOAL = "todo_summary"
NAVIGATION_GOAL = "navigate"


def _match_navigation(text: str, history: list[str], context: dict) -> bool:
    return bool(NAVIGATION_PREFIX.match(text) or NAVIGATION_PAGE.search(text))


def _decide_navigation(text: str, history: list[str], context: dict) -> IntentDecision:
    # 原句作为导航查询词：页面名称必须由菜单匹配，规则不解析具体路由。
    return IntentDecision(intent="execute", goal=NAVIGATION_GOAL, tools=["perf_navigate"], parameters={"query": text})


def _match_todo(text: str, history: list[str], context: dict) -> bool:
    return bool(TODO_WORDS.search(text))


def _decide_todo(text: str, history: list[str], context: dict) -> IntentDecision:
    return IntentDecision(intent="execute", goal=TODO_GOAL, tools=["perf_todo_brief"])


def register_perf_intent_rules() -> None:
    """登记绩效域规则；重复调用保持幂等。导航优先，避免「打开待办中心」被当成待办摘要。"""
    register_business_rule("perf_navigation", _match_navigation, _decide_navigation)
    register_business_rule("perf_todo", _match_todo, _decide_todo)
