"""绩效域专业智能体：只声明职责、工具集合与技能归属，执行仍由统一 Harness 完成。

没有可用工具的业务域不登记，避免用空壳智能体冒充能力；跨域分析（如合约指标推荐）
由 Supervisor 委派给对应专业智能体，不复制其逻辑。
"""

from app.modules.ai.harness.agents import register_agent

# 工具归属见 ``tools.py`` 的注册表；同一工具只能属于一个智能体。
_AGENTS: tuple[tuple[str, str, str, frozenset[str], frozenset[str], str], ...] = (
    (
        "index",
        "智标",
        "指标语义检索、智能查重、指标推荐、健康度诊断与变更影响分析；只读，不引导数据、不改主数据。",
        frozenset(
            {
                "perf_query_indexes",
                "perf_index_detail",
                "perf_metric_search",
                "perf_metric_duplicates",
                "perf_metric_recommend",
                "perf_metric_quality",
                "perf_metric_impact",
                "perf_metric_health",
            }
        ),
        frozenset({"index-management", "metric-governance"}),
        "module_perf:index:query",
    ),
    (
        "contract",
        "智约",
        "经营合约编制上下文、RulePack 提交前审查、审核简报与版本/历史对比；只读，不写草稿、不提交、不审批、不签署。",
        frozenset(
            {
                "perf_query_contracts",
                "perf_contract_detail",
                "perf_contract_context",
                "perf_contract_review",
                "perf_contract_brief",
                "perf_contract_compare",
            }
        ),
        frozenset({"contract-analysis", "contract-governance"}),
        "module_perf:contract:query",
    ),
    (
        "evaluation",
        "智评",
        "评价上下文、数据证据与质量、自评草稿、RulePack 审查、评分差异与审核简报；只读，不改评分、不审批。",
        frozenset(
            {
                "perf_query_reviews",
                "perf_query_summary",
                "perf_evaluation_context",
                "perf_evaluation_evidence",
                "perf_evaluation_self_draft",
                "perf_evaluation_review",
                "perf_evaluation_diff",
                "perf_evaluation_brief",
            }
        ),
        frozenset({"performance-review", "evaluation-governance"}),
        "module_perf:review:query",
    ),
    (
        "analytics",
        "智析",
        "绩效概览、趋势与部门对比、指标贡献分解、RulePack 风险诊断与确定性分析报告；只读，不修改评分。",
        frozenset(
            {
                "perf_query_strategy",
                "perf_analytics_overview",
                "perf_analytics_trend",
                "perf_analytics_contribution",
                "perf_analytics_risks",
                "perf_analytics_report",
            }
        ),
        frozenset({"strategy-analysis", "performance-analysis"}),
        "module_perf:review:query",
    ),
    (
        "data",
        "智数",
        "数据需求草稿建议、数据质量诊断、证据覆盖、缺失数据分析、自然语言受控查询与统计口径问答；只读，不创建需求、不清洗数据。",
        frozenset(
            {
                "perf_workbench_brief",
                "perf_query_periods",
                "perf_query_org",
                "perf_query_users",
                "perf_query_inbox",
                "perf_todo_brief",
                "perf_data_quality",
                "perf_data_coverage",
                "perf_data_demand_suggest",
                "perf_data_query",
                "perf_data_definition",
            }
        ),
        frozenset({"data-query", "todo-assistant", "data-governance"}),
        "",
    ),
    (
        "navigator",
        "智导",
        "按真实菜单与权限定位业务页面；只返回当前身份可访问的站内路由。",
        frozenset({"perf_navigate"}),
        frozenset({"navigation"}),
        "module_ai:agent:query",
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
