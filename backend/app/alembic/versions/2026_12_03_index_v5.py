"""内部发布时，将存量指标库升级为业务 V5 定稿。"""

from alembic import op
from sqlalchemy.orm import Session

from scripts.import_index_v5 import apply_v5, load_published_rows

revision = "20261203_index_v5"
down_revision = "398be747f810"
branch_labels = None
depends_on = None


def upgrade() -> None:
    rows = load_published_rows()
    if rows is not None:
        with Session(bind=op.get_bind()) as session:
            apply_v5(session, rows)


def downgrade() -> None:
    # 原指标定义已覆盖，恢复旧定义需使用升级前的数据库备份。
    pass
