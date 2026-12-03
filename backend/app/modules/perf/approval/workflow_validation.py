"""P2.1 流程定义校验。

只做结构与协议校验，不解析处理人、不执行条件、不触碰业务表：
- 结构错误（重复 key、缺失 START/END、悬空连线、环、分支缺省边缺失、节点能力不完整）→ errors；
- 业务规则未明确（未注册的服务、未声明的变量、缺失操作白名单、未知节点配置）→ warnings。

errors 与 warnings 任一非空都不可发布，符合「未明确或存在冲突的业务规则只能保存为草稿」。
"""

from __future__ import annotations

from collections import defaultdict, deque
from collections.abc import Iterable

from app.modules.perf.constants import ALL_ROLES, PERIOD_MAPPED_ROLES, ROLE_EDITOR

from .workflow_constants import (
    CONDITION_CONTEXT_FIELDS,
    CONDITION_OPS,
    HANDLER_BIZ_CREATOR,
    HANDLER_BUSINESS_OWNER,
    HANDLER_NODE_TYPES,
    HANDLER_PREVIOUS_ASSIGNEE,
    HANDLER_RELATIONS,
    MAX_CONDITION_DEPTH,
    MAX_CONDITION_ITEMS,
    MODE_REQUIRED_NODE_TYPES,
    NODE_CC,
    NODE_CONDITION,
    NODE_CONFIG_KEYS,
    NODE_END,
    NODE_JOIN,
    NODE_PARALLEL,
    NODE_REQUIRED_OPERATIONS,
    NODE_SERVICE,
    NODE_START,
    NODE_TYPE_OPERATIONS,
    NODE_TYPES,
    REJECT_PREVIOUS,
    REJECT_SPECIAL_TARGETS,
    SKIP_DUPLICATE_NODE_TYPES,
    SUPPORTED_SCHEMA_VERSIONS,
)
from .workflow_schema import (
    WorkflowConditionGroupSchema,
    WorkflowConditionSchema,
    WorkflowDefinitionDocument,
    WorkflowEdgeSchema,
    WorkflowNodeSchema,
    WorkflowValidationIssueSchema,
    WorkflowValidationResultSchema,
)


class _Issues:
    """校验问题收集器。"""

    def __init__(self) -> None:
        self.errors: list[WorkflowValidationIssueSchema] = []
        self.warnings: list[WorkflowValidationIssueSchema] = []

    def error(self, code: str, message: str, *, node_key: str | None = None, edge_key: str | None = None) -> None:
        self.errors.append(
            WorkflowValidationIssueSchema(code=code, message=message, node_key=node_key, edge_key=edge_key)
        )

    def warn(self, code: str, message: str, *, node_key: str | None = None, edge_key: str | None = None) -> None:
        self.warnings.append(
            WorkflowValidationIssueSchema(code=code, message=message, node_key=node_key, edge_key=edge_key)
        )

    def result(self) -> WorkflowValidationResultSchema:
        return WorkflowValidationResultSchema(errors=self.errors, warnings=self.warnings)


def validate_definition(
    document: WorkflowDefinitionDocument,
    *,
    registered_services: Iterable[str] = (),
) -> WorkflowValidationResultSchema:
    """校验流程定义文档。

    `registered_services` 是业务适配器注册的服务键集合（P2.2 注入）；未注册的 SERVICE 节点
    属于「业务规则未明确」，只给出 warning，但会阻止发布。
    """
    issues = _Issues()
    if document.schema_version not in SUPPORTED_SCHEMA_VERSIONS:
        issues.error("UNSUPPORTED_SCHEMA_VERSION", f"不支持的协议版本：{document.schema_version}")
        return issues.result()
    if not document.nodes:
        issues.error("NO_NODES", "流程定义至少需要一个节点")
        return issues.result()

    node_keys = [node.key for node in document.nodes]
    for key in sorted({key for key in node_keys if node_keys.count(key) > 1}):
        issues.error("NODE_DUPLICATE", f"节点 key 重复：{key}", node_key=key)
    names = [variable.name for variable in document.variables]
    for name in sorted({name for name in names if names.count(name) > 1}):
        issues.error("VARIABLE_DUPLICATE", f"流程变量名重复：{name}")
    for variable in document.variables:
        if variable.type == "enum" and not variable.enum_values:
            issues.warn("VARIABLE_ENUM_VALUES", f"枚举变量未提供可选值：{variable.name}")
        if variable.type != "enum" and variable.enum_values is not None:
            issues.warn("VARIABLE_ENUM_UNEXPECTED", f"非枚举变量设置了 enum_values：{variable.name}")

    nodes = {node.key: node for node in document.nodes}
    _check_start_end(nodes, document.edges, issues)
    _check_edges(nodes, document.edges, issues)
    _check_graph(nodes, document.edges, issues)
    _check_parallel_join(nodes, document.edges, issues)
    _check_conditions(document, issues)

    services = set(registered_services)
    for node in document.nodes:
        _check_node(node, nodes, document.edges, services, issues)

    return issues.result()


def _check_start_end(
    nodes: dict[str, WorkflowNodeSchema], edges: list[WorkflowEdgeSchema], issues: _Issues
) -> None:
    starts = [node for node in nodes.values() if node.type == NODE_START]
    ends = [node for node in nodes.values() if node.type == NODE_END]
    if len(starts) != 1:
        issues.error("START_COUNT", f"流程必须有且仅有一个 START 节点，当前 {len(starts)} 个")
    if not ends:
        issues.error("END_COUNT", "流程至少需要一个 END 节点")

    for edge in edges:
        source = nodes.get(edge.source)
        target = nodes.get(edge.target)
        if source is not None and source.type == NODE_END:
            issues.error("END_HAS_OUTGOING", f"END 节点 {source.key} 不能有出边", edge_key=edge.key)
        if target is not None and target.type == NODE_START:
            issues.error("START_HAS_INCOMING", f"START 节点 {target.key} 不能有入边", edge_key=edge.key)


def _check_edges(
    nodes: dict[str, WorkflowNodeSchema], edges: list[WorkflowEdgeSchema], issues: _Issues
) -> None:
    seen: set[str] = set()
    for edge in edges:
        if edge.key in seen:
            issues.error("EDGE_DUPLICATE", f"连线 key 重复：{edge.key}", edge_key=edge.key)
        seen.add(edge.key)
        if edge.source not in nodes:
            issues.error("EDGE_SOURCE_MISSING", f"连线 {edge.key} 的起点不存在：{edge.source}", edge_key=edge.key)
        if edge.target not in nodes:
            issues.error("EDGE_TARGET_MISSING", f"连线 {edge.key} 的终点不存在：{edge.target}", edge_key=edge.key)
        if edge.source == edge.target:
            issues.error("EDGE_SELF_LOOP", f"连线 {edge.key} 不能自环", edge_key=edge.key)

    outgoing: dict[str, list[WorkflowEdgeSchema]] = defaultdict(list)
    incoming: dict[str, list[WorkflowEdgeSchema]] = defaultdict(list)
    for edge in edges:
        outgoing[edge.source].append(edge)
        incoming[edge.target].append(edge)

    for node in nodes.values():
        out_count = len(outgoing[node.key])
        in_count = len(incoming[node.key])
        if node.type == NODE_START:
            if out_count != 1:
                issues.error("START_OUTGOING", f"START 节点必须恰好有一条出边，当前 {out_count} 条", node_key=node.key)
            if in_count:
                issues.error("START_INCOMING", "START 节点不能有入边", node_key=node.key)
        elif node.type == NODE_END:
            if out_count:
                issues.error("END_OUTGOING", "END 节点不能有出边", node_key=node.key)
            if not in_count:
                issues.error("END_INCOMING", "END 节点必须至少有一条入边", node_key=node.key)
        elif node.type in (NODE_CONDITION, NODE_PARALLEL):
            if out_count < 2:
                issues.error(f"{node.type}_OUTGOING", f"{node.type} 节点至少需要两条出边，当前 {out_count} 条", node_key=node.key)
        elif node.type == NODE_JOIN:
            if in_count < 2:
                issues.error("JOIN_INCOMING", f"JOIN 节点至少需要两条入边，当前 {in_count} 条", node_key=node.key)
            if out_count != 1:
                issues.error("JOIN_OUTGOING", f"JOIN 节点必须恰好有一条出边，当前 {out_count} 条", node_key=node.key)
        elif node.type in HANDLER_NODE_TYPES or node.type in (NODE_CC, NODE_SERVICE):
            if out_count != 1:
                issues.error("LINEAR_OUTGOING", f"{node.type} 节点必须恰好有一条出边，当前 {out_count} 条", node_key=node.key)

        if node.type != NODE_CONDITION:
            conditional = [edge for edge in outgoing[node.key] if edge.condition is not None or edge.is_default]
            if conditional:
                issues.error(
                    "CONDITION_ON_NORMAL_NODE",
                    f"只有 CONDITION 节点可以发出条件边：{node.key}",
                    node_key=node.key,
                )
        else:
            branches = outgoing[node.key]
            defaults = [edge for edge in branches if edge.is_default]
            priorities = [edge.priority for edge in branches]
            if len(priorities) != len(set(priorities)):
                issues.error(
                    "CONDITION_PRIORITY_DUPLICATE",
                    f"CONDITION 节点 {node.key} 的分支优先级不能重复",
                    node_key=node.key,
                )
            if len(defaults) != 1:
                issues.error(
                    "CONDITION_DEFAULT",
                    f"CONDITION 节点 {node.key} 必须有且仅有一条默认边，当前 {len(defaults)} 条",
                    node_key=node.key,
                )
            else:
                conditional_priorities = [edge.priority for edge in branches if not edge.is_default]
                if conditional_priorities and defaults[0].priority <= max(conditional_priorities):
                    issues.error(
                        "DEFAULT_PRIORITY",
                        "默认边必须最后匹配，其优先级需大于所有条件边",
                        edge_key=defaults[0].key,
                    )
            for edge in branches:
                if edge.is_default and edge.condition is not None:
                    issues.error("DEFAULT_WITH_CONDITION", f"默认边 {edge.key} 不能同时配置条件", edge_key=edge.key)
                if not edge.is_default and edge.condition is None:
                    issues.error("BRANCH_WITHOUT_CONDITION", f"条件边 {edge.key} 缺少条件", edge_key=edge.key)


def _check_graph(
    nodes: dict[str, WorkflowNodeSchema], edges: list[WorkflowEdgeSchema], issues: _Issues
) -> None:
    starts = [node.key for node in nodes.values() if node.type == NODE_START]
    ends = {node.key for node in nodes.values() if node.type == NODE_END}
    if len(starts) != 1 or not ends:
        return

    adjacency: dict[str, list[str]] = defaultdict(list)
    indegree = dict.fromkeys(nodes, 0)
    for edge in edges:
        if edge.source in nodes and edge.target in nodes:
            adjacency[edge.source].append(edge.target)
            indegree[edge.target] += 1

    start = starts[0]
    queue = deque([start])
    reachable: set[str] = set()
    while queue:
        key = queue.popleft()
        if key in reachable:
            continue
        reachable.add(key)
        queue.extend(adjacency[key])
    for key in sorted(set(nodes) - reachable):
        issues.error("UNREACHABLE_NODE", f"节点从 START 不可达：{key}", node_key=key)

    reverse: dict[str, list[str]] = defaultdict(list)
    for source, targets in adjacency.items():
        for target in targets:
            reverse[target].append(source)
    queue = deque(ends)
    can_reach_end: set[str] = set()
    while queue:
        key = queue.popleft()
        if key in can_reach_end:
            continue
        can_reach_end.add(key)
        queue.extend(reverse[key])
    for key in sorted(set(nodes) - can_reach_end):
        issues.error("DEAD_END_NODE", f"节点无法到达任何 END：{key}", node_key=key)

    order = [key for key, degree in indegree.items() if degree == 0]
    visited = 0
    degrees = dict(indegree)
    while order:
        key = order.pop()
        visited += 1
        for target in adjacency[key]:
            degrees[target] -= 1
            if degrees[target] == 0:
                order.append(target)
    if visited != len(nodes):
        cycle_nodes = sorted(key for key, degree in degrees.items() if degree > 0)
        issues.error("GRAPH_CYCLE", f"流程定义必须是 DAG，存在环：{', '.join(cycle_nodes)}")


def _check_parallel_join(
    nodes: dict[str, WorkflowNodeSchema], edges: list[WorkflowEdgeSchema], issues: _Issues
) -> None:
    """并行分支必须与唯一 JOIN 配对，且 JOIN 的每条入边都来自该并行网关。

    参考 Flowable 并行网关的汇聚语义：JOIN 等待来自同一 split 的所有分支；
    SpiffWorkflow 的任务树也要求 split/join 成对，否则分支会永久等待（死锁）。
    """
    adjacency: dict[str, list[str]] = defaultdict(list)
    for edge in edges:
        if edge.source in nodes and edge.target in nodes:
            adjacency[edge.source].append(edge.target)

    parallels = [node.key for node in nodes.values() if node.type == NODE_PARALLEL]
    joins = [node.key for node in nodes.values() if node.type == NODE_JOIN]
    ends = {node.key for node in nodes.values() if node.type == NODE_END}
    if not parallels and not joins:
        return

    starts = [node.key for node in nodes.values() if node.type == NODE_START]
    if len(starts) != 1:
        return  # START 缺失已在 _check_start_end 报错

    def reachable_any(source: str, targets: set[str], blocked: str | None = None) -> bool:
        if source == blocked:
            return False
        stack = [source]
        seen: set[str] = set()
        while stack:
            key = stack.pop()
            if key in targets:
                return True
            if key in seen or key == blocked:
                continue
            seen.add(key)
            stack.extend(adjacency[key])
        return False

    def reachable(source: str, target: str, blocked: str | None = None) -> bool:
        return reachable_any(source, {target}, blocked)

    # JOIN -> 最近的并行网关（移除该网关后 START 无法再到达 JOIN）
    join_parallel: dict[str, str] = {}
    for join in joins:
        candidates = [
            parallel
            for parallel in parallels
            if reachable(parallel, join) and not reachable(starts[0], join, blocked=parallel)
        ]
        if not candidates:
            issues.error("JOIN_WITHOUT_PARALLEL", f"JOIN 节点 {join} 未与任何并行网关配对", node_key=join)
            continue
        nearest = [
            parallel
            for parallel in candidates
            if not any(other != parallel and reachable(parallel, other) for other in candidates)
        ]
        if len(nearest) != 1:
            issues.error("JOIN_MULTI_PARALLEL", f"JOIN 节点 {join} 同时汇聚多个并行网关", node_key=join)
            continue
        join_parallel[join] = nearest[0]

    parallel_joins: dict[str, list[str]] = defaultdict(list)
    for join, parallel in join_parallel.items():
        parallel_joins[parallel].append(join)

    for parallel in parallels:
        matched = parallel_joins.get(parallel, [])
        if not matched:
            issues.error("PARALLEL_WITHOUT_JOIN", f"并行网关 {parallel} 没有配对 JOIN", node_key=parallel)
            continue
        if len(matched) > 1:
            issues.error("PARALLEL_MULTI_JOIN", f"并行网关 {parallel} 汇聚到多个 JOIN", node_key=parallel)
            continue
        join = matched[0]
        for edge in edges:
            if edge.source == parallel and not reachable(edge.target, join):
                issues.error(
                    "PARALLEL_BRANCH_UNJOINED",
                    f"并行分支 {edge.target} 未汇聚到配对的 JOIN {join}",
                    node_key=parallel,
                    edge_key=edge.key,
                )
            if edge.source == parallel and reachable_any(edge.target, ends, blocked=join):
                issues.error(
                    "PARALLEL_BRANCH_BYPASS_JOIN",
                    f"并行分支 {edge.target} 存在绕过 JOIN {join} 直达 END 的路径",
                    node_key=parallel,
                    edge_key=edge.key,
                )
            if edge.target == join and not reachable(parallel, edge.source):
                issues.error(
                    "JOIN_BRANCH_FOREIGN",
                    f"JOIN {join} 的入边 {edge.source} 不来自配对并行网关 {parallel}",
                    node_key=join,
                    edge_key=edge.key,
                )


def _check_conditions(document: WorkflowDefinitionDocument, issues: _Issues) -> None:
    declared = {variable.name for variable in document.variables}

    def walk(condition: WorkflowConditionSchema | WorkflowConditionGroupSchema, *, node_key: str, edge_key: str, depth: int) -> None:
        if isinstance(condition, WorkflowConditionGroupSchema):
            if depth > MAX_CONDITION_DEPTH:
                issues.error("CONDITION_DEPTH", f"条件嵌套超过 {MAX_CONDITION_DEPTH} 层", node_key=node_key, edge_key=edge_key)
                return
            if len(condition.conditions) > MAX_CONDITION_ITEMS:
                issues.error("CONDITION_SIZE", f"条件项超过 {MAX_CONDITION_ITEMS} 条", node_key=node_key, edge_key=edge_key)
            for child in condition.conditions:
                walk(child, node_key=node_key, edge_key=edge_key, depth=depth + 1)
            return
        if condition.op not in CONDITION_OPS:
            issues.error("CONDITION_OP", f"不支持的条件运算符：{condition.op}", node_key=node_key, edge_key=edge_key)
        field = condition.field
        if field.startswith("vars."):
            name = field.split(".", 1)[1]
            if name not in declared:
                issues.warn(
                    "UNDECLARED_VARIABLE",
                    f"条件引用了未声明的变量：{name}",
                    node_key=node_key,
                    edge_key=edge_key,
                )
        elif field.startswith("context."):
            name = field.split(".", 1)[1]
            if name not in CONDITION_CONTEXT_FIELDS:
                issues.error(
                    "UNKNOWN_CONTEXT_FIELD",
                    f"条件引用了未知上下文：{name}",
                    node_key=node_key,
                    edge_key=edge_key,
                )

    for edge in document.edges:
        if edge.condition is not None:
            walk(edge.condition, node_key=edge.source, edge_key=edge.key, depth=0)


def _check_node_operations(node: WorkflowNodeSchema, issues: _Issues) -> None:
    """操作白名单：未知操作是协议冲突；缺核心操作视为业务规则未明确。"""
    required = NODE_REQUIRED_OPERATIONS.get(node.type, frozenset())
    missing = sorted(required - set(node.operations))
    if missing:
        issues.warn(
            "OPERATIONS_INCOMPLETE",
            f"{node.type} 节点未声明核心操作：{', '.join(missing)}",
            node_key=node.key,
        )
    allowed = NODE_TYPE_OPERATIONS.get(node.type, frozenset())
    for operation in sorted(set(node.operations) - allowed):
        issues.error("OPERATION_UNKNOWN", f"{node.type} 节点不支持操作：{operation}", node_key=node.key)


def _check_node(
    node: WorkflowNodeSchema,
    nodes: dict[str, WorkflowNodeSchema],
    edges: list[WorkflowEdgeSchema],
    registered_services: set[str],
    issues: _Issues,
) -> None:
    if node.type not in NODE_TYPES:
        issues.error("NODE_TYPE", f"未知节点类型：{node.type}", node_key=node.key)
        return

    if len(node.operations) != len(set(node.operations)):
        issues.error("OPERATION_DUPLICATE", "节点操作不能重复", node_key=node.key)
    if len(node.fields) != len(set(node.fields)):
        issues.error("FIELD_DUPLICATE", "节点字段不能重复", node_key=node.key)

    if node.type in HANDLER_NODE_TYPES:
        if node.handler is None:
            issues.error("HANDLER_MISSING", f"{node.type} 节点必须配置处理人规则", node_key=node.key)
        if node.type in MODE_REQUIRED_NODE_TYPES and node.approve_mode is None:
            issues.error("APPROVE_MODE_MISSING", f"{node.type} 节点必须声明 approve_mode", node_key=node.key)
        if node.type not in MODE_REQUIRED_NODE_TYPES and node.approve_mode is not None:
            issues.warn(
                "APPROVE_MODE_UNNECESSARY",
                f"{node.type} 节点不需要 approve_mode，运行时会按 ANY 处理",
                node_key=node.key,
            )
        _check_node_operations(node, issues)
    elif node.type == NODE_CC:
        if node.handler is None:
            issues.error("CC_HANDLER_MISSING", "CC 节点必须配置抄送人规则", node_key=node.key)
        if node.approve_mode is not None:
            issues.error("APPROVE_MODE_UNEXPECTED", "CC 节点不能配置 approve_mode", node_key=node.key)
        if node.fields:
            issues.error("FIELDS_UNEXPECTED", "CC 节点不能声明可编辑字段", node_key=node.key)
        _check_node_operations(node, issues)
    else:
        if node.handler is not None:
            issues.error("HANDLER_UNEXPECTED", f"{node.type} 节点不能配置处理人规则", node_key=node.key)
        if node.approve_mode is not None:
            issues.error("APPROVE_MODE_UNEXPECTED", f"{node.type} 节点不能配置 approve_mode", node_key=node.key)
        if node.operations:
            issues.error("OPERATIONS_UNEXPECTED", f"{node.type} 节点不能声明操作白名单", node_key=node.key)
        if node.fields:
            issues.error("FIELDS_UNEXPECTED", f"{node.type} 节点不能声明可编辑字段", node_key=node.key)

    if node.skip_duplicate and node.type not in SKIP_DUPLICATE_NODE_TYPES:
        issues.error(
            "SKIP_DUPLICATE_UNSUPPORTED",
            f"{node.type} 节点不能配置重复审批跳过",
            node_key=node.key,
        )

    if node.type in (NODE_START, NODE_END, NODE_CONDITION, NODE_PARALLEL, NODE_JOIN, NODE_CC, NODE_SERVICE) and node.reject_to is not None:
        issues.error("REJECT_UNEXPECTED", f"{node.type} 节点不能配置驳回目标", node_key=node.key)
    if node.reject_to is not None:
        _check_reject_target(node, nodes, edges, issues)

    if node.handler is not None:
        _check_handler(node, issues)

    if node.type == NODE_SERVICE:
        allowed_keys = NODE_CONFIG_KEYS[NODE_SERVICE]
        unknown_keys = sorted(set(node.config) - allowed_keys)
        for key in unknown_keys:
            issues.warn("CONFIG_UNKNOWN_KEY", f"SERVICE 节点存在未识别配置：{key}", node_key=node.key)
        service = node.config.get("service")
        if not isinstance(service, str) or not service.strip():
            issues.error("SERVICE_MISSING", "SERVICE 节点必须在 config.service 指定服务键", node_key=node.key)
        elif service not in registered_services:
            issues.warn(
                "UNREGISTERED_SERVICE",
                f"SERVICE 节点引用了未注册的业务服务：{service}",
                node_key=node.key,
            )
    else:
        allowed_keys = NODE_CONFIG_KEYS.get(node.type, frozenset())
        unknown_keys = sorted(set(node.config) - allowed_keys)
        for key in unknown_keys:
            issues.warn("CONFIG_UNKNOWN_KEY", f"{node.type} 节点存在未识别配置：{key}", node_key=node.key)

    # 条件节点只能引用业务变量/上下文；已由 _check_conditions 统一校验。


def _check_handler(node: WorkflowNodeSchema, issues: _Issues) -> None:
    handler = node.handler
    assert handler is not None
    if handler.mode == "USER":
        if not handler.user_ids:
            issues.error("HANDLER_USER_EMPTY", "USER 模式必须提供 user_ids", node_key=node.key)
        if handler.role_codes or handler.relation:
            issues.error("HANDLER_PARAM_CONFLICT", "USER 模式不能同时提供角色或关系", node_key=node.key)
        if any(user_id < 1 for user_id in handler.user_ids):
            issues.error("HANDLER_USER_INVALID", "用户ID必须为正整数", node_key=node.key)
    elif handler.mode in {"ROLE", "DEPT_ROLE", "PERIOD_ROLE"}:
        if not handler.role_codes:
            issues.error("HANDLER_ROLE_EMPTY", f"{handler.mode} 模式必须提供 role_codes", node_key=node.key)
        if handler.user_ids or handler.relation:
            issues.error("HANDLER_PARAM_CONFLICT", f"{handler.mode} 模式不能同时提供用户或关系", node_key=node.key)
        if len(handler.role_codes) != len(set(handler.role_codes)):
            issues.error("HANDLER_ROLE_DUPLICATE", "角色码不能重复", node_key=node.key)
        period_allowed = set(PERIOD_MAPPED_ROLES) | {ROLE_EDITOR}
        for role in handler.role_codes:
            if role not in ALL_ROLES:
                issues.error("ROLE_UNKNOWN", f"未知角色码：{role}", node_key=node.key)
            elif handler.mode == "PERIOD_ROLE" and role not in PERIOD_MAPPED_ROLES:
                issues.warn(
                    "PERIOD_ROLE_UNSUPPORTED",
                    f"角色 {role} 不在周期人员映射范围内，无法按周期解析",
                    node_key=node.key,
                )
            elif handler.mode == "DEPT_ROLE" and role not in period_allowed:
                issues.warn(
                    "DEPT_ROLE_UNSUPPORTED",
                    f"角色 {role} 不按部门责任解析",
                    node_key=node.key,
                )
    elif handler.mode == "RELATION":
        if not handler.relation:
            issues.error("HANDLER_RELATION_EMPTY", "RELATION 模式必须提供 relation", node_key=node.key)
        elif handler.relation not in HANDLER_RELATIONS:
            issues.error("RELATION_UNKNOWN", f"不支持的关系码：{handler.relation}", node_key=node.key)
        if handler.user_ids or handler.role_codes:
            issues.error("HANDLER_PARAM_CONFLICT", "RELATION 模式不能同时提供用户或角色", node_key=node.key)
    elif handler.mode in {HANDLER_BIZ_CREATOR, HANDLER_BUSINESS_OWNER, HANDLER_PREVIOUS_ASSIGNEE}:
        if handler.user_ids or handler.role_codes or handler.relation:
            issues.error("HANDLER_PARAM_CONFLICT", f"{handler.mode} 模式不接受任何参数", node_key=node.key)
    elif handler.mode == "SUBMITTER":
        if handler.user_ids or handler.role_codes or handler.relation:
            issues.error("HANDLER_PARAM_CONFLICT", "SUBMITTER 模式不接受任何参数", node_key=node.key)


def _check_reject_target(
    node: WorkflowNodeSchema,
    nodes: dict[str, WorkflowNodeSchema],
    edges: list[WorkflowEdgeSchema],
    issues: _Issues,
) -> None:
    target = node.reject_to
    assert target is not None
    if target == REJECT_PREVIOUS:
        # 上一节点不唯一时无法在运行期确定重提入口，必须在发布阶段拒绝。
        incoming = [edge for edge in edges if edge.target == node.key]
        if len(incoming) != 1:
            issues.error(
                "REJECT_PREVIOUS_AMBIGUOUS",
                f"节点 {node.key} 的上一节点不唯一，不能使用 previous 驳回目标",
                node_key=node.key,
            )
        return
    if target in REJECT_SPECIAL_TARGETS:
        return
    if target not in nodes:
        issues.error("REJECT_TARGET_MISSING", f"驳回目标不存在：{target}", node_key=node.key)
        return
    if target == node.key:
        issues.error("REJECT_SELF", "驳回目标不能是当前节点", node_key=node.key)
        return

    # 驳回目标必须是当前节点的上游（目标可达当前节点），不能把流程“驳回”到未来节点。
    adjacency: dict[str, list[str]] = defaultdict(list)
    for edge in edges:
        adjacency[edge.source].append(edge.target)
    stack = [target]
    seen: set[str] = set()
    while stack:
        key = stack.pop()
        if key in seen:
            continue
        seen.add(key)
        stack.extend(adjacency[key])
    if node.key not in seen:
        issues.error(
            "REJECT_TARGET_NOT_UPSTREAM",
            f"驳回目标 {target} 不在 {node.key} 的上游",
            node_key=node.key,
        )


__all__ = ["validate_definition"]
