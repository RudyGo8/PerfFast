"""v1 路由总表"""

from fastapi import APIRouter

from app.modules.ai.agent.controller import AgentRouter
from app.modules.ai.config.controller import AiModelConfigRouter, AiPromptTemplateRouter
from app.modules.ai.knowledge.controller import KnowledgeRouter
from app.modules.ai.memory.controller import MemoryRouter
from app.modules.ai.rag.controller import RagRouter
from app.modules.common.file.controller import FileRouter
from app.modules.generator.gencode.controller import GenRouter
from app.modules.monitor.cache.controller import CacheRouter
from app.modules.monitor.dashboard.controller import DashboardRouter
from app.modules.monitor.health.controller import HealthRouter
from app.modules.monitor.online.controller import OnlineRouter
from app.modules.monitor.server.controller import ServerRouter
from app.modules.ops.dbconsole.controller import DbConsoleRouter
from app.modules.ops.ssh.controller import SshRouter
from app.modules.perf.analytics_ai.controller import AnalyticsAiRouter, DataAiRouter
from app.modules.perf.approval.approval_controller import ApprovalRouter
from app.modules.perf.approval.workflow_controller import WorkflowRouter
from app.modules.perf.audit.audit_controller import PerfAuditRouter
from app.modules.perf.contract.contract_controller import ContractRouter
from app.modules.perf.contract_ai.controller import ContractAiRouter
from app.modules.perf.dashboard.dashboard_controller import PerfDashboardRouter
from app.modules.perf.data_center.controller import DataCenterRouter
from app.modules.perf.demand.demand_controller import DemandRouter
from app.modules.perf.evaluation_ai.controller import EvaluationAiRouter
from app.modules.perf.inbox.controller import InboxRouter
from app.modules.perf.index.controller import PerfIndexRouter
from app.modules.perf.index_ai.controller import PerfIndexAiRouter
from app.modules.perf.org.dept_controller import PerfDeptRouter
from app.modules.perf.org.editor_auth_controller import PerfEditorAuthRouter
from app.modules.perf.org.feishu_controller import PerfFeishuDeptRouter
from app.modules.perf.org.field_perm_controller import PerfFieldPermRouter
from app.modules.perf.org.user_controller import PerfRoleRouter, PerfUserRouter
from app.modules.perf.org_mapping.controller import OrgMappingRouter
from app.modules.perf.performance.controller import PerformanceRouter
from app.modules.perf.period.period_controller import PeriodRouter
from app.modules.perf.period.schedule_controller import ScheduleRouter
from app.modules.perf.period.stage_controller import PeriodStageRouter
from app.modules.perf.profile.controller import ProfileRouter
from app.modules.perf.review.controller import ReviewRouter, SummaryRouter
from app.modules.perf.strategy.strategy_controller import PerfStrategyRouter
from app.modules.sop.document.controller import SopDocumentRouter
from app.modules.system.auth.controller import AuthRouter
from app.modules.system.dept.controller import DeptRouter
from app.modules.system.dict.controller import DictRouter
from app.modules.system.log.controller import LogRouter
from app.modules.system.menu.controller import MenuRouter
from app.modules.system.notice.controller import NoticeRouter
from app.modules.system.params.controller import ParamsRouter
from app.modules.system.position.controller import PositionRouter
from app.modules.system.role.controller import RoleRouter
from app.modules.system.ticket.controller import TicketRouter
from app.modules.system.user.controller import UserRouter
from app.modules.system.versions.controller import VersionRouter
from app.modules.task.cronjob.job.controller import CronJobRouter
from app.modules.task.cronjob.node.controller import CronJobNodeRouter
from app.modules.task.storage.browse.controller import StorageBrowseRouter
from app.modules.task.storage.node.controller import StorageNodeRouter
from app.modules.task.storage.transfer.controller import StorageTransferRouter
from app.modules.task.storage.workflow.controller import StorageWorkflowRouter

# 域前缀 → 该域 controller 清单（唯一路由事实来源）
DOMAIN_CONTROLLERS: dict[str, list[APIRouter]] = {
    "/system": [
        AuthRouter,
        UserRouter,
        RoleRouter,
        MenuRouter,
        DeptRouter,
        PositionRouter,
        DictRouter,
        ParamsRouter,
        NoticeRouter,
        TicketRouter,
        VersionRouter,
        LogRouter,
    ],
    "/monitor": [
        CacheRouter,
        DashboardRouter,
        HealthRouter,
        OnlineRouter,
        ServerRouter,
    ],
    "/task": [
        CronJobRouter,
        CronJobNodeRouter,
        StorageBrowseRouter,
        StorageNodeRouter,
        StorageTransferRouter,
        StorageWorkflowRouter,
    ],
    "/ai": [AgentRouter, RagRouter, KnowledgeRouter, AiModelConfigRouter, AiPromptTemplateRouter, MemoryRouter],
    "/perf": [
        PerfDashboardRouter,
        DataCenterRouter,
        PerfDeptRouter,
        OrgMappingRouter,
        PerfFeishuDeptRouter,
        PerfUserRouter,
        PerfRoleRouter,
        PerfFieldPermRouter,
        PerfEditorAuthRouter,
        PeriodRouter,
        ScheduleRouter,
        PeriodStageRouter,
        ApprovalRouter,
        WorkflowRouter,
        InboxRouter,
        PerfIndexRouter,
        PerfIndexAiRouter,
        PerfAuditRouter,
        DemandRouter,
        PerfStrategyRouter,
        ContractRouter,
        ContractAiRouter,
        ProfileRouter,
        EvaluationAiRouter,
        AnalyticsAiRouter,
        DataAiRouter,
        ReviewRouter,
        SummaryRouter,
        PerformanceRouter,
    ],
    "/sop": [SopDocumentRouter],
    "/generator": [GenRouter],
    "/common": [FileRouter],
    "/ops": [SshRouter, DbConsoleRouter],
}

api_v1 = APIRouter()
for prefix, controllers in DOMAIN_CONTROLLERS.items():
    router = APIRouter(prefix=prefix)
    for controller in controllers:
        router.include_router(controller)
    api_v1.include_router(router)
