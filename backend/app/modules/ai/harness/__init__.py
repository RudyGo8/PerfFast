"""LangGraph Agent Harness（通用执行框架，不依赖任何业务模块）。

分层：

- ``contracts``：RunContext / Principal / Budget / 执行事件
- ``policy``：任务恢复时的身份重载与权限重算
- ``approval``：高风险操作的人工审批（LangGraph interrupt）
- ``checkpoint``：LangGraph PostgreSQL Checkpoint 生命周期
- ``middleware`` / ``context``：模型调用预算与上下文裁剪
- ``intent``：规则快路径 + 结构化模型分类 + 服务端实体/缺项校验
- ``agents``：智能体注册、计划拆解与子智能体结果契约
- ``planning``：有界计划契约、依赖与授权校验、模型提案计划
- ``evidence``：事实提取、来源与版本核验、结论核验
- ``runtime``：简单工作流与 Plan → Execute → Verify → Repair → Synthesize
- ``tasks`` / ``worker``：持久任务队列与执行器
- ``tools``：工具注册表与统一网关（含 MCP 适配）
"""

from app.modules.ai.harness.agents import (
    AGENT_REGISTRY,
    AgentRegistry,
    AgentSpec,
    SubAgentResult,
    SubTask,
    dispatch_plan,
    register_agent,
)
from app.modules.ai.harness.contracts import (
    Budget,
    BudgetExceeded,
    Principal,
    RunContext,
    current_run,
    persist_reserved_budget,
)
from app.modules.ai.harness.evidence import (
    Claim,
    Evidence,
    EvidenceBook,
    Fact,
    register_evidence_extractor,
    register_knowledge_extractor,
)
from app.modules.ai.harness.intent import IntentDecision, IntentRouter, IntentRule, clarification_message
from app.modules.ai.harness.planning import Plan, ResultBinding, Step, plan_from_tools, propose_plan, validate_plan
from app.modules.ai.harness.runtime import (
    build_model,
    build_planned_workflow,
    build_workflow,
    run_agent,
    run_planned_agent,
)
from app.modules.ai.harness.skills import SkillCatalog
from app.modules.ai.harness.tasks import TaskStore

__all__ = [
    "AGENT_REGISTRY",
    "AgentRegistry",
    "AgentSpec",
    "SubAgentResult",
    "SubTask",
    "dispatch_plan",
    "register_agent",
    "Budget",
    "BudgetExceeded",
    "Principal",
    "RunContext",
    "current_run",
    "persist_reserved_budget",
    "Claim",
    "Evidence",
    "EvidenceBook",
    "Fact",
    "register_evidence_extractor",
    "register_knowledge_extractor",
    "IntentDecision",
    "IntentRouter",
    "IntentRule",
    "clarification_message",
    "Plan",
    "ResultBinding",
    "SkillCatalog",
    "Step",
    "plan_from_tools",
    "propose_plan",
    "validate_plan",
    "build_model",
    "build_planned_workflow",
    "build_workflow",
    "run_agent",
    "run_planned_agent",
    "TaskStore",
]
