"""P6.1 运营管理基础建设：数据合集闭环、考核排期与编辑者授权衔接。

覆盖：
1. 数据需求创建 → 分配（部门负责人自动带出）→ 填报 → 提交 → 进度/历史/P7 证据；
2. 提交必须有填报内容（说明/附件/链接），运营反馈随状态流转留痕；
3. 支撑指标按指标库 UUID 稳定关联，涉及应用部门落到关联表；
4. 排期逾期筛选、进度、删除、整周期重排与负责人姓名回填；
5. 编辑者授权按模块生效：data_collection 只放填报段，quarterly_tracking 才放季度监控。
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.api.v1.routers  # noqa: F401 - ORM mappings
from app.core.base_model import MappedBase
from app.core.base_schema import AuthSchema, CoreUserSchema
from app.core.exceptions import CustomException
from app.modules.perf.constants import (
    DEMAND_COMPLETED,
    DEMAND_SOURCE_OPS,
    DEMAND_UPDATING,
    MODULE_DATA_COLLECTION,
    MODULE_QUARTERLY_TRACKING,
    SCHEDULE_COMPLETED,
    SCHEDULE_IN_PROGRESS,
    STAGE_TEMPLATE,
)
from app.modules.perf.demand.demand_schema import (
    DataDemandAssignSchema,
    DataDemandCreateSchema,
    DataDemandQueryParam,
    DataDemandStatusSchema,
    DataDemandUpdateSchema,
    DwTableCreateSchema,
)
from app.modules.perf.demand.demand_service import DataDemandService
from app.modules.perf.demand.model import DataDemandDeptModel, DataDemandIndexModel
from app.modules.perf.index.model import IndexLibraryModel
from app.modules.perf.org.editor_auth_schema import EditorAuthCreateSchema
from app.modules.perf.org.editor_auth_service import EditorAuthService
from app.modules.perf.org.field_perm_service import get_field_permissions
from app.modules.perf.org.model import DeptProfileModel
from app.modules.perf.org.scope import (
    IDENTITY_KIND_DEPT,
    IDENTITY_KIND_ROLE,
    editor_dept_ids,
)
from app.modules.perf.period.model import PeriodModel
from app.modules.perf.period.schedule_schema import (
    ScheduleCreateSchema,
    ScheduleQueryParam,
    ScheduleStatusSchema,
)
from app.modules.perf.period.schedule_service import ScheduleService
from app.modules.perf.period.stage_schema import (
    StageLaunchSchema,
    StageRuleSchema,
    StageSwitchSchema,
    StageUpdateSchema,
)
from app.modules.perf.period.stage_service import PeriodStageService
from app.modules.perf.strategy.strategy_service import StrategyService
from app.modules.system.dept.model import DeptModel
from app.modules.system.role.model import RoleModel
from app.modules.system.user.model import UserModel, UserRolesModel


@pytest.fixture
async def db():
    engine = create_async_engine("sqlite+aiosqlite://")
    try:
        async with engine.begin() as conn:
            await conn.run_sync(MappedBase.metadata.create_all)
        async with async_sessionmaker(
            engine, expire_on_commit=False
        )() as session, session.begin():
            session.add_all(
                [
                    UserModel(
                        id=1,
                        username="super",
                        name="管理员",
                        password="unused",
                        is_superuser=True,
                    ),
                    UserModel(id=10, username="ops", name="运营", password="unused"),
                    UserModel(
                        id=11, username="provider", name="提供人", password="unused"
                    ),
                    UserModel(
                        id=12, username="editor", name="编辑者", password="unused"
                    ),
                    RoleModel(
                        id=1,
                        name="总裁办运营",
                        code="president_office_ops",
                        duty_code="president_office_ops",
                    ),
                    RoleModel(
                        id=2,
                        name="数据提供人",
                        code="data_provider",
                        duty_code="data_provider",
                    ),
                    RoleModel(
                        id=3, name="辅助编辑者", code="editor", duty_code="editor"
                    ),
                    DeptModel(id=1, name="应用部门", code="D01", status=0),
                    DeptModel(id=2, name="承接部门", code="D02", status=0),
                    DeptModel(id=3, name="停用部门", code="D03", status=1),
                    DeptProfileModel(
                        dept_id=2, dept_type="职能", head_id=11, head_name="提供人"
                    ),
                    PeriodModel(
                        id=1, period_code="26H2", name="2026年下半年", is_current=True
                    ),
                    PeriodModel(
                        id=2, period_code="27H1", name="2027年上半年", status=1
                    ),
                    IndexLibraryModel(
                        id=1,
                        uuid="idx-uuid-1",
                        name="营业收入",
                        code="F001",
                        index_type="财务指标",
                        category="经营",
                        status=0,
                    ),
                    IndexLibraryModel(
                        id=2,
                        uuid="idx-uuid-2",
                        name="已停用指标",
                        code="F002",
                        index_type="财务指标",
                        category="经营",
                        status=1,
                    ),
                    UserRolesModel(user_id=10, role_id=1),
                    UserRolesModel(user_id=11, role_id=2),
                    UserRolesModel(user_id=12, role_id=3),
                ]
            )
            await session.flush()
            yield session
    finally:
        await engine.dispose()


def auth_for(user_id: int, role_code: str) -> AuthSchema:
    names = {10: "运营", 11: "提供人", 12: "编辑者"}
    return AuthSchema(
        user=CoreUserSchema(id=user_id, name=names[user_id]),
        identity={"kind": IDENTITY_KIND_ROLE, "role_code": role_code},
    )


def ops_auth() -> AuthSchema:
    return auth_for(10, "president_office_ops")


def provider_auth() -> AuthSchema:
    return auth_for(11, "data_provider")


def editor_auth() -> AuthSchema:
    # 编制人是按部门切换的身份（与前端「切换部门身份」一致），kind 必须是 dept
    return AuthSchema(
        user=CoreUserSchema(id=12, name="编辑者"),
        identity={"kind": IDENTITY_KIND_DEPT, "role_code": "editor", "dept_id": 2},
    )


async def create_demand(db, auth: AuthSchema | None = None) -> int:
    service = DataDemandService(auth or ops_auth(), db)
    created = await service.create(
        DataDemandCreateSchema(
            period_id=1,
            demand_content="下半年营业收入明细",
            demand_description="按部门口径统计",
            category="经营指标",
            data_source="ERP",
            supporting_indexes=[{"index_id": 1}],
            applied_dept_ids=[1],
        )
    )
    return int(created.id)


async def test_demand_lifecycle_progress_history_and_evidence(db):
    demand_id = await create_demand(db)
    created = await DataDemandService(ops_auth(), db).page(
        search=DataDemandQueryParam(period_code="26H2")
    )
    assert created.total == 1
    item = created.items[0]
    assert item.supporting_indexes[0].index_uuid == "idx-uuid-1"
    assert item.supporting_indexes[0].index_name == "营业收入"
    assert item.is_overdue is False

    # 关联表已落库（稳定关联，供 P7 证据查询）
    index_rows = await db.scalars(
        select(DataDemandIndexModel).where(DataDemandIndexModel.demand_id == demand_id)
    )
    dept_rows = await db.scalars(
        select(DataDemandDeptModel).where(DataDemandDeptModel.demand_id == demand_id)
    )
    assert [(row.index_id, row.index_uuid) for row in index_rows] == [(1, "idx-uuid-1")]
    assert [row.dept_id for row in dept_rows] == [1]

    # 分配：负责人留空时按部门负责人自动带出，状态从待承接进入更新中
    assigned = await DataDemandService(ops_auth(), db).assign(
        demand_id,
        DataDemandAssignSchema(
            provider_dept_id=2, deadline=datetime.now(UTC) + timedelta(days=3)
        ),
    )
    assert assigned.provider_dept_name == "承接部门"
    assert assigned.owner_id == 11 and assigned.owner_name == "提供人"
    assert assigned.status == DEMAND_UPDATING

    # 承接负责人填报
    filled = await DataDemandService(provider_auth(), db).update(
        demand_id,
        DataDemandUpdateSchema(
            update_note="已从 ERP 导出",
            attachments=[
                {"name": "收入明细.xlsx", "url": "/static/收入明细.xlsx", "size": 1024}
            ],
            data_links=[{"label": "云文档", "url": "https://example.com/doc"}],
        ),
    )
    assert filled.update_note == "已从 ERP 导出" and len(filled.attachments) == 1

    completed = await DataDemandService(provider_auth(), db).change_status(
        demand_id, DataDemandStatusSchema(status=DEMAND_COMPLETED)
    )
    assert completed.status == DEMAND_COMPLETED and completed.submitted_at is not None

    progress = await DataDemandService(ops_auth(), db).progress(
        DataDemandQueryParam(period_code="26H2")
    )
    assert (
        progress.total,
        progress.completed,
        progress.overdue,
        progress.completion_rate,
    ) == (1, 1, 0, 100.0)

    # 运营反馈 + 退回补充
    returned = await DataDemandService(ops_auth(), db).change_status(
        demand_id,
        DataDemandStatusSchema(status=DEMAND_UPDATING, feedback="口径需按一级部门重算"),
    )
    assert (
        returned.feedback == "口径需按一级部门重算"
        and returned.feedback_by_name == "运营"
    )

    history = await DataDemandService(ops_auth(), db).history(demand_id)
    assert {entry.operation_label for entry in history} == {"新建", "修改"}
    status_entries = [entry for entry in history if "状态流转" in (entry.summary or "")]
    assert any(
        change.field == "status" and change.after == "已完成"
        for entry in status_entries
        for change in entry.changes
    )

    # P7 证据包：按应用部门 + 指标 UUID 可查，契约版本固定
    evidence = await DataDemandService(ops_auth(), db).evidence(
        period_code="26H2", dept_id=1, index_uuid="idx-uuid-1"
    )
    assert evidence.contract_version == "data-collection-evidence/v1"
    assert len(evidence.items) == 1 and evidence.items[0].relation == "applied"
    assert evidence.items[0].attachments[0].name == "收入明细.xlsx"
    by_name = await DataDemandService(ops_auth(), db).evidence(
        period_code="26H2", dept_id=1, index_name="营业收入"
    )
    assert len(by_name.items) == 1


async def test_demand_submit_requires_filled_evidence_and_validates_refs(db):
    demand_id = await create_demand(db)
    await DataDemandService(ops_auth(), db).assign(
        demand_id, DataDemandAssignSchema(provider_dept_id=2)
    )
    with pytest.raises(CustomException, match="请先填写承接说明"):
        await DataDemandService(provider_auth(), db).change_status(
            demand_id, DataDemandStatusSchema(status=DEMAND_COMPLETED)
        )

    service = DataDemandService(ops_auth(), db)
    with pytest.raises(CustomException, match="支撑指标不存在或已停用"):
        await service.create(
            DataDemandCreateSchema(
                period_id=1,
                demand_content="无效指标",
                supporting_indexes=[{"index_id": 2}],
            )
        )
    with pytest.raises(CustomException, match="承接部门不存在或已停用"):
        await service.assign(demand_id, DataDemandAssignSchema(provider_dept_id=3))


async def test_editor_data_collection_grant_only_allows_filling_fields(db):
    await EditorAuthService(
        AuthSchema(user=CoreUserSchema(id=1, is_superuser=True)), db
    ).create(
        EditorAuthCreateSchema(
            dept_id=2, user_ids=[12], modules=[MODULE_DATA_COLLECTION]
        )
    )
    demand_id = await create_demand(db)
    await DataDemandService(ops_auth(), db).assign(
        demand_id, DataDemandAssignSchema(provider_dept_id=2)
    )

    editor_service = DataDemandService(editor_auth(), db)
    updated = await editor_service.update(
        demand_id, DataDemandUpdateSchema(update_note="编辑者代填")
    )
    assert updated.update_note == "编辑者代填"
    with pytest.raises(CustomException, match="承接负责人只能修改填报段字段"):
        await editor_service.update(
            demand_id, DataDemandUpdateSchema(demand_content="改需求")
        )

    # 字段权限基线：提供人可编辑填报段，但不能编辑运营字段
    levels = await get_field_permissions(db, "data_collection", 11, {"data_provider"})
    assert (
        levels["updateNotes"]
        == levels["dataAttachments"]
        == levels["dataLinks"]
        == "edit"
    )
    assert levels["dataSource"] == levels["feedback"] == "read"


async def test_schedule_overdue_filter_progress_delete_and_reorder(db):
    service = ScheduleService(auth_for(10, "president_office_ops"), db)
    overdue = await service.create(
        ScheduleCreateSchema(
            period_id=1,
            phase="一、目标制定",
            task_name="逾期任务",
            start_date=date(2026, 1, 1),
            end_date=date(2026, 1, 2),
            owner_id=11,
        )
    )
    assert overdue.owner_name == "提供人"
    done = await service.create(
        ScheduleCreateSchema(
            period_id=1,
            phase="一、目标制定",
            task_name="已完成任务",
            start_date=date(2026, 1, 1),
            end_date=date(2026, 1, 2),
            status=SCHEDULE_COMPLETED,
        )
    )
    running = await service.create(
        ScheduleCreateSchema(
            period_id=1,
            phase="二、目标审核",
            task_name="进行中任务",
            status=SCHEDULE_IN_PROGRESS,
        )
    )

    overdue_page = await service.page(
        search=ScheduleQueryParam(period_id=1, status="overdue")
    )
    assert [item.task_name for item in overdue_page.items] == ["逾期任务"]
    assert overdue_page.items[0].is_overdue is True

    progress = await service.progress(1)
    assert (
        progress.total,
        progress.completed,
        progress.in_progress,
        progress.overdue,
    ) == (3, 1, 1, 1)
    assert progress.completion_rate == 33.33

    with pytest.raises(CustomException, match="全部任务排序"):
        await service.reorder([int(overdue.id), int(done.id)])
    await service.reorder([int(running.id), int(overdue.id), int(done.id)])
    reordered = await service.page(search=ScheduleQueryParam(period_id=1))
    assert [item.task_name for item in reordered.items] == [
        "进行中任务",
        "逾期任务",
        "已完成任务",
    ]

    await service.delete(int(done.id))
    assert (await service.page(search=ScheduleQueryParam(period_id=1))).total == 2

    with pytest.raises(CustomException, match="考核周期不存在或已停用"):
        await service.create(
            ScheduleCreateSchema(period_id=2, phase="停用", task_name="不允许")
        )

    # 状态在三个持久值之间自由流转，overdue 不入库
    updated = await service.set_status(
        int(overdue.id), ScheduleStatusSchema(status=SCHEDULE_COMPLETED)
    )
    assert updated.status == SCHEDULE_COMPLETED


async def test_quarterly_tracking_uses_editor_auth_module(db):
    super_auth = AuthSchema(user=CoreUserSchema(id=1, is_superuser=True))
    editor_auth_service = EditorAuthService(super_auth, db)

    # 仅 data_collection 授权：不能填报季度监控
    await editor_auth_service.create(
        EditorAuthCreateSchema(
            dept_id=2, user_ids=[12], modules=[MODULE_DATA_COLLECTION]
        )
    )
    assert await editor_dept_ids(editor_auth(), db, MODULE_QUARTERLY_TRACKING) == set()
    assert await StrategyService(editor_auth(), db)._can_fill_tracking() is False

    # 追加 quarterly_tracking 授权后，只对授权部门生效
    await editor_auth_service.create(
        EditorAuthCreateSchema(
            dept_id=2, user_ids=[12], modules=[MODULE_QUARTERLY_TRACKING]
        )
    )
    assert await editor_dept_ids(editor_auth(), db, MODULE_QUARTERLY_TRACKING) == {2}
    assert await StrategyService(editor_auth(), db)._can_fill_tracking() is True


async def test_demand_index_snapshot_is_stable_when_library_renames(db):
    demand_id = await create_demand(db)
    index = await db.get(IndexLibraryModel, 1)
    index.name = "营业收入（改名）"
    await db.flush()
    detail = await DataDemandService(ops_auth(), db).page(
        search=DataDemandQueryParam(period_code="26H2")
    )
    assert detail.items[0].supporting_indexes[0].index_name == "营业收入"
    assert (
        await db.scalar(
            select(DataDemandIndexModel.index_name).where(
                DataDemandIndexModel.demand_id == demand_id
            )
        )
        == "营业收入"
    )


async def test_assign_skips_owner_without_fill_rights(db):
    """部门负责人没有数据提供人角色、也没有该部门编辑授权时，不自动成为负责人。

    字段权限基线只允许 data_provider / editor 填报，若把只读的部门负责人带出为负责人，
    会出现「被指派但改不了任何字段」的死角。
    """
    await db.merge(
        DeptProfileModel(dept_id=1, dept_type="职能", head_id=12, head_name="编辑者")
    )
    await db.flush()
    demand_id = await create_demand(db)
    assigned = await DataDemandService(ops_auth(), db).assign(
        demand_id, DataDemandAssignSchema(provider_dept_id=1)
    )
    assert assigned.owner_id is None

    # 该部门授予编辑者后，同一负责人即可被自动带出
    await EditorAuthService(
        AuthSchema(user=CoreUserSchema(id=1, is_superuser=True)), db
    ).create(
        EditorAuthCreateSchema(
            dept_id=1, user_ids=[12], modules=[MODULE_DATA_COLLECTION]
        )
    )
    assigned = await DataDemandService(ops_auth(), db).assign(
        demand_id, DataDemandAssignSchema(provider_dept_id=1)
    )
    assert assigned.owner_id == 12 and assigned.owner_name == "编辑者"


async def test_demand_ops_upload_catalog_and_delete(db):
    service = DataDemandService(ops_auth(), db)
    with pytest.raises(CustomException, match="请至少上传附件或填写在线文档链接"):
        await service.create(
            DataDemandCreateSchema(
                period_id=1, demand_content="直传无附件", source_type=DEMAND_SOURCE_OPS
            )
        )
    created = await service.create(
        DataDemandCreateSchema(
            period_id=1,
            demand_content="红黑榜底稿",
            source_type=DEMAND_SOURCE_OPS,
            data_links=[{"label": "飞书文档", "url": "https://example.com/doc"}],
        )
    )
    assert (
        created.status == DEMAND_COMPLETED and created.source_type == DEMAND_SOURCE_OPS
    )
    assert created.owner_id == 10 and created.submitted_at is not None

    table = await service.dw_table_create(
        DwTableCreateSchema(
            name="dws_fin_revenue_bu_m", domain="财务域", description="营收"
        )
    )
    assert [item.name for item in await service.dw_tables()] == ["dws_fin_revenue_bu_m"]
    with pytest.raises(CustomException, match="数仓表名已存在"):
        await service.dw_table_create(DwTableCreateSchema(name="dws_fin_revenue_bu_m"))
    await service.dw_table_delete(table.id)
    assert await service.dw_tables() == []

    progress = await service.progress(
        DataDemandQueryParam(period_code="26H2", source_type=DEMAND_SOURCE_OPS)
    )
    assert (progress.total, progress.completed) == (1, 1)
    assert (
        await service.progress(
            DataDemandQueryParam(period_code="26H2", source_type="dw")
        )
    ).total == 0

    with pytest.raises(CustomException, match="仅总裁办运营可删除"):
        await DataDemandService(provider_auth(), db).delete(int(created.id))
    await service.delete(int(created.id))
    assert (
        await service.page(search=DataDemandQueryParam(period_code="26H2"))
    ).total == 0


async def test_stage_overview_launch_and_remind(db):
    service = PeriodStageService(ops_auth(), db)
    overview = await service.overview(1)
    assert [stage.stage_code for stage in overview.stages] == [
        tpl["code"] for tpl in STAGE_TEMPLATE
    ]
    assert overview.dept_total == 2  # 停用部门不计入
    assert all(stage.total == 2 and stage.done == 0 for stage in overview.stages)
    assert (overview.enabled_count, overview.remind_count) == (0, 7)
    assert len((await service.overview(1)).stages) == 7  # 二次读取不重复建行

    stage_id = overview.stages[0].id
    updated = await service.update(
        stage_id,
        StageUpdateSchema(
            start_date=date(2026, 7, 1), end_date=date(2026, 7, 8), status="active"
        ),
    )
    assert updated.enabled is True and updated.status == "active"
    toggled = await service.toggle(stage_id, StageSwitchSchema(enabled=False))
    assert toggled.status == "not_started" and toggled.enabled is False
    rule = await service.update_rule(
        stage_id,
        StageRuleSchema(
            auto_remind=False,
            overdue_days=2,
            remind_time="10:00",
            message_template="模板",
        ),
    )
    assert (rule.auto_remind, rule.overdue_days, rule.remind_time) == (
        False,
        2,
        "10:00",
    )

    preview = await service.launch(
        StageLaunchSchema(period_id=1, kind="draft", dry_run=True)
    )
    assert (
        preview.dry_run and preview.affected == 2 and preview.stage_code == "goal_draft"
    )
    launched = await service.launch(
        StageLaunchSchema(period_id=1, kind="draft", note="请周五前完成")
    )
    assert launched.affected == 2 and launched.launched_at is not None
    logs = await service.logs(1)
    assert [log.action_type for log in logs] == ["launch_draft"]
    assert "请周五前完成" in logs[0].summary

    remind = await service.remind(stage_id)
    assert (
        remind.action_type == "manual_remind"
        and remind.target == "2 个未完成部门相关责任人"
    )
    assert len(await service.logs(1, stage_code="goal_draft")) == 2

    with pytest.raises(CustomException, match="仅总裁办运营或管理员"):
        await PeriodStageService(provider_auth(), db).toggle(
            stage_id, StageSwitchSchema(enabled=True)
        )


async def test_new_period_initializes_seven_stages(db):
    """新建周期即初始化 7 阶段模板；周期类型随入参落库。"""
    from app.modules.perf.period.period_schema import PeriodCreateSchema
    from app.modules.perf.period.period_service import PeriodService

    created = await PeriodService(ops_auth(), db).create(
        PeriodCreateSchema(period_code="27FY", name="2027年度", period_type="年度")
    )
    assert created.period_type == "年度"
    overview = await PeriodStageService(ops_auth(), db).overview(int(created.id))
    assert [stage.stage_code for stage in overview.stages] == [
        tpl["code"] for tpl in STAGE_TEMPLATE
    ]
    assert all(
        stage.status == "not_started" and stage.enabled is False
        for stage in overview.stages
    )
    assert overview.period_type == "年度"
