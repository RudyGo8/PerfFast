"""Reconcile imported identity anchors and preview the authoritative 26H2 workbook."""

import argparse
import asyncio
import json
import tarfile
from collections import Counter, defaultdict
from pathlib import Path

from sqlalchemy import select

import app.api.v1.routers  # noqa: F401

from app.core.base_schema import AuthSchema, CoreUserSchema
from app.core.database import async_db_session
from app.modules.perf.org_mapping.service import FEISHU_OPEN_ID, OrgMappingService, normalized, read_mapping_workbook
from app.modules.perf.period.model import PeriodModel
from app.modules.system.user.model import UserModel


async def reconcile(archive_path: Path, workbook_path: Path, apply: bool) -> None:
    with tarfile.open(archive_path) as archive:
        source = archive.extractfile("./data/users.jsonl")
        if source is None:
            raise ValueError("归档缺少 users 数据")
        with source:
            legacy = [json.loads(line) for line in source]
        source = archive.extractfile("./data/org_departments.jsonl")
        if source is None:
            raise ValueError("归档缺少 org_departments 数据")
        with source:
            legacy_departments = [json.loads(line) for line in source]
    open_ids = Counter(row["open_id"] for row in legacy)

    rows = read_mapping_workbook(workbook_path.read_bytes())
    async with async_db_session() as db, db.begin():
        user_query = select(UserModel).order_by(UserModel.id)
        users = (await db.scalars(user_query.with_for_update() if apply else user_query)).all()
        by_login = {user.username: user for user in users if not user.is_deleted and user.status == 0}
        claimed = {user.feishu_open_id for user in users if user.feishu_open_id}
        pending = 0
        for row in legacy:
            open_id = row["open_id"]
            user = by_login.get(open_id)
            if not (
                user and not user.feishu_open_id and user.name == row["name"]
                and row["status"] == "active" and open_ids[open_id] == 1
                and FEISHU_OPEN_ID.fullmatch(open_id) and open_id not in claimed
            ):
                continue
            pending += 1
            if apply:
                user.feishu_open_id = open_id
        print(f"Open ID 回填候选 {pending}，实际写入 {pending if apply else 0}。")

        employees = defaultdict(set)
        for department in legacy_departments:
            number = normalized(str(department["employee_id"] or ""))
            name = normalized(department["head_name"])
            open_id = department["head_open_id"]
            if number and name and open_id:
                employees[number, name].add(open_id)
        workbook_numbers = Counter(row.dept_head_employee_no for row in rows)
        claimed_numbers = {user.employee_no for user in users if user.employee_no}
        pending_numbers = 0
        for row in rows:
            number = row.dept_head_employee_no
            anchors = employees[number, row.dept_head]
            if len(anchors) != 1 or workbook_numbers[number] != 1 or number in claimed_numbers:
                continue
            anchor = next(iter(anchors))
            user = by_login.get(anchor)
            if not (user and not user.employee_no and user.feishu_open_id == anchor and user.name == row.dept_head):
                continue
            pending_numbers += 1
            if apply:
                user.employee_no = number
                claimed_numbers.add(number)
        await db.flush()
        print(f"工号回填候选 {pending_numbers}，实际写入 {pending_numbers if apply else 0}。")

        period = await db.scalar(select(PeriodModel).where(PeriodModel.period_code == "26H2", PeriodModel.is_deleted.is_(False)))
        if period is None:
            raise ValueError("缺少 26H2 考核周期")
        operator = next(user for user in users if user.is_superuser and user.status == 0 and not user.is_deleted)
        service = OrgMappingService(AuthSchema(user=CoreUserSchema.model_validate(operator)), db)
        result = await service.preview(period.id, rows)
        issues_by_row: dict[int, list[str]] = {}
        for issue in result.issues:
            issues_by_row.setdefault(issue.row, []).append(issue.field)
        print(f"26H2 预览 {len(rows)} 行，可确认 {result.can_confirm}，候选授权 {len(result.added)}。")
        print("| 行 | 类型 | 体系 | 部门 | 部门负责人 | 分管 EMT | 人力 BP | 签约甲方 | 未匹配字段 |")
        print("| ---: | --- | --- | --- | --- | --- | --- | --- | --- |")
        for index, row in enumerate(rows, start=1):
            values = (
                index, row.type, row.system, row.department, row.dept_head, row.emt, row.bp,
                row.contract_party_a, "、".join(issues_by_row.get(index, [])) or "—",
            )
            print("| " + " | ".join(str(value or "—") for value in values) + " |")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("workbook", type=Path)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    asyncio.run(reconcile(args.archive, args.workbook, args.apply))
