"""将运营管理下的考核排期更名为工作排期。"""

import sqlalchemy as sa
from alembic import op

revision = "20261231_work_schedule"
down_revision = "20261231_strategy_mgmt_index"
branch_labels = None
depends_on = None


def _rename(old: str, new: str) -> None:
    menu = sa.table("sys_menu", sa.column("route_name"), sa.column("name"), sa.column("title"))
    for field in (menu.c.name, menu.c.title):
        op.execute(menu.update().where(menu.c.route_name == "ModulePerfAssessmentSchedule", field == old).values({field: new}))


def upgrade() -> None:
    _rename("考核排期", "工作排期")


def downgrade() -> None:
    _rename("工作排期", "考核排期")
