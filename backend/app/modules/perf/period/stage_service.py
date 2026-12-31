"""工作排期 · 阶段控制台业务编排。

每个考核周期固定 7 个阶段（`STAGE_TEMPLATE`）：排期时间、阶段状态、门禁开关与飞书催办规则
落在 `biz_period_stage`；阶段进度不落库，由合约 / 季度监控 / 自评 / 校准 / 汇总等业务表
实时统计（口径见 `_progress`）。一键发起复用合约模块既有动作（发起签约、批量发起考核），
本模块只负责阶段开关、校验结论与通知留痕。

飞书外部推送按系统既有口径先做模拟：通知与催办只落 `biz_stage_notify_log` 留痕，不实际外发。
"""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import RET
from app.core.admin import has_admin_privilege
from app.core.base_schema import AuthSchema
from app.core.exceptions import CustomException
from app.modules.perf.constants import (
    LAUNCH_DRAFT,
    LAUNCH_EVAL,
    LAUNCH_SIGN,
    LAUNCH_STAGE_MAP,
    ROLE_PRESIDENT_OFFICE_OPS,
    STAGE_ACTIVE,
    STAGE_CLOSED,
    STAGE_CONTRACT_SIGN,
    STAGE_GOAL_APPROVE,
    STAGE_GOAL_DRAFT,
    STAGE_NOT_STARTED,
    STAGE_QUARTERLY_TRACK,
    STAGE_REVIEW_CALIBRATE,
    STAGE_SELF_EVAL,
    STAGE_SUMMARY_APPROVE,
    STAGE_TEMPLATE,
)
from app.modules.perf.contract.model import ContractModel, ContractTrackingModel
from app.modules.perf.org.scope import get_user_role_codes
from app.modules.perf.review.model import (
    PerfSummaryModel,
    ScoreReviewModel,
    SelfEvalRecordModel,
)
from app.modules.perf.strategy.model import StrategyL1Model, StrategyL2Model
from app.modules.system.dept.model import DeptModel

from .model import PeriodModel, PeriodStageModel, StageNotifyLogModel
from .period_schema import ensure_date_range
from .stage_schema import (
    StageLaunchOutSchema,
    StageLaunchSchema,
    StageNotifyLogOutSchema,
    StageOutSchema,
    StageOverviewSchema,
    StageRuleSchema,
    StageSwitchSchema,
    StageUpdateSchema,
)

LAUNCH_TITLES = {
    LAUNCH_DRAFT: "一键启动合约编制",
    LAUNCH_SIGN: "一键发起合约签约",
    LAUNCH_EVAL: "一键启动合约考核",
}

# 自评记录已提交过的状态（提交初审后被驳回也算完成过自评）
SELF_EVAL_DONE_STATUSES = ("submitted", "rejected", "archived")


async def ensure_stages(
    db: AsyncSession, period: PeriodModel, user_id: int | None
) -> list[PeriodStageModel]:
    """补齐该周期的 7 阶段排期（幂等）。先锁周期行，避免并发查看时重复插入。"""
    await db.scalar(
        select(PeriodModel.id).where(PeriodModel.id == period.id).with_for_update()
    )
    stmt = (
        select(PeriodStageModel)
        .where(
            PeriodStageModel.period_id == period.id,
            PeriodStageModel.is_deleted.is_(False),
        )
        .order_by(PeriodStageModel.seq, PeriodStageModel.id)
    )
    rows = list((await db.scalars(stmt)).all())
    existing = {row.stage_code for row in rows}
    for tpl in STAGE_TEMPLATE:
        if tpl["code"] in existing:
            continue
        db.add(
            PeriodStageModel(
                period_id=period.id,
                stage_code=tpl["code"],
                seq=tpl["seq"],
                name=tpl["name"],
                module=tpl["module"],
                notify_roles=tpl["roles"],
                status=STAGE_NOT_STARTED,
                enabled=False,
                auto_remind=True,
                overdue_days=tpl["overdue_days"],
                remind_time=tpl["remind_time"],
                message_template=(
                    f"【经营合约提醒】{period.period_code}「{tpl['name']}」待您处理，"
                    "请及时前往系统完成操作（附直达链接）。"
                ),
                created_id=user_id,
                updated_id=user_id,
            )
        )
    if len(existing) < len(STAGE_TEMPLATE):
        await db.flush()
        rows = list((await db.scalars(stmt)).all())
    return rows


class PeriodStageService:
    """阶段控制台：总览、维护排期、开关、催办规则、立即催办、一键发起与通知留痕。"""

    def __init__(self, auth: AuthSchema, db: AsyncSession) -> None:
        self.auth = auth
        self.db = db

    async def overview(self, period_id: int) -> StageOverviewSchema:
        """周期总览：顶部统计 + 7 阶段排期（含实时进度）。"""
        period = await self._get_period(period_id)
        stages = await ensure_stages(self.db, period, self.auth.user.id)
        total, progress = await self._progress(period.id)
        items = [
            self._to_out(row, done=progress.get(row.stage_code, 0), total=total)
            for row in stages
        ]
        return StageOverviewSchema(
            period_id=period.id,
            period_code=period.period_code,
            period_name=period.name,
            period_type=period.period_type,
            start_date=period.start_date,
            end_date=period.end_date,
            is_current=period.is_current,
            dept_total=total,
            signed_count=progress.get(STAGE_CONTRACT_SIGN, 0),
            enabled_count=sum(1 for item in items if item.enabled),
            remind_count=sum(1 for item in items if item.auto_remind),
            active_names=[item.name for item in items if item.status == STAGE_ACTIVE],
            stages=items,
        )

    async def update(self, id: int, data: StageUpdateSchema) -> StageOutSchema:
        """维护阶段起止时间与状态；状态改为「进行中」即开启开关，其余状态关闭开关。"""
        await self._assert_ops()
        row = await self._get_stage(id)
        ensure_date_range(data.start_date, data.end_date)
        row.start_date = data.start_date
        row.end_date = data.end_date
        row.status = data.status
        row.enabled = data.status == STAGE_ACTIVE
        row.updated_id = self.auth.user.id
        await self.db.flush()
        return await self._out_with_progress(row)

    async def toggle(self, id: int, data: StageSwitchSchema) -> StageOutSchema:
        """切换阶段总开关；关闭时全部部门已完成则记为「已结束」，否则回到「未开启」。"""
        await self._assert_ops()
        row = await self._get_stage(id)
        total, progress = await self._progress(row.period_id)
        done = progress.get(row.stage_code, 0)
        row.enabled = data.enabled
        row.status = (
            STAGE_ACTIVE
            if data.enabled
            else (STAGE_CLOSED if total and done >= total else STAGE_NOT_STARTED)
        )
        row.updated_id = self.auth.user.id
        await self.db.flush()
        return self._to_out(row, done=done, total=total)

    async def update_rule(self, id: int, data: StageRuleSchema) -> StageOutSchema:
        """保存飞书通知与超时催办规则。"""
        await self._assert_ops()
        row = await self._get_stage(id)
        row.auto_remind = data.auto_remind
        row.overdue_days = data.overdue_days
        row.remind_time = data.remind_time
        row.message_template = data.message_template
        row.updated_id = self.auth.user.id
        await self.db.flush()
        return await self._out_with_progress(row)

    async def remind(self, id: int) -> StageNotifyLogOutSchema:
        """立即催办：向该阶段未完成部门的责任人发飞书催办（模拟），只落留痕。"""
        await self._assert_ops()
        row = await self._get_stage(id)
        total, progress = await self._progress(row.period_id)
        pending = max(total - progress.get(row.stage_code, 0), 0)
        target = f"{pending} 个未完成部门相关责任人" if pending else "全量相关责任人"
        log = self._add_log(
            row,
            "manual_remind",
            "手动立即催办",
            target,
            f"手动触发「{row.name}」飞书催办卡片（模拟），附直达业务页面链接。",
        )
        await self.db.flush()
        return self._to_log(log)

    async def logs(
        self, period_id: int, stage_code: str | None = None
    ) -> list[StageNotifyLogOutSchema]:
        """通知与催办留痕，按时间倒序。"""
        await self._get_period(period_id)
        stmt = select(StageNotifyLogModel).where(
            StageNotifyLogModel.period_id == period_id,
            StageNotifyLogModel.is_deleted.is_(False),
        )
        if stage_code:
            stmt = stmt.where(StageNotifyLogModel.stage_code == stage_code)
        rows = (
            await self.db.scalars(stmt.order_by(StageNotifyLogModel.id.desc()))
        ).all()
        return [self._to_log(row) for row in rows]

    async def launch(self, data: StageLaunchSchema) -> StageLaunchOutSchema:
        """一键发起编制 / 签约 / 考核：`dry_run` 只回校验结论，确认后执行并留痕。"""
        await self._assert_ops()
        period = await self._get_period(data.period_id)
        stages = await ensure_stages(self.db, period, self.auth.user.id)
        stage = next(
            row for row in stages if row.stage_code == LAUNCH_STAGE_MAP[data.kind]
        )
        title = LAUNCH_TITLES[data.kind]

        if data.kind == LAUNCH_DRAFT:
            check, target, affected, dept_names = await self._draft_preview()
        elif data.kind == LAUNCH_SIGN:
            check, target, affected, dept_names = await self._sign_preview(period.id)
        else:
            check, target, affected, dept_names = await self._eval_preview(period.id)

        if data.dry_run:
            return StageLaunchOutSchema(
                kind=data.kind,
                stage_code=stage.stage_code,
                check=check,
                target=target,
                affected=affected,
                dept_names=dept_names,
                dry_run=True,
                launched_at=stage.launched_at,
            )

        if data.kind == LAUNCH_SIGN:
            dept_names = await self._initiate_sign(period.id)
            affected = len(dept_names)
        elif data.kind == LAUNCH_EVAL:
            dept_names = await self._launch_evaluation(period.id)
            affected = len(dept_names)

        now = datetime.now(UTC)
        stage.enabled = True
        stage.status = STAGE_ACTIVE
        stage.launched_at = now
        stage.updated_id = self.auth.user.id
        summary = f"{title}执行成功，已开启阶段开关并推送飞书卡片（模拟）。"
        if data.note:
            summary += data.note
        self._add_log(stage, f"launch_{data.kind}", title, target, summary)
        await self.db.flush()
        return StageLaunchOutSchema(
            kind=data.kind,
            stage_code=stage.stage_code,
            check=check,
            target=target,
            affected=affected,
            dept_names=dept_names,
            dry_run=False,
            launched_at=now,
        )

    # ── 内部方法 ──────────────────────────────────────────────────────

    async def _progress(self, period_id: int) -> tuple[int, dict[str, int]]:
        """覆盖考核部门数与各阶段已完成部门数（按业务表实时统计）。"""
        from app.modules.perf.contract.contract_service import (
            SIGN_BOTH,
            STATUS_CEO_APPROVED,
            STATUS_DRAFT,
        )
        from app.modules.perf.review.service import EVALUATED_SUMMARY_STATUSES

        total = (
            await self.db.scalar(
                select(func.count(DeptModel.id)).where(
                    DeptModel.is_deleted.is_(False), DeptModel.status == 0
                )
            )
            or 0
        )
        contracts = (
            await self.db.execute(
                select(
                    ContractModel.dept_id,
                    ContractModel.approval_status,
                    ContractModel.sign_status,
                    ContractModel.submit_count,
                ).where(
                    ContractModel.period_id == period_id,
                    ContractModel.is_deleted.is_(False),
                )
            )
        ).all()
        drafted = {
            dept_id
            for dept_id, status, _sign, count in contracts
            if status != STATUS_DRAFT or count > 0
        }
        approved = {
            dept_id
            for dept_id, status, _sign, _count in contracts
            if status == STATUS_CEO_APPROVED
        }
        signed = {
            dept_id for dept_id, _status, sign, _count in contracts if sign == SIGN_BOTH
        }

        async def depts(model, *conditions) -> set[int]:
            stmt = select(model.dept_id).where(
                model.period_id == period_id, model.is_deleted.is_(False), *conditions
            )
            return set((await self.db.scalars(stmt.distinct())).all())

        tracked = await depts(ContractTrackingModel)
        self_evaluated = await depts(
            SelfEvalRecordModel, SelfEvalRecordModel.status.in_(SELF_EVAL_DONE_STATUSES)
        )
        calibrated = await depts(
            ScoreReviewModel, ScoreReviewModel.calibration_status == "calibrated"
        )
        summarized = await depts(
            PerfSummaryModel, PerfSummaryModel.status.in_(EVALUATED_SUMMARY_STATUSES)
        )
        return total, {
            STAGE_GOAL_DRAFT: len(drafted),
            STAGE_GOAL_APPROVE: len(approved),
            STAGE_CONTRACT_SIGN: len(signed),
            STAGE_QUARTERLY_TRACK: len(tracked),
            STAGE_SELF_EVAL: len(self_evaluated),
            STAGE_REVIEW_CALIBRATE: len(calibrated),
            STAGE_SUMMARY_APPROVE: len(summarized),
        }

    async def _draft_preview(self) -> tuple[str, str, int, list[str]]:
        """启动编制：校验一/二级策略是否已维护。"""
        l1 = (
            await self.db.scalar(
                select(func.count(StrategyL1Model.id)).where(
                    StrategyL1Model.status == "active",
                    StrategyL1Model.is_deleted.is_(False),
                )
            )
            or 0
        )
        l2 = (
            await self.db.scalar(
                select(func.count(StrategyL2Model.id)).where(
                    StrategyL2Model.status == "active",
                    StrategyL2Model.is_deleted.is_(False),
                )
            )
            or 0
        )
        dept_total = await self._dept_total()
        check = (
            f"已校验：一/二级策略已维护（{l1} 条一级策略 / {l2} 条二级策略）。"
            if l1 and l2
            else "校验未通过：暂无生效的一/二级策略，请先在战略管理中维护。"
        )
        return check, f"{dept_total} 个部门被考核人、财务角色、人力BP", dept_total, []

    async def _sign_candidates(self, period_id: int) -> list[ContractModel]:
        """审批通过、未发起签约、且甲乙方齐全的合约。"""
        from app.modules.perf.contract.contract_service import (
            SIGN_UNSIGNED,
            STATUS_CEO_APPROVED,
        )

        stmt = (
            select(ContractModel)
            .where(
                ContractModel.period_id == period_id,
                ContractModel.is_deleted.is_(False),
                ContractModel.approval_status == STATUS_CEO_APPROVED,
                ContractModel.sign_status == SIGN_UNSIGNED,
                ContractModel.archived_at.is_(None),
                ContractModel.party_a_id.is_not(None),
                ContractModel.party_b_id.is_not(None),
            )
            .order_by(ContractModel.id)
        )
        return list((await self.db.scalars(stmt)).all())

    async def _sign_preview(self, period_id: int) -> tuple[str, str, int, list[str]]:
        rows = await self._sign_candidates(period_id)
        names = [row.dept_name for row in rows]
        check = (
            f"已校验：{len(rows)} 个部门目标审批已通过终审，可批量发起签署。"
            if rows
            else "暂无审批通过且未发起签约的部门。"
        )
        return check, f"{len(rows)} 个部门签约乙方及签约甲方", len(rows), names

    async def _initiate_sign(self, period_id: int) -> list[str]:
        """逐份调用合约模块的发起签约（沿用其权重、指标与留痕校验），失败的单份跳过。"""
        from app.modules.perf.contract.contract_schema import ContractSignInitiateSchema
        from app.modules.perf.contract.contract_service import ContractService

        service = ContractService(self.auth, self.db)
        initiated: list[str] = []
        for contract in await self._sign_candidates(period_id):
            try:
                await service.initiate_sign(
                    ContractSignInitiateSchema(contract_id=contract.id)
                )
            except CustomException:
                continue
            initiated.append(contract.dept_name)
        return initiated

    async def _eval_preview(self, period_id: int) -> tuple[str, str, int, list[str]]:
        from app.modules.perf.contract.contract_schema import (
            ContractEvaluationBatchLaunchSchema,
        )
        from app.modules.perf.contract.contract_service import ContractService

        preview = await ContractService(self.auth, self.db).launch_evaluation_batch(
            ContractEvaluationBatchLaunchSchema(period_id=period_id, dry_run=True)
        )
        check = (
            f"已校验：{preview.count} 个已签署部门将自动生成年终自评任务。"
            if preview.count
            else "暂无已签约且未发起考核的部门。"
        )
        return (
            check,
            "已签约部门被考核人、财务角色、人力BP",
            preview.count,
            preview.dept_names,
        )

    async def _launch_evaluation(self, period_id: int) -> list[str]:
        from app.modules.perf.contract.contract_schema import (
            ContractEvaluationBatchLaunchSchema,
        )
        from app.modules.perf.contract.contract_service import ContractService

        result = await ContractService(self.auth, self.db).launch_evaluation_batch(
            ContractEvaluationBatchLaunchSchema(period_id=period_id, dry_run=False)
        )
        return result.dept_names

    async def _dept_total(self) -> int:
        return (
            await self.db.scalar(
                select(func.count(DeptModel.id)).where(
                    DeptModel.is_deleted.is_(False), DeptModel.status == 0
                )
            )
            or 0
        )

    async def _out_with_progress(self, row: PeriodStageModel) -> StageOutSchema:
        total, progress = await self._progress(row.period_id)
        return self._to_out(row, done=progress.get(row.stage_code, 0), total=total)

    @staticmethod
    def _to_out(row: PeriodStageModel, *, done: int, total: int) -> StageOutSchema:
        item = StageOutSchema.model_validate(row)
        item.done = done
        item.total = total
        item.rate = round(done * 100 / total, 1) if total else 0.0
        return item

    @staticmethod
    def _to_log(row: StageNotifyLogModel) -> StageNotifyLogOutSchema:
        return StageNotifyLogOutSchema(
            id=row.id,
            stage_code=row.stage_code,
            action_type=row.action_type,
            title=row.title,
            target=row.target,
            summary=row.summary,
            operator_name=row.operator_name,
            operated_at=row.created_time,
        )

    def _add_log(
        self,
        stage: PeriodStageModel,
        action_type: str,
        title: str,
        target: str,
        summary: str,
    ) -> StageNotifyLogModel:
        log = StageNotifyLogModel(
            period_id=stage.period_id,
            stage_code=stage.stage_code,
            action_type=action_type,
            title=title,
            target=target,
            summary=summary,
            operator_id=self.auth.user.id,
            operator_name=self.auth.user.name or "",
            created_id=self.auth.user.id,
            updated_id=self.auth.user.id,
        )
        self.db.add(log)
        return log

    async def _assert_ops(self) -> None:
        """写操作仅限总裁办运营与管理员（只读角色可查看全公司排期）。"""
        if has_admin_privilege(self.auth):
            return
        if ROLE_PRESIDENT_OFFICE_OPS in await get_user_role_codes(self.auth, self.db):
            return
        raise CustomException(
            msg="仅总裁办运营或管理员可操作工作排期", code=RET.FORBIDDEN.code
        )

    async def _get_period(self, period_id: int) -> PeriodModel:
        period = await self.db.scalar(
            select(PeriodModel).where(
                PeriodModel.id == period_id, PeriodModel.is_deleted.is_(False)
            )
        )
        if period is None:
            raise CustomException(msg="考核周期不存在", code=RET.NOT_FOUND.code)
        return period

    async def _get_stage(self, id: int) -> PeriodStageModel:
        row = await self.db.scalar(
            select(PeriodStageModel).where(
                PeriodStageModel.id == id, PeriodStageModel.is_deleted.is_(False)
            )
        )
        if row is None:
            raise CustomException(msg="阶段排期不存在", code=RET.NOT_FOUND.code)
        return row
