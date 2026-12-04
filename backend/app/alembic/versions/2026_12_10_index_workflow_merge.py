"""指标业务与公共工作流迁移汇合。

P3.1~P3.3 的指标迁移与 P2 的工作流迁移此前是两条并行链，本迁移只负责汇合，
不下发结构变更；指标新增审批接入公共引擎所需的表结构由两条链各自提供。
"""

revision = "20261210_index_workflow_merge"
down_revision = ("20261209_workflow_integration", "20261209_index_app_governance")
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
