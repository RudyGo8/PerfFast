"""按合约 ID 恢复旧版 COO 驳回遗漏的运营待办。默认仅检查，--apply 才提交。"""

import argparse
import asyncio

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

import app.api.v1.routers  # noqa: F401
from app.config.setting import settings
from app.modules.perf.approval.workflow_constants import INSTANCE_PENDING, INSTANCE_REJECTED
from app.modules.perf.approval.workflow_runtime import WorkflowRuntimeEngine
from app.modules.perf.constants import ACTION_REJECT, NODE_COO
from app.modules.perf.contract.contract_service import SIGN_UNSIGNED, ContractService
from app.modules.perf.contract.model import ContractApprovalModel, ContractTargetModel
from app.modules.perf.contract.workflow import (
    NODE_COO_REVIEW,
    NODE_COO_SUBMIT,
    STATUS_REJECTED,
    contract_chain_issues,
)
from scripts.backfill_contract_versions import _actor


async def restore(service: ContractService, contract_id: int, *, apply: bool = False) -> bool:
    """只处理仍停在原 COO 驳回且未修改指标的合约，复用实例绑定的流程快照。"""
    db = service.db
    contract = await service._get_contract(contract_id, for_update=True)
    if contract.archived_at or contract.approval_status != STATUS_REJECTED or contract.sign_status != SIGN_UNSIGNED:
        return False
    last = await service._last_instance(contract_id)
    if last is None:
        return False
    engine = WorkflowRuntimeEngine.for_auth(service.auth)
    instance = await engine._lock_instance(db, last.id)
    if (
        instance.status != INSTANCE_REJECTED
        or instance.archived_at
        or instance.current_node_key != NODE_COO_REVIEW
        or instance.reject_target != NODE_COO_SUBMIT
        or instance.round != contract.submit_count + 1
    ):
        return False
    document = await engine._document(instance)
    if contract_chain_issues(document):
        return False
    record = await db.scalar(
        select(ContractApprovalModel).where(ContractApprovalModel.contract_id == contract_id, ContractApprovalModel.is_deleted.is_(False)).order_by(ContractApprovalModel.id.desc()).limit(1)
    )
    if not record or (record.node, record.action, record.round) != (NODE_COO, ACTION_REJECT, instance.round):
        return False
    if await db.scalar(select(ContractTargetModel.id).where(ContractTargetModel.contract_id == contract_id, ContractTargetModel.updated_time > record.operated_time).limit(1)):
        return False
    if not apply:
        return True

    operator = service._operator()
    context = await engine._build_context(db, engine._adapter(instance.biz_type), instance, None)
    instance.status = INSTANCE_PENDING
    instance.completed_at = None
    instance.active_key = engine._active_key(instance.biz_type, instance.biz_id)
    contract.submit_count += 1
    await engine._activate_return_node(db, instance=instance, document=document, target=NODE_COO_SUBMIT, context=context, operator=operator)
    await engine._write_log(
        db,
        instance=instance,
        action="repair_coo_return",
        operator=operator,
        node_code=NODE_COO_SUBMIT,
        from_status=INSTANCE_REJECTED,
        to_status=instance.status,
        comment="补建 COO 驳回后的总裁办运营待办",
    )
    return True


async def run(contract_id: int, apply: bool) -> None:
    engine = create_async_engine(settings.ASYNC_DB_URI)
    try:
        async with AsyncSession(engine) as db:
            eligible = await restore(ContractService(await _actor(db), db), contract_id, apply=apply)
            if apply and eligible:
                await db.commit()
            print(f"合约 {contract_id}：" + (("已恢复" if apply else "可恢复") if eligible else "不符合恢复条件"))
    finally:
        await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--contract-id", type=int, required=True)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    asyncio.run(run(args.contract_id, args.apply))
