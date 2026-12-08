"""指标属性「底限型」统一为「底限型指标」（1207 评审文案）。

只做数据归一：库内属性值、申请单快照与版本快照里的历史值一并改写，避免改名后
详情与版本对比出现「底限型 → 底限型指标」的假差异。列注释已由 092919081dd8 更新。

Revision ID: 20261222_index_attribute_rename
Revises: 092919081dd8
"""

from alembic import op

revision = "20261222_index_attribute_rename"
down_revision = "092919081dd8"
branch_labels = None
depends_on = None

OLD_VALUE = "底限型"
NEW_VALUE = "底限型指标"

# 存了指标属性的 JSON 列：申请单快照与指标版本快照
JSON_COLUMNS = {
    "biz_index_change": ("after_data", "before_data"),
    "biz_index_library_version": ("snapshot", "before_snapshot", "diff"),
}


def _rewrite_json_columns(reverse: bool) -> None:
    bind = op.get_bind()
    old, new = (NEW_VALUE, OLD_VALUE) if reverse else (OLD_VALUE, NEW_VALUE)
    pattern = f'%"{old}"%'
    for table, columns in JSON_COLUMNS.items():
        for column in columns:
            if bind.dialect.name == "postgresql":
                op.execute(
                    f"UPDATE {table} SET {column} = replace({column}::text, '\"{old}\"', '\"{new}\"')::jsonb "
                    f"WHERE {column} IS NOT NULL AND {column}::text LIKE '{pattern}'"
                )
            else:
                # SQLite 的 JSON 以 TEXT 存储，直接做字符串替换
                op.execute(
                    f"UPDATE {table} SET {column} = replace({column}, '\"{old}\"', '\"{new}\"') "
                    f"WHERE {column} IS NOT NULL AND {column} LIKE '{pattern}'"
                )


def upgrade() -> None:
    op.execute(f"UPDATE biz_index_library SET attribute = '{NEW_VALUE}' WHERE attribute = '{OLD_VALUE}'")
    _rewrite_json_columns(reverse=False)


def downgrade() -> None:
    op.execute(f"UPDATE biz_index_library SET attribute = '{OLD_VALUE}' WHERE attribute = '{NEW_VALUE}'")
    _rewrite_json_columns(reverse=True)
