"""通用意图规则：寒暄与致谢直接归类，省掉一次意图模型调用。

规则只做确定性匹配，不推断业务实体；命中后仍走通用问答路径，
不授予任何工具权限。
"""

import re

from app.modules.ai.harness.intent import IntentDecision, IntentRouter, RuleDecider, RuleMatcher

GREETING = re.compile(r"^\s*(你好|您好|哈喽|嗨|在吗|hi|hello|hey)[\s!！。,.，?？~～]*$", re.IGNORECASE)
THANKS = re.compile(r"^\s*(谢谢|多谢|感谢|辛苦了|thanks|thank you|thx)[\s!！。,.，?？~～]*$", re.IGNORECASE)
# 能力询问是纯通用问答，不需要查业务数据，也不该为一句话付两次模型调用。
CAPABILITY = re.compile(
    r"^\s*(你(能|可以)(帮我)?做(些)?什么|你(能|可以)(做)?什么|你会什么|what can you do)[\s!！。,.，?？~～]*$",
    re.IGNORECASE,
)
# 「你好，你能做什么」这类问候 + 能力询问，去掉问候前缀后同样按通用问答处理。
_GREETING_PREFIX = re.compile(r"^\s*(你好|您好|哈喽|嗨|hi|hello|hey)[\s，,、!！。.]*", re.IGNORECASE)


def _is_capability(text: str) -> bool:
    return bool(CAPABILITY.match(_GREETING_PREFIX.sub("", text)))


def _general(goal: str):
    def decide(text: str, history: list[str], context: dict) -> IntentDecision:
        return IntentDecision(intent="general", goal=goal)

    return decide


# 业务模块登记的确定性规则（如待办、导航）：只声明匹配与决策，不改变通用规则。
_BUSINESS_RULES: dict[str, tuple[RuleMatcher, RuleDecider]] = {}


def register_business_rule(name: str, match: RuleMatcher, decide: RuleDecider) -> None:
    """业务侧登记意图规则；同名重复登记以最后一次为准，避免重复启动叠加规则。"""
    _BUSINESS_RULES[name] = (match, decide)


def build_intent_router() -> IntentRouter:
    """默认意图路由：通用规则 → 业务规则 → 未命中交给模型分类。"""
    router = IntentRouter()
    router.add_rule("greeting", lambda text, history, context: bool(GREETING.match(text)), _general("greeting"))
    router.add_rule("thanks", lambda text, history, context: bool(THANKS.match(text)), _general("thanks"))
    router.add_rule("capability", lambda text, history, context: _is_capability(text), _general("capability"))
    for name, (match, decide) in _BUSINESS_RULES.items():
        router.add_rule(name, match, decide)
    return router
