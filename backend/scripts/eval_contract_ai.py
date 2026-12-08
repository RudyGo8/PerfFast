"""P7 合约 AI 性能基线（只读）：审查、简报与上下文的 P50/P95。

    ENVIRONMENT=dev VECTOR_STORE_ENABLE=false uv run python scripts/eval_contract_ai.py

只读：``persist=False`` 不写缓存，不提交审批，不调用模型（语义分析默认关闭）。
"""

from __future__ import annotations

import argparse
import asyncio
import statistics
import sys
from pathlib import Path
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import select, text  # noqa: E402
from sqlalchemy.orm import selectinload  # noqa: E402

from app.core.base_schema import AuthSchema, CoreUserSchema  # noqa: E402
from app.core.database import async_db_session  # noqa: E402
from app.core.exceptions import CustomException  # noqa: E402
from app.modules.perf.contract.contract_service import ContractService  # noqa: E402
from app.modules.perf.contract_ai.schema import (  # noqa: E402
    ContractAiBriefRequest,
    ContractAiDraftRequest,
    ContractAiReviewRequest,
)
from app.modules.perf.contract_ai.service import ContractAiService  # noqa: E402
from app.modules.system.auth.service import LoginService  # noqa: E402
from app.modules.system.role.model import RoleModel  # noqa: E402
from app.modules.system.user.model import UserModel  # noqa: E402


async def _auth(db) -> AuthSchema:
    row = (
        await db.execute(
            text(
                "select assignee_id, assignee_role from biz_workflow_task "
                "where status = 'pending' and assignee_id is not null "
                "group by assignee_id, assignee_role order by count(*) desc limit 1"
            )
        )
    ).first()
    if row is None:
        raise SystemExit("开发库没有 pending 待办，无法确定测试身份")
    user = await db.scalar(
        select(UserModel)
        .options(selectinload(UserModel.roles).selectinload(RoleModel.menus))
        .where(UserModel.id == int(row[0]))
    )
    if user is None:
        raise SystemExit("待办用户不存在")
    permissions, menu_ids = LoginService._collect_permissions(user, identity_role_code=row[1] or None)
    return AuthSchema(
        user=CoreUserSchema(id=user.id, username=user.username, name=user.name, dept_id=user.dept_id),
        is_admin=False,
        permissions=permissions,
        menu_ids=menu_ids,
        identity={"kind": "role", "role_code": row[1], "dept_id": None} if row[1] else None,
    )


async def _contract(db, auth) -> int:
    # 优先有目标行的合约，避免性能基线落在空合约上
    ids = (
        await db.execute(
            text(
                "select contract_id from biz_contract_target where is_deleted = false "
                "group by contract_id having count(*) >= 3 order by count(*) desc limit 40"
            )
        )
    ).scalars().all()
    ids = list(ids) + list(
        (await db.execute(text("select id from biz_contract where is_deleted = false order by id desc limit 80"))).scalars()
    )
    service = ContractService(auth, db)
    for contract_id in ids:
        try:
            await service.detail(int(contract_id))
            return int(contract_id)
        except CustomException:
            continue
    raise SystemExit("当前身份看不到任何经营合约")


def _stats(name: str, values: list[float]) -> None:
    ordered = sorted(values)
    p50 = statistics.median(ordered)
    index = min(len(ordered) - 1, max(0, int(round(len(ordered) * 0.95)) - 1))
    print(f"{name:<18} n={len(ordered):<3} P50={p50:7.1f}ms  P95={ordered[index]:7.1f}ms  max={ordered[-1]:7.1f}ms")


async def main(repeat: int) -> None:
    async with async_db_session() as db:
        auth = await _auth(db)
        contract_id = await _contract(db, auth)
        service = ContractAiService(auth, db)
        for _ in range(2):  # 预热
            await service.review(ContractAiReviewRequest(contract_id=contract_id), persist=False)
            await service.brief(ContractAiBriefRequest(contract_id=contract_id), persist=False)

        review: list[float] = []
        brief: list[float] = []
        context: list[float] = []
        analyze: list[float] = []
        for _ in range(repeat):
            started = perf_counter()
            await service.review(ContractAiReviewRequest(contract_id=contract_id, refresh=True), persist=False)
            review.append((perf_counter() - started) * 1000)

            started = perf_counter()
            await service.brief(ContractAiBriefRequest(contract_id=contract_id, refresh=True), persist=False)
            brief.append((perf_counter() - started) * 1000)

            started = perf_counter()
            await service.context(ContractAiDraftRequest(contract_id=contract_id))
            context.append((perf_counter() - started) * 1000)

            detail = await service.contracts.detail(contract_id)
            started = perf_counter()
            await service.analyze(ContractAiDraftRequest(contract_id=contract_id))
            analyze.append((perf_counter() - started) * 1000)
        print(f"contract_id={contract_id} dept={detail.dept_name} targets={len(detail.targets)}")
        _stats("review", review)
        _stats("brief", brief)
        _stats("context", context)
        _stats("analyze", analyze)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--repeat", type=int, default=20)
    args = parser.parse_args()
    asyncio.run(main(max(3, args.repeat)))
