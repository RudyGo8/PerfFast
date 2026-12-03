"""add table and column comments for perf mapping and third-party tables

Revision ID: b3e7c1a9f204
Revises: 47b9f98d862a
Create Date: 2026-12-02 22:42:00.000000

补齐表/列注释，不改任何结构：

- ``biz_period_org_mapping`` / ``biz_period_role_grant`` 建表时未带注释，这里补齐（模型已同步补 ``comment=``）。
- ``agno_*``、``alembic_version``、``apscheduler_jobs`` 由第三方库建表，只能在这里补注释；
  表或列不存在时跳过（Agno 升级可能增删列），新增列需要在下一次迁移里再补。
- ``COMMENT ON`` 只在 PostgreSQL 执行；MySQL 兼容库与 SQLite 直接跳过，不追平注释。
"""
from collections.abc import Sequence

from alembic import op
from sqlalchemy.engine import Connection

# revision identifiers, used by Alembic.
revision: str = 'b3e7c1a9f204'
down_revision: str | None = '47b9f98d862a'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# 业务表注释（模型里已声明，这里补写存量库）
MAPPING_TABLES: dict[str, tuple[str, dict[str, str]]] = {
    "biz_period_org_mapping": (
        "周期人员映射表（按周期保存确认过的导入原始行）",
        {
            "period_id": "考核周期ID",
            "row_number": "周期内导入行序号（从 1 开始，与来源表格行序一致）",
            "dept_id": "映射到的部门ID",
            "source": "导入行原始内容（组织类型/体系/部门/BP/部门负责人/EMT/甲方对接人/人员标识）",
        },
    ),
    "biz_period_role_grant": (
        "周期角色授权表（由人员映射确认产生）",
        {
            "period_id": "考核周期ID",
            "dept_id": "部门ID",
            "role_id": "角色ID",
            "user_id": "担任该角色的用户ID",
        },
    ),
}

# 第三方库自建表：与当前版本（Agno 2.5.8 / APScheduler / Alembic）的列一一对应
FRAMEWORK_TABLES: dict[str, tuple[str, dict[str, str]]] = {
    "agno_sessions": (
        "Agno 会话表（agent / team / workflow 会话状态）",
        {
            "session_id": "会话ID",
            "session_type": "会话类型（agent / team / workflow）",
            "agent_id": "所属 Agent 标识",
            "team_id": "所属 Team 标识",
            "workflow_id": "所属 Workflow 标识",
            "user_id": "所属用户标识",
            "session_data": "会话状态快照（JSON）",
            "agent_data": "Agent 级会话状态（JSON）",
            "team_data": "Team 级会话状态（JSON）",
            "workflow_data": "Workflow 级会话状态（JSON）",
            "metadata": "会话元数据（JSON）",
            "runs": "运行记录列表（JSON）",
            "summary": "会话摘要（JSON）",
            "created_at": "创建时间（Unix 时间戳，秒）",
            "updated_at": "更新时间（Unix 时间戳，秒）",
        },
    ),
    "agno_memories": (
        "Agno 记忆表（Agent 长期记忆与用户反馈）",
        {
            "memory_id": "记忆ID",
            "memory": "记忆内容（JSON）",
            "feedback": "用户反馈文本",
            "input": "触发记忆的原始输入",
            "agent_id": "所属 Agent 标识",
            "team_id": "所属 Team 标识",
            "user_id": "所属用户标识",
            "topics": "主题标签（JSON）",
            "created_at": "创建时间（Unix 时间戳，秒）",
            "updated_at": "更新时间（Unix 时间戳，秒）",
        },
    ),
    "agno_metrics": (
        "Agno 指标聚合表（运行 / 会话 / Token 统计）",
        {
            "id": "指标记录ID",
            "agent_runs_count": "Agent 运行次数",
            "team_runs_count": "Team 运行次数",
            "workflow_runs_count": "Workflow 运行次数",
            "agent_sessions_count": "Agent 会话数",
            "team_sessions_count": "Team 会话数",
            "workflow_sessions_count": "Workflow 会话数",
            "users_count": "用户数",
            "token_metrics": "Token 用量统计（JSON）",
            "model_metrics": "模型调用统计（JSON）",
            "date": "统计日期",
            "aggregation_period": "聚合周期（daily / weekly / monthly）",
            "created_at": "创建时间（Unix 时间戳，秒）",
            "updated_at": "更新时间（Unix 时间戳，秒）",
            "completed": "该日期指标是否已聚合完成",
        },
    ),
    "agno_knowledge": (
        "Agno 知识库条目表",
        {
            "id": "知识条目ID",
            "name": "名称",
            "description": "描述",
            "metadata": "元数据（JSON）",
            "type": "类型",
            "size": "大小（字节）",
            "linked_to": "关联对象标识",
            "access_count": "访问次数",
            "status": "状态",
            "status_message": "状态说明",
            "created_at": "创建时间（Unix 时间戳，秒）",
            "updated_at": "更新时间（Unix 时间戳，秒）",
            "external_id": "外部系统ID",
        },
    ),
    "agno_learnings": (
        "Agno 学习表（从运行中沉淀的经验）",
        {
            "learning_id": "学习条目ID",
            "learning_type": "学习类型",
            "namespace": "命名空间",
            "user_id": "所属用户标识",
            "agent_id": "所属 Agent 标识",
            "team_id": "所属 Team 标识",
            "workflow_id": "所属 Workflow 标识",
            "session_id": "所属会话ID",
            "entity_id": "关联实体ID",
            "entity_type": "关联实体类型",
            "content": "学习内容（JSON）",
            "metadata": "元数据（JSON）",
            "created_at": "创建时间（Unix 时间戳，秒）",
            "updated_at": "更新时间（Unix 时间戳，秒）",
        },
    ),
    "agno_schedules": (
        "Agno 调度定义表（Cron 触发 HTTP 任务）",
        {
            "id": "调度ID",
            "name": "名称",
            "description": "描述",
            "method": "HTTP 方法",
            "endpoint": "触发地址",
            "payload": "请求体（JSON）",
            "cron_expr": "Cron 表达式",
            "timezone": "时区",
            "timeout_seconds": "超时时间（秒）",
            "max_retries": "最大重试次数",
            "retry_delay_seconds": "重试间隔（秒）",
            "enabled": "是否启用",
            "next_run_at": "下次执行时间（Unix 时间戳，秒）",
            "locked_by": "抢占该任务的实例标识",
            "locked_at": "抢占时间（Unix 时间戳，秒）",
            "created_at": "创建时间（Unix 时间戳，秒）",
            "updated_at": "更新时间（Unix 时间戳，秒）",
        },
    ),
    "agno_schedule_runs": (
        "Agno 调度执行记录表",
        {
            "id": "执行记录ID",
            "schedule_id": "所属调度ID",
            "attempt": "第几次尝试（从 1 开始）",
            "triggered_at": "触发时间（Unix 时间戳，秒）",
            "completed_at": "完成时间（Unix 时间戳，秒）",
            "status": "执行状态",
            "status_code": "响应状态码",
            "run_id": "运行ID",
            "session_id": "会话ID",
            "error": "错误信息",
            "input": "本次输入（JSON）",
            "output": "本次输出（JSON）",
            "requirements": "依赖要求（JSON）",
            "created_at": "创建时间（Unix 时间戳，秒）",
        },
    ),
    "agno_approvals": (
        "Agno 工具审批表（高危工具调用的人工审批）",
        {
            "id": "审批ID",
            "run_id": "所属运行ID",
            "session_id": "所属会话ID",
            "status": "审批状态",
            "source_type": "审批来源类型",
            "approval_type": "审批类型",
            "pause_type": "暂停类型",
            "tool_name": "待审批工具名",
            "tool_args": "工具入参（JSON）",
            "expires_at": "超时时间（Unix 时间戳，秒）",
            "agent_id": "所属 Agent 标识",
            "team_id": "所属 Team 标识",
            "workflow_id": "所属 Workflow 标识",
            "user_id": "所属用户标识",
            "schedule_id": "所属调度ID",
            "schedule_run_id": "所属调度执行ID",
            "source_name": "审批来源名称",
            "requirements": "审批要求（JSON）",
            "context": "审批上下文（JSON）",
            "resolution_data": "审批结果数据（JSON）",
            "resolved_by": "审批人",
            "resolved_at": "审批时间（Unix 时间戳，秒）",
            "created_at": "创建时间（Unix 时间戳，秒）",
            "updated_at": "更新时间（Unix 时间戳，秒）",
            "run_status": "关联运行状态（PAUSED / RUNNING / COMPLETED / ERROR / CANCELLED）",
        },
    ),
    "agno_eval_runs": (
        "Agno 评估运行结果表",
        {
            "run_id": "运行ID",
            "eval_type": "评估类型",
            "eval_data": "评估数据（JSON）",
            "eval_input": "评估输入（JSON）",
            "name": "名称",
            "agent_id": "所属 Agent 标识",
            "team_id": "所属 Team 标识",
            "workflow_id": "所属 Workflow 标识",
            "model_id": "模型ID",
            "model_provider": "模型提供方",
            "evaluated_component_name": "被评估组件名称",
            "created_at": "创建时间（Unix 时间戳，秒）",
            "updated_at": "更新时间（Unix 时间戳，秒）",
        },
    ),
    "agno_schema_versions": (
        "Agno 表结构版本登记表",
        {
            "table_name": "表名",
            "version": "该表的 schema 版本号",
            "created_at": "创建时间（ISO 8601 字符串）",
            "updated_at": "更新时间（ISO 8601 字符串）",
        },
    ),
    "alembic_version": (
        "Alembic 迁移版本表（记录数据库已应用的迁移版本）",
        {"version_num": "当前已应用的迁移版本号"},
    ),
    "apscheduler_jobs": (
        "APScheduler 持久化任务表（SQLAlchemyJobStore）",
        {
            "id": "任务ID",
            "next_run_time": "下次执行时间（Unix 时间戳，秒）",
            "job_state": "序列化后的任务状态（pickle 二进制）",
        },
    ),
}


def _literal(value: str | None) -> str:
    return "NULL" if value is None else "'" + value.replace("'", "''") + "'"


def _set_comments(connection: Connection, table: str, table_comment: str | None, columns: dict[str, str | None]) -> None:
    """写入表与列注释；表不存在时整表跳过，列不存在时跳过该列（第三方库版本差异）。"""
    existing = {
        name
        for (name,) in connection.exec_driver_sql(
            f"SELECT attname FROM pg_attribute WHERE attrelid = to_regclass('public.{table}') AND attnum > 0 AND NOT attisdropped"
        )
    }
    if not existing:
        return
    connection.exec_driver_sql(f"COMMENT ON TABLE public.{table} IS {_literal(table_comment)}")
    for column, comment in columns.items():
        if column in existing:
            connection.exec_driver_sql(f"COMMENT ON COLUMN public.{table}.{column} IS {_literal(comment)}")


def upgrade() -> None:
    connection = op.get_bind()
    if connection.dialect.name != "postgresql":
        return
    for table, (table_comment, columns) in {**MAPPING_TABLES, **FRAMEWORK_TABLES}.items():
        _set_comments(connection, table, table_comment, columns)


def downgrade() -> None:
    connection = op.get_bind()
    if connection.dialect.name != "postgresql":
        return
    for table, (_, columns) in {**MAPPING_TABLES, **FRAMEWORK_TABLES}.items():
        _set_comments(connection, table, None, dict.fromkeys(columns))
