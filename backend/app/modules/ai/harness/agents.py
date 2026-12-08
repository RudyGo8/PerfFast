"""多智能体注册与委派契约：Manager 拆解任务，专业 Agent 在独立上下文执行。

设计约束：

- Agent 只是「职责 + 工具集合 + 技能归属 + 权限要求」的声明，不引入第二套 Runtime；
- 专业 Agent 执行的是确定性步骤（工具调用 + 证据提取），不额外调用模型，因此不设
  独立系统提示词：业务口径由 Skill 正文表达，避免为多智能体凭空增加模型调用；
- 子 Agent 复用父任务的预算、身份与冻结范围（``RunContext.child``），只收窄工具白名单；
- 委派深度受 ``AI_HARNESS_MAX_DEPTH`` 限制，子 Agent 不再派生下一层，避免循环委派；
- 没有可用工具的业务域不登记，不注册空壳 Agent 冒充能力；
- 调度仍按步骤 DAG，``SubTask`` 是「一个专业 Agent 负责的步骤集合」，
  其依赖来自步骤依赖，状态由其步骤聚合，不是另建一套执行器。
"""

from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.modules.ai.harness.contracts import MANAGER
from app.modules.ai.harness.planning import Plan, Step

TaskStatus = Literal["pending", "running", "completed", "partial", "failed", "skipped"]


@dataclass(frozen=True)
class AgentSpec:
    """一个专业智能体的声明；``tools`` 是唯一归属来源，同一工具不能属于两个 Agent。"""

    name: str
    title: str
    description: str
    tools: frozenset[str] = frozenset()
    skills: frozenset[str] = frozenset()
    required_permissions: frozenset[str] = frozenset()
    enabled: bool = True

    def allows(self, principal) -> bool:
        return principal.allows(self.required_permissions)

    def describe(self) -> dict:
        return {
            "name": self.name,
            "title": self.title,
            "description": self.description,
            "tools": sorted(self.tools),
            "skills": sorted(self.skills),
            "enabled": self.enabled,
        }


class AgentRegistry:
    """智能体登记表；未登记归属的工具由 Manager 直接执行。"""

    def __init__(self) -> None:
        self._specs: dict[str, AgentSpec] = {}
        self._owners: dict[str, str] = {}

    def register(self, spec: AgentSpec) -> AgentSpec:
        if not spec.name or spec.name in self._specs:
            raise ValueError(f"智能体标识为空或重复: {spec.name}")
        clashes = spec.tools & self._owners.keys()
        if clashes:
            raise ValueError(f"工具已有归属: {', '.join(sorted(clashes))}")
        self._specs[spec.name] = spec
        self._owners.update(dict.fromkeys(spec.tools, spec.name))
        return spec

    def get(self, name: str) -> AgentSpec | None:
        return self._specs.get(name)

    def all(self) -> dict[str, AgentSpec]:
        return dict(self._specs)

    def owner_of(self, tool: str) -> str:
        return self._owners.get(tool, MANAGER)

    def tools_of(self, name: str) -> frozenset[str]:
        spec = self._specs.get(name)
        return spec.tools if spec is not None else frozenset()

    def for_principal(self, principal) -> frozenset[str]:
        """当前身份可用的智能体：Manager 恒可用，专业 Agent 还需满足声明的权限。"""
        names = {MANAGER}
        names.update(spec.name for spec in self._specs.values() if spec.enabled and spec.allows(principal))
        return frozenset(names)

    def describe(self) -> list[dict]:
        return [spec.describe() for spec in self._specs.values()]


class SubTask(BaseModel):
    """Manager 拆出的子任务：一个专业 Agent + 它负责的步骤 + 对其他子任务的依赖。"""

    model_config = ConfigDict(extra="forbid")

    task_id: str = Field(min_length=1, max_length=32)
    agent: str = Field(min_length=1, max_length=64)
    title: str = Field(default="", max_length=64)
    step_ids: list[str] = Field(default_factory=list, max_length=128)
    dependencies: list[str] = Field(default_factory=list, max_length=128)


class SubAgentResult(SubTask):
    """子任务的结构化回传：状态、工具、证据数与耗时都由服务端写入。"""

    status: TaskStatus = "pending"
    tool_names: list[str] = Field(default_factory=list, max_length=128)
    evidence_count: int = Field(default=0, ge=0)
    duration_ms: int = Field(default=0, ge=0)
    error: str | None = None


AGENT_REGISTRY = AgentRegistry()


def register_agent(
    name: str,
    *,
    title: str,
    description: str,
    tools: frozenset[str] = frozenset(),
    skills: frozenset[str] = frozenset(),
    required_permissions: frozenset[str] = frozenset(),
    enabled: bool = True,
    registry: AgentRegistry | None = None,
) -> AgentSpec:
    """业务侧登记专业智能体的统一入口；重复登记直接报错，避免静默覆盖。"""
    return (registry or AGENT_REGISTRY).register(
        AgentSpec(
            name=name,
            title=title,
            description=description,
            tools=frozenset(tools),
            skills=frozenset(skills),
            required_permissions=frozenset(required_permissions),
            enabled=enabled,
        )
    )


def dispatch_plan(plan: Plan, *, agents: AgentRegistry | None = None) -> list[SubTask]:
    """把计划按工具归属拆成子任务。

    单步计划不委派：简单查数继续由 Manager 直接调用工具，保持现有快速路径。
    多步计划按计划顺序把同一智能体的连续步骤合成一个子任务：步骤在不同智能体之间
    交替时拆成串行子任务，依赖只指向更早的子任务，因此子任务图必然无环。
    """
    agents = agents or AGENT_REGISTRY
    if len(plan.steps) < 2:
        return []
    segments: list[tuple[str, list[Step]]] = []
    for step in plan.steps:
        owner = agents.owner_of(step.tool)
        if segments and segments[-1][0] == owner:
            segments[-1][1].append(step)
        else:
            segments.append((owner, [step]))
    if {owner for owner, _ in segments} == {MANAGER}:
        return []
    tasks = []
    task_of_step: dict[str, str] = {}
    for owner, owner_steps in segments:
        if owner == MANAGER:
            continue
        spec = agents.get(owner)
        task = SubTask(
            task_id=f"a{len(tasks) + 1}",
            agent=owner,
            title=spec.title if spec is not None else owner,
            step_ids=[step.step_id for step in owner_steps],
        )
        tasks.append(task)
        task_of_step.update({step.step_id: task.task_id for step in owner_steps})
    step_lookup = {step.step_id: step for step in plan.steps}
    for task in tasks:
        # 跨智能体依赖：上游步骤属于别的子任务时，该子任务必须先完成。
        dependencies = set()
        for step_id in task.step_ids:
            for upstream in step_lookup[step_id].dependencies:
                other = task_of_step.get(upstream)
                if other and other != task.task_id:
                    dependencies.add(other)
        task.dependencies = sorted(dependencies)
    return tasks
