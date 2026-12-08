"""绩效域专业智能体：只声明职责、工具集合与技能归属，执行仍由统一 Harness 完成。

没有可用工具的业务域不登记（如指标推荐、合约编制分析在 P6/P7 落地前没有工具），
避免用空壳智能体冒充能力。
"""

from app.modules.ai.harness.agents import register_agent

# 工具归属见 ``tools.py`` 的注册表；同一工具只能属于一个智能体。
_AGENTS: tuple[tuple[str, str, str, frozenset[str], frozenset[str], str], ...] = (
    (
        "index",
        "智标",
        "指标检索、指标详情与指标口径说明；指标推荐与治理待 P6 工具落地。",
        frozenset({"perf_query_indexes", "perf_index_detail"}),
        frozenset({"index-management"}),
        "module_perf:index:query",
    ),
    (
        "contract",
        "智约",
        "经营合约数量、状态与目标条数查询；合约编制与审核分析待 P7 工具落地。",
        frozenset({"perf_query_contracts", "perf_contract_detail"}),
        frozenset({"contract-analysis"}),
        "module_perf:contract:query",
    ),
    (
        "evaluation",
        "智评",
        "自评指标、汇总得分的查询与结果解释；不评判绩效结果合理性。",
        frozenset({"perf_query_reviews", "perf_query_summary"}),
        frozenset({"performance-review"}),
        "module_perf:review:query",
    ),
    (
        "analytics",
        "智析",
        "战略主题、策略树与年度/季度承接关系的只读分析。",
        frozenset({"perf_query_strategy"}),
        frozenset({"strategy-analysis"}),
        "module_perf:strategy:query",
    ),
    (
        "data",
        "智数",
        "组织、用户、周期与流程待办的数据查询与证据核对；跨多个资源，权限由各工具声明。",
        frozenset(
            {
                "perf_query_periods",
                "perf_query_org",
                "perf_query_users",
                "perf_query_inbox",
            }
        ),
        frozenset({"data-query"}),
        "",
    ),
)


def register_perf_agents() -> None:
    """登记绩效域智能体；重复调用保持幂等，便于启动与测试共用。"""
    from app.modules.ai.harness.agents import AGENT_REGISTRY

    for name, title, description, tools, skills, permission in _AGENTS:
        if AGENT_REGISTRY.get(name) is not None:
            continue
        register_agent(
            name,
            title=title,
            description=description,
            tools=tools,
            skills=skills,
            required_permissions=frozenset({permission}) if permission else frozenset(),
        )
