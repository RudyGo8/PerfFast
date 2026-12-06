"""add table and column comments for perf mapping and third-party tables

Revision ID: b3e7c1a9f204
Revises: 47b9f98d862a
Create Date: 2026-12-02 22:42:00.000000

补齐表/列注释，不改任何结构：

- ``biz_period_org_mapping`` / ``biz_period_role_grant`` 建表时未带注释，这里补齐（模型已同步补 ``comment=``）。
- ``alembic_version``、``apscheduler_jobs`` 由第三方库建表，只能在这里补注释；
  表或列不存在时跳过（第三方库升级可能增删列），新增列需要在下一次迁移里再补。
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

# 第三方库自建表：与当前版本（APScheduler / Alembic）的列一一对应
FRAMEWORK_TABLES: dict[str, tuple[str, dict[str, str]]] = {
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
