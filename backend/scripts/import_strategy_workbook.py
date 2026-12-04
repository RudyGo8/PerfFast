"""为已存在的战略树补齐年度、季度事实与承接部门，保留原 ID 和已维护数据。"""

import argparse
import asyncio
import re
from collections import Counter
from pathlib import Path
from unicodedata import normalize

from openpyxl import load_workbook
from sqlalchemy import select

from app.core.base_model import MappedBase
from app.core.database import async_db_session
from app.modules.perf.constants import PROGRESS_GRADE_PERCENT
from app.modules.perf.org.model import DeptProfileModel
from app.modules.perf.strategy.model import (
    StrategyL1Model,
    StrategyL1TrackingModel,
    StrategyL2DeptModel,
    StrategyL2Model,
    StrategyModel,
)
from app.modules.system.dept.model import DeptModel
from app.utils.import_util import ImportUtil

SHEETS = ("【战略】（年中调整版）", "【一级策略】（年中调整版）", "【二级策略】 （年中调整版）")
GRADES = {
    "规划与启动阶段": "planning",
    "执行中期阶段": "mid_execution",
    "稳步推进阶段": "steady_progress",
    "收尾阶段": "final_stage",
}
RISKS = {"进度正常": "normal", "进度超前": "normal", "进度预警": "warning", "进度风险": "risk"}

# 仅在**同一行其它列给出正式部门名**时启用（证据见 XLSX【二级策略】H/I 列）：
# - PPMO 行的「对应签订经营合约部门」均为「产品与项目管理办公室」；
# - *产品线 行的合约部门均为对应的 *业务线，部门表只有业务线；
# - 品牌管理中心 行合约部门为「品牌管理中心」，承接列是「品牌管理中心 + 附注」。
# 其余 BU/产品部/流程组织在 sys_dept 无对应一级部门，保持未匹配，不臆测。
DEPT_ALIASES = {
    "PPMO": "产品与项目管理办公室",
    "电子变速系统产品线": "电子变速系统业务线",
    "功率计与轮组产品线": "功率计与轮组业务线",
}


def key(value: str | None) -> str:
    return " ".join(normalize("NFKC", value or "").split())


def cell_text(value) -> str | None:
    return str(value) if value is not None and str(value).strip() else None


def unique_by_name(rows):
    counts = Counter(key(row.name) for row in rows)
    return {key(row.name): row for row in rows if counts[key(row.name)] == 1}


def match_dept(token: str, depts: dict[str, "DeptModel"]) -> str | None:
    """科室名解析：精确 → 有证据的别名 → 部门名后接附注（「品牌管理中心 其中…」）。"""
    if token in depts:
        return token
    alias = DEPT_ALIASES.get(token)
    if alias and key(alias) in depts:
        return key(alias)
    for name in depts:
        if token.startswith(name) and token[len(name):len(name) + 1].isspace():
            return name
    return None


def read_source(path: Path, year: int):
    book = load_workbook(path, read_only=True, data_only=True)
    try:
        sections = []
        for name in SHEETS:
            sheet = book[name]
            sheet.reset_dimensions()
            rows = iter(sheet.values)
            headers = next(rows)
            sections.append([dict(zip(headers, row, strict=True)) for row in rows if row[0]])
        if not sections[1] or f"一级策略{year % 100:02d}年目标" not in sections[1][0]:
            raise ValueError("工作簿一级策略目标年度与参数不符")
        return sections
    finally:
        book.close()


async def reconcile(path: Path, year: int, apply: bool) -> tuple[Counter, Counter]:
    ImportUtil.find_models(MappedBase)
    themes, level1, level2 = read_source(path, year)
    touched: Counter = Counter()
    unmatched: Counter = Counter()
    async with async_db_session() as db:
        roots = unique_by_name(
            list(
                await db.scalars(
                    select(StrategyModel)
                    .where(
                        StrategyModel.is_deleted.is_(False),
                        (StrategyModel.year == year) | StrategyModel.year.is_(None),
                    )
                    .order_by(StrategyModel.id)
                    .with_for_update()
                )
            )
        )
        matched_roots = {roots[key(item["战略名称"])].id for item in themes if key(item["战略名称"]) in roots}
        touched["unmatched_strategy"] = len(themes) - len(matched_roots)
        for root in roots.values():
            if root.id in matched_roots and root.year is None:
                root.year = year
                touched["years"] += 1
        parents = unique_by_name(
            list(
                await db.scalars(
                    select(StrategyL1Model)
                    .where(
                        StrategyL1Model.strategy_id.in_(matched_roots),
                        StrategyL1Model.is_deleted.is_(False),
                    )
                    .order_by(StrategyL1Model.id)
                    .with_for_update()
                )
            )
        )
        children = unique_by_name(
            list(
                await db.scalars(
                    select(StrategyL2Model)
                    .where(
                        StrategyL2Model.level1_id.in_([row.id for row in parents.values()]),
                        StrategyL2Model.is_deleted.is_(False),
                    )
                    .order_by(StrategyL2Model.id)
                    .with_for_update()
                )
            )
        )
        dept_rows = list(
            await db.scalars(
                select(DeptModel)
                .join(DeptProfileModel, DeptProfileModel.dept_id == DeptModel.id)
                .where(
                    DeptModel.is_deleted.is_(False),
                    DeptModel.status == 0,
                    DeptModel.parent_id.is_(None),
                )
            )
        )
        depts = unique_by_name(dept_rows)
        period = f"{year}年度"
        existing_tracking = set(
            (
                await db.execute(
                    select(
                        StrategyL1TrackingModel.strategy_l1_id,
                        StrategyL1TrackingModel.quarter,
                    ).where(StrategyL1TrackingModel.period == period)
                )
            ).tuples()
        )
        existing_relations = set(
            (
                await db.execute(
                    select(
                        StrategyL2DeptModel.strategy_l2_id,
                        StrategyL2DeptModel.relation,
                    ).distinct()
                )
            ).tuples()
        )

        for item in level1:
            parent = parents.get(key(item["一级策略"]))
            if parent is None:
                touched["unmatched_l1"] += 1
                continue
            if not parent.measurement_dimension and item.get("一级策略衡量维度"):
                parent.measurement_dimension = cell_text(item["一级策略衡量维度"])
                touched["dimensions"] += 1
            fields = (
                ("Q1完成情况描述", "一级策略当前进度评价", "一级策略目标状态评价"),
                ("Q2完成情况描述", "Q2一级策略当前进度评价", "Q2一级策略目标状态评价 副本"),
                ("Q3完成情况描述", "Q3-一级策略整体进度", "Q3-一级策略风险状态评价"),
                ("Q4完成情况描述", "Q4-一级策略整体进度", "Q4-一级策略风险状态评价"),
            )
            for number, (actual_key, grade_key, risk_key) in enumerate(fields, 1):
                quarter = f"q{number}"
                actual, grade, risk = (item.get(column) for column in (actual_key, grade_key, risk_key))
                if (parent.id, quarter) in existing_tracking or not any((actual, grade, risk)):
                    continue
                grade_code = GRADES.get(re.split(r"[（(]", str(grade), maxsplit=1)[0], "not_started")
                risk_code = RISKS.get(re.split(r"[（(]", str(risk), maxsplit=1)[0], "normal")
                db.add(
                    StrategyL1TrackingModel(
                        strategy_l1_id=parent.id,
                        period=period,
                        quarter=quarter,
                        quarterly_target=cell_text(item.get(f"一级策略Q{number}目标")),
                        quarterly_actual=cell_text(actual),
                        progress_grade=grade_code,
                        progress_percent=PROGRESS_GRADE_PERCENT[grade_code],
                        risk_status=risk_code,
                    )
                )
                existing_tracking.add((parent.id, quarter))
                touched["tracking"] += 1

        for item in level2:
            child = children.get(key(item["二级策略"]))
            parent = parents.get(key(item["一级策略映射"]))
            if child is None or parent is None or child.level1_id != parent.id:
                touched["unmatched_l2"] += 1
                continue
            for relation, field in (("host", "承接部门"), ("contract", "对应签订经营合约部门")):
                if (child.id, relation) in existing_relations:
                    continue
                names = {key(name) for name in re.split(r"[,，、\n]+", item.get(field) or "") if name.strip()}
                matched = set()
                for name in names:
                    dept_key = match_dept(name, depts)
                    if dept_key is None:
                        unmatched[name] += 1
                    else:
                        matched.add(dept_key)
                for name in sorted(matched):
                    db.add(StrategyL2DeptModel(strategy_l2_id=child.id, dept_id=depts[name].id, relation=relation))
                    touched[relation] += 1
        if apply:
            await db.commit()
        else:
            await db.rollback()
    return touched, unmatched


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workbook", type=Path)
    parser.add_argument("--year", type=int, required=True)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    touched, unmatched = asyncio.run(reconcile(args.workbook, args.year, args.apply))
    print(dict(touched))
    if unmatched:
        print(f"未匹配部门名（{sum(unmatched.values())} 处 / {len(unmatched)} 种）：")
        for name, count in unmatched.most_common():
            print(f"  {count:3d}  {name}")
