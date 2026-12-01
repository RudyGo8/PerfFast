"""P2 数据迁移：妙搭经营合约评价 → PerfFast。

迁移范围（源库镜像 `audit_miaoda_src` 只读，目标库由 `--target-url` 指定，默认读 env/.env.dev）：
1. `self_evaluations` → `biz_self_eval`（指标快照取自 `targets`，`uuid` 存旧自评 id 作迁移键）
2. `score_reviews`     → `biz_score_review`（`indicator_details` JSONB 规范化为 snake_case）
3. `cross_reviews`     → `biz_cross_review`（旧模板无法匹配部门时 `dept_id` 为空，保留名称快照）
4. `presentation_scores` → `biz_presentation_score`（源表 0 行，脚本支持有数据时迁移）
5. `perf_summary`      → `biz_perf_summary`（0-100 分与 1.0~1.15 系数分精度落库）

口径：
- `--include-demo` 才迁移方案 §7.8 点名的测试行（含「自动化测试提交 / E2E测试提交」文本、
  `special_note='测试校准E2E'`）；默认排除，生产库不得带测试数据。
- 以 `ModelMixin.uuid = 源主键` 为业务键 upsert，可重复执行；不删除业务侧后来新增的记录。
- 测试部门（名称含「测试」）默认跳过。

执行顺序：必须在 `etl_p1_org` 之后（P1 负责建出 26H1 当前周期；review 先跑会把 26H1 建成非当前周期）。

用法：
    cd backend && uv run python -m scripts.etl_p2_review --dry-run
    cd backend && uv run python -m scripts.etl_p2_review --apply
    # 目标库默认取 env/.env.dev；隔离库用 --target-url 或 PERFFAST_TARGET_URL 覆盖
"""

import argparse
import asyncio
import json
import os
import sys
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.core.database import async_db_session, create_async_engine_and_session
from app.modules.perf.period.model import PeriodModel
from app.modules.perf.review.model import (
    CrossReviewModel,
    PerfSummaryModel,
    PresentationScoreModel,
    ScoreReviewModel,
    SelfEvalModel,
)
from app.modules.perf.review.service import ALL_PROGRESS_GRADES, is_test_dept, score_to_grade
from app.modules.system.dept.model import DeptModel
from app.modules.system.menu.model import MenuModel  # noqa: F401  RoleModel 关系映射依赖
from app.modules.system.position.model import PositionModel  # noqa: F401  UserModel 关系映射依赖
from app.modules.system.role.model import RoleModel  # noqa: F401  DeptModel.roles 关系映射依赖
from app.modules.system.user.model import UserModel, UserRolesModel  # noqa: F401  UserModel 关系映射依赖

# 源库镜像由妙搭 JSONL 重建（29 张表），默认指向 audit_miaoda_src；可用 --source-url / MIAODA_SOURCE_URL 覆盖。
DEFAULT_SOURCE_URL = os.getenv(
    "MIAODA_SOURCE_URL",
    "postgresql+asyncpg://postgres:123456@127.0.0.1:5436/audit_miaoda_src",
)
ERROR_LOG = Path(__file__).resolve().with_name("etl_p2_review.errors.log")
DEMO_TEXTS = ("自动化测试提交", "E2E测试提交", "测试校准E2E")


@dataclass
class Stat:
    """单表计数：读取 = 新增 + 更新 + 跳过 + 异常。"""

    table: str
    read: int = 0
    new: int = 0
    updated: int = 0
    skipped: int = 0
    errors: int = 0
    messages: list[str] = field(default_factory=list)

    def line(self) -> str:
        return f"  {self.table:<24} 读取 {self.read:>4}   新增 {self.new:>4}   更新 {self.updated:>4}   跳过 {self.skipped:>4}   异常 {self.errors:>4}"


def to_decimal(value: Any, default: Decimal = Decimal("0")) -> Decimal:
    """源库 numeric 可能是字符串/None，统一转 Decimal。"""
    if value is None or value == "":
        return default
    try:
        return Decimal(str(value))
    except (ArithmeticError, ValueError):
        return default


def normalize_json(value: Any) -> Any:
    """asyncpg 的 JSONB 可能返回字符串，统一解析成 Python 对象。"""
    if isinstance(value, str):
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return None
    return value


def as_datetime(value: Any) -> datetime | None:
    """解析源库 timestamptz（datetime 或 ISO 字符串）。"""
    if isinstance(value, datetime):
        return value
    if isinstance(value, str) and value:
        try:
            return datetime.fromisoformat(value)
        except ValueError:
            return None
    return None


def is_demo_text(*values: Any) -> bool:
    """方案 §7.8：含点名测试文本的行默认不迁移。"""
    joined = " ".join(str(value) for value in values if value)
    return any(marker in joined for marker in DEMO_TEXTS)


def normalize_indicators(raw: Any) -> list[dict[str, str]]:
    """把旧 `indicator_details` 规范化为 snake_case 快照（分数仍存字符串，与源结构一致）。"""
    payload = normalize_json(raw)
    if not isinstance(payload, list):
        return []
    result: list[dict[str, str]] = []
    for item in payload:
        if not isinstance(item, dict):
            continue
        result.append(
            {
                "name": str(item.get("name") or ""),
                "type": str(item.get("type") or ""),
                "weight": str(item.get("weight") or "0"),
                "base_score": str(item.get("base_score", item.get("baseScore")) or "0"),
                "adjust_score": str(item.get("adjust_score", item.get("adjustScore")) or "0"),
                "adjust_reason": str(item.get("adjust_reason", item.get("adjustReason")) or ""),
            }
        )
    return result


def normalize_adjust(raw: Any) -> tuple[Decimal, str]:
    """旧 `{value, reason}` → (Decimal, reason)。"""
    payload = normalize_json(raw)
    if not isinstance(payload, dict):
        return Decimal("0"), ""
    return to_decimal(payload.get("value")), str(payload.get("reason") or "")


def normalize_dimensions(raw: Any) -> list[dict[str, str]]:
    """旧维度评分 → `{code, name, level}`。"""
    payload = normalize_json(raw)
    if not isinstance(payload, list):
        return []
    result: list[dict[str, str]] = []
    for item in payload:
        if not isinstance(item, dict):
            continue
        code = str(item.get("code") or item.get("dimensionId") or "")
        if not code:
            continue
        result.append(
            {
                "code": code,
                "name": str(item.get("name") or item.get("dimensionName") or code),
                "level": str(item.get("level") or item.get("grade") or "qualified"),
            }
        )
    return result


def normalize_judges(raw: Any) -> list[dict[str, Any]]:
    """旧评委打分 → snake_case。"""
    payload = normalize_json(raw)
    if not isinstance(payload, list):
        return []
    result: list[dict[str, Any]] = []
    for item in payload:
        if not isinstance(item, dict):
            continue
        result.append(
            {
                "judge_id": item.get("judge_id") or item.get("judgeId") or None,
                "judge_name": str(item.get("judge_name") or item.get("judgeName") or ""),
                "score1": str(item.get("score1") or "0"),
                "score2": str(item.get("score2") or "0"),
                "score3": str(item.get("score3") or "0"),
                "comment": str(item.get("comment") or ""),
            }
        )
    return result


async def fetch_rows(conn, sql: str) -> list[dict[str, Any]]:
    return [dict(row) for row in (await conn.execute(text(sql))).mappings()]


async def load_source(source_url: str) -> dict[str, list[dict[str, Any]]]:
    """只读源库评价域五表 + 指标/部门映射。"""
    engine = create_async_engine(source_url, pool_pre_ping=True)
    try:
        async with engine.connect() as conn:
            return {
                "org_departments": await fetch_rows(conn, "SELECT id::text AS id, dept_name, status FROM org_departments"),
                "targets": await fetch_rows(
                    conn,
                    "SELECT id::text AS id, index_name, index_category, index_type, target_value, weight, sort_order FROM targets",
                ),
                "self_evaluations": await fetch_rows(
                    conn,
                    """
                    SELECT id::text AS id, target_id::text AS target_id, dept_id::text AS dept_id, period,
                           evaluation_type, self_score, self_evaluation, supporting_materials, status,
                           submitted_at, next_plan, _created_at, _updated_at
                    FROM self_evaluations ORDER BY _created_at, id
                    """,
                ),
                "score_reviews": await fetch_rows(
                    conn,
                    """
                    SELECT id::text AS id, self_evaluation_id::text AS self_evaluation_id, dept_id::text AS dept_id,
                           period, emt_score, emt_comment, emt_reviewer_open_id, emt_reviewed_at,
                           coo_score, coo_comment, coo_reviewer_open_id, coo_reviewed_at,
                           final_score, adjustment_reason, status, review_stage,
                           emt_adjust, team_adjust, ai_adjust, ceo_adjust, indicator_details,
                           _created_at, _updated_at
                    FROM score_reviews ORDER BY _created_at, id
                    """,
                ),
                "cross_reviews": await fetch_rows(
                    conn,
                    """
                    SELECT id::text AS id, period, template_id, template_name, reviewer_open_id, reviewer_name,
                           dimension_scores, comment, _created_at, _updated_at
                    FROM cross_reviews ORDER BY _created_at, id
                    """,
                ),
                "presentation_scores": await fetch_rows(
                    conn,
                    """
                    SELECT id::text AS id, period, dept_id::text AS dept_id, dept_name, presenter_open_id,
                           presenter_name, org_type, judge_scores, goal_trimmed_score, team_trimmed_score,
                           ai_trimmed_score, final_score, overall_comment, status, _created_at, _updated_at
                    FROM presentation_scores ORDER BY _created_at, id
                    """,
                ),
                "perf_summary": await fetch_rows(
                    conn,
                    """
                    SELECT id::text AS id, period, dept_id::text AS dept_id, dept_name, head_open_id, head_name,
                           org_type, contract_final_score, goal_score, team_score, ai_score, comprehensive_score,
                           performance_leveling, accelerated_score, emt_adjust, team_adjust, ai_adjust,
                           coo_capped_score, ceo_adjust, final_score, pbc_grade, rank,
                           adjustment_records, special_note, status, _created_at, _updated_at
                    FROM perf_summary ORDER BY dept_name, id
                    """,
                ),
            }
    finally:
        await engine.dispose()


async def load_target_maps(session: AsyncSession) -> dict[str, Any]:
    """目标库映射：部门名/周期编码/用户名，以及已有自评的 uuid→id。"""
    depts = {
        dept.name: dept
        for dept in (await session.execute(select(DeptModel).where(DeptModel.is_deleted.is_(False)))).scalars().all()
    }
    periods = {
        period.period_code: period
        for period in (await session.execute(select(PeriodModel).where(PeriodModel.is_deleted.is_(False)))).scalars().all()
    }
    users = {
        user.username: user
        for user in (await session.execute(select(UserModel).where(UserModel.is_deleted.is_(False)))).scalars().all()
    }
    self_evals = {
        row.uuid: row
        for row in (await session.execute(select(SelfEvalModel).where(SelfEvalModel.is_deleted.is_(False)))).scalars().all()
    }
    return {"depts": depts, "periods": periods, "users": users, "self_evals": self_evals}


async def ensure_period_ready(session: AsyncSession, apply: bool) -> None:
    """执行顺序防呆：评价迁移必须晚于 P1，否则 26H1 会以 is_current=False 落库。"""
    has_current = bool(
        await session.scalar(
            select(func.count())
            .select_from(PeriodModel)
            .where(PeriodModel.is_current.is_(True), PeriodModel.is_deleted.is_(False))
        )
        or 0
    )
    if has_current:
        return
    message = "目标库没有当前考核周期（is_current=true）：请先执行 scripts.etl_p1_org --apply 生成 biz_period，再跑评价迁移"
    if apply:
        raise SystemExit(message)
    print(f"  ! {message}（dry-run 继续，未写库）")


async def ensure_periods(session: AsyncSession, source: dict[str, list[dict]], maps: dict[str, Any], apply: bool) -> int:
    """补齐源数据用到但目标库缺失的周期（如互评的 `2026年度`）。"""
    codes: list[str] = []
    for key in ("self_evaluations", "score_reviews", "cross_reviews", "presentation_scores", "perf_summary"):
        codes.extend(str(row.get("period") or "") for row in source[key])
    created = 0
    for code in dict.fromkeys(code for code in codes if code):
        if code in maps["periods"]:
            continue
        period = PeriodModel(period_code=code, name=code, is_current=False, status=1)
        if apply:
            session.add(period)
            await session.flush()
        maps["periods"][code] = period
        created += 1
    return created


def count_source(source: dict[str, list[dict]], include_demo: bool) -> dict[str, int]:
    """按与迁移相同的排除规则计算期望行数。"""
    def keep_demo(*values: Any) -> bool:
        return include_demo or not is_demo_text(*values)

    dept_names = {row["id"]: row["dept_name"] for row in source["org_departments"]}
    return {
        "biz_self_eval": sum(
            1
            for row in source["self_evaluations"]
            if keep_demo(row.get("self_evaluation"), row.get("next_plan"))
            and not is_test_dept(dept_names.get(row.get("dept_id")))
        ),
        "biz_score_review": sum(
            1
            for row in source["score_reviews"]
            if keep_demo(row.get("emt_comment"), row.get("coo_comment"), row.get("adjustment_reason"))
            and not is_test_dept(dept_names.get(row.get("dept_id")))
        ),
        "biz_cross_review": sum(
            1
            for row in source["cross_reviews"]
            if keep_demo(row.get("comment"), row.get("template_name"), row.get("reviewer_name"))
        ),
        "biz_presentation_score": sum(
            1
            for row in source["presentation_scores"]
            if keep_demo(row.get("overall_comment"))
            and not is_test_dept(dept_names.get(row.get("dept_id")))
        ),
        "biz_perf_summary": sum(
            1
            for row in source["perf_summary"]
            if keep_demo(row.get("special_note"), row.get("dept_name"))
            and not is_test_dept(row.get("dept_name"))
        ),
    }


async def migrate_self_evaluations(
    session: AsyncSession, source: dict[str, list[dict]], maps: dict[str, Any], apply: bool, stat: Stat, include_demo: bool
) -> None:
    """自评：指标快照从 `targets` 取，按 uuid upsert。"""
    dept_names = {row["id"]: row["dept_name"] for row in source["org_departments"]}
    targets = {row["id"]: row for row in source["targets"]}
    for row in source["self_evaluations"]:
        stat.read += 1
        dept_name = dept_names.get(row.get("dept_id"))
        dept = maps["depts"].get(dept_name or "")
        period = maps["periods"].get(str(row.get("period") or ""))
        target = targets.get(row.get("target_id") or "")
        if is_test_dept(dept_name):
            stat.skipped += 1
            continue
        if not include_demo and is_demo_text(row.get("self_evaluation"), row.get("next_plan")):
            stat.skipped += 1
            continue
        if dept is None or period is None or target is None:
            stat.errors += 1
            stat.messages.append(f"自评 {row['id']}：部门/周期/指标缺失（dept={dept_name}, period={row.get('period')}, target={row.get('target_id')}）")
            continue
        grade = str(row.get("evaluation_type") or "")
        if grade not in ALL_PROGRESS_GRADES:
            grade = score_to_grade(row.get("self_score"))
        values = {
            "period_id": period.id,
            "dept_id": dept.id,
            "dept_name": dept.name,
            "index_name": str(target.get("index_name") or ""),
            "index_category": str(target.get("index_category") or target.get("index_type") or ""),
            "annual_target": str(target.get("target_value") or ""),
            "weight": to_decimal(target.get("weight")),
            "sort_order": int(target.get("sort_order") or 0),
            "progress_grade": grade,
            "self_score": to_decimal(row.get("self_score")),
            "completion_description": str(row.get("self_evaluation") or ""),
            "supporting_materials": str(row.get("supporting_materials") or ""),
            "next_quarter_plan": str(row.get("next_plan") or ""),
            "status": str(row.get("status") or "draft"),
            "submitted_at": as_datetime(row.get("submitted_at")),
            "legacy_target_uuid": row.get("target_id"),
        }
        existing = maps["self_evals"].get(row["id"])
        if existing is None:
            obj = SelfEvalModel(uuid=row["id"], created_time=as_datetime(row.get("_created_at")) or datetime.now(UTC), **values)
            if apply:
                session.add(obj)
                await session.flush()
                maps["self_evals"][row["id"]] = obj
            stat.new += 1
        else:
            for field, value in values.items():
                setattr(existing, field, value)
            existing.updated_time = as_datetime(row.get("_updated_at")) or datetime.now(UTC)
            stat.updated += 1


async def migrate_score_reviews(
    session: AsyncSession, source: dict[str, list[dict]], maps: dict[str, Any], apply: bool, stat: Stat, include_demo: bool
) -> None:
    """得分评审：按 uuid upsert，自评关联通过旧自评 uuid 解析。"""
    dept_names = {row["id"]: row["dept_name"] for row in source["org_departments"]}
    for row in source["score_reviews"]:
        stat.read += 1
        dept_name = dept_names.get(row.get("dept_id"))
        dept = maps["depts"].get(dept_name or "")
        period = maps["periods"].get(str(row.get("period") or ""))
        if is_test_dept(dept_name) or dept is None or period is None:
            stat.errors += 1
            stat.messages.append(f"得分评审 {row['id']}：部门/周期缺失（dept={dept_name}, period={row.get('period')}）")
            continue
        if not include_demo and is_demo_text(row.get("emt_comment"), row.get("coo_comment"), row.get("adjustment_reason")):
            stat.skipped += 1
            continue
        emt_value, emt_reason = normalize_adjust(row.get("emt_adjust"))
        team_value, team_reason = normalize_adjust(row.get("team_adjust"))
        ai_value, ai_reason = normalize_adjust(row.get("ai_adjust"))
        ceo_value, ceo_reason = normalize_adjust(row.get("ceo_adjust"))
        indicators = normalize_indicators(row.get("indicator_details"))
        # 源库 final_score 与其 indicator_details 口径不一致（示例 72 vs (65×40+40×30)/100=38），
        # 按方案 §9.4 的 calculateWeightedScore 重算，保证列表/详情/汇总三处一致。
        total_weight = sum(Decimal(item["weight"]) for item in indicators)
        weighted = (
            sum((Decimal(item["base_score"]) + Decimal(item["adjust_score"])) * Decimal(item["weight"]) for item in indicators) / Decimal("100")
            if total_weight != 0
            else Decimal("0")
        )
        final_score = weighted + emt_value + team_value + ai_value + ceo_value if indicators else to_decimal(row.get("final_score"))
        emt_reviewer = maps["users"].get(str(row.get("emt_reviewer_open_id") or ""))
        coo_reviewer = maps["users"].get(str(row.get("coo_reviewer_open_id") or ""))
        self_eval = maps["self_evals"].get(str(row.get("self_evaluation_id") or ""))
        values = {
            "self_eval_id": self_eval.id if self_eval else None,
            "period_id": period.id,
            "dept_id": dept.id,
            "dept_name": dept.name,
            "emt_score": to_decimal(row.get("emt_score")) if row.get("emt_score") is not None else None,
            "emt_comment": row.get("emt_comment"),
            "emt_reviewer_id": emt_reviewer.id if emt_reviewer else None,
            "emt_reviewed_at": as_datetime(row.get("emt_reviewed_at")),
            "coo_score": to_decimal(row.get("coo_score")) if row.get("coo_score") is not None else None,
            "coo_comment": row.get("coo_comment"),
            "coo_reviewer_id": coo_reviewer.id if coo_reviewer else None,
            "coo_reviewed_at": as_datetime(row.get("coo_reviewed_at")),
            "final_score": final_score,
            "adjustment_reason": row.get("adjustment_reason"),
            "status": str(row.get("status") or "pending_emt"),
            "review_stage": str(row.get("review_stage") or "emt"),
            "emt_adjust_value": emt_value,
            "emt_adjust_reason": emt_reason,
            "team_adjust_value": team_value,
            "team_adjust_reason": team_reason,
            "ai_adjust_value": ai_value,
            "ai_adjust_reason": ai_reason,
            "ceo_adjust_value": ceo_value,
            "ceo_adjust_reason": ceo_reason,
            "indicator_details": indicators,
        }
        existing = (await session.execute(select(ScoreReviewModel).where(ScoreReviewModel.uuid == row["id"]))).scalars().first() if apply else None
        if existing is None:
            if apply:
                session.add(ScoreReviewModel(uuid=row["id"], created_time=as_datetime(row.get("_created_at")) or datetime.now(UTC), **values))
                await session.flush()
            stat.new += 1
        else:
            for field, value in values.items():
                setattr(existing, field, value)
            existing.updated_time = as_datetime(row.get("_updated_at")) or datetime.now(UTC)
            stat.updated += 1


async def migrate_cross_reviews(
    session: AsyncSession, source: dict[str, list[dict]], maps: dict[str, Any], apply: bool, stat: Stat, include_demo: bool
) -> None:
    """互评：模板名能匹配考核部门则写 dept_id，否则保留名称快照。"""
    for row in source["cross_reviews"]:
        stat.read += 1
        if not include_demo and is_demo_text(row.get("comment"), row.get("template_name"), row.get("reviewer_name")):
            stat.skipped += 1
            continue
        period = maps["periods"].get(str(row.get("period") or ""))
        if period is None:
            stat.errors += 1
            stat.messages.append(f"互评 {row['id']}：周期缺失（period={row.get('period')}）")
            continue
        dept = maps["depts"].get(str(row.get("template_name") or ""))
        reviewer = maps["users"].get(str(row.get("reviewer_open_id") or ""))
        values = {
            "period_id": period.id,
            "dept_id": dept.id if dept else None,
            "dept_name": str(row.get("template_name") or (dept.name if dept else "")),
            "template_name": row.get("template_name"),
            "reviewer_id": reviewer.id if reviewer else None,
            "reviewer_name": str(row.get("reviewer_name") or ""),
            "dimension_scores": normalize_dimensions(row.get("dimension_scores")),
            "comment": row.get("comment"),
        }
        existing = (await session.execute(select(CrossReviewModel).where(CrossReviewModel.uuid == row["id"]))).scalars().first() if apply else None
        if existing is None:
            if apply:
                session.add(CrossReviewModel(uuid=row["id"], created_time=as_datetime(row.get("_created_at")) or datetime.now(UTC), **values))
                await session.flush()
            stat.new += 1
        else:
            for field, value in values.items():
                setattr(existing, field, value)
            existing.updated_time = as_datetime(row.get("_updated_at")) or datetime.now(UTC)
            stat.updated += 1


async def migrate_presentation_scores(
    session: AsyncSession, source: dict[str, list[dict]], maps: dict[str, Any], apply: bool, stat: Stat, include_demo: bool
) -> None:
    """述职打分：源表当前 0 行，有数据时按 uuid upsert。"""
    dept_names = {row["id"]: row["dept_name"] for row in source["org_departments"]}
    for row in source["presentation_scores"]:
        stat.read += 1
        dept_name = dept_names.get(row.get("dept_id")) or row.get("dept_name")
        dept = maps["depts"].get(dept_name or "")
        period = maps["periods"].get(str(row.get("period") or ""))
        if is_test_dept(dept_name) or dept is None or period is None:
            stat.errors += 1
            stat.messages.append(f"述职打分 {row['id']}：部门/周期缺失（dept={dept_name}, period={row.get('period')}）")
            continue
        if not include_demo and is_demo_text(row.get("overall_comment")):
            stat.skipped += 1
            continue
        presenter = maps["users"].get(str(row.get("presenter_open_id") or ""))
        values = {
            "period_id": period.id,
            "dept_id": dept.id,
            "dept_name": dept.name,
            "presenter_id": presenter.id if presenter else None,
            "presenter_name": str(row.get("presenter_name") or ""),
            "org_type": str(row.get("org_type") or ""),
            "judge_scores": normalize_judges(row.get("judge_scores")),
            "goal_trimmed_score": to_decimal(row.get("goal_trimmed_score")),
            "team_trimmed_score": to_decimal(row.get("team_trimmed_score")),
            "ai_trimmed_score": to_decimal(row.get("ai_trimmed_score")),
            "final_score": to_decimal(row.get("final_score")),
            "overall_comment": row.get("overall_comment"),
            "status": str(row.get("status") or "draft"),
        }
        existing = (await session.execute(select(PresentationScoreModel).where(PresentationScoreModel.uuid == row["id"]))).scalars().first() if apply else None
        if existing is None:
            if apply:
                session.add(PresentationScoreModel(uuid=row["id"], created_time=as_datetime(row.get("_created_at")) or datetime.now(UTC), **values))
                await session.flush()
            stat.new += 1
        else:
            for field, value in values.items():
                setattr(existing, field, value)
            existing.updated_time = as_datetime(row.get("_updated_at")) or datetime.now(UTC)
            stat.updated += 1


async def migrate_perf_summary(
    session: AsyncSession, source: dict[str, list[dict]], maps: dict[str, Any], apply: bool, stat: Stat, include_demo: bool
) -> None:
    """绩效汇总：保留源快照；rank/PBC 由服务层重算。"""
    dept_names = {row["id"]: row["dept_name"] for row in source["org_departments"]}
    for row in source["perf_summary"]:
        stat.read += 1
        dept_name = dept_names.get(row.get("dept_id")) or row.get("dept_name")
        dept = maps["depts"].get(dept_name or "")
        period = maps["periods"].get(str(row.get("period") or ""))
        if is_test_dept(dept_name):
            stat.skipped += 1
            continue
        if not include_demo and is_demo_text(row.get("special_note"), row.get("dept_name")):
            stat.skipped += 1
            continue
        if dept is None or period is None:
            stat.errors += 1
            stat.messages.append(f"绩效汇总 {row['id']}：部门/周期缺失（dept={dept_name}, period={row.get('period')}）")
            continue
        head = maps["users"].get(str(row.get("head_open_id") or ""))
        values = {
            "period_id": period.id,
            "dept_id": dept.id,
            "dept_name": dept.name,
            "head_id": head.id if head else None,
            "head_name": str(row.get("head_name") or ""),
            "org_type": str(row.get("org_type") or ""),
            "contract_final_score": to_decimal(row.get("contract_final_score")),
            "goal_score": to_decimal(row.get("goal_score")),
            "team_score": to_decimal(row.get("team_score")),
            "ai_score": to_decimal(row.get("ai_score")),
            "comprehensive_score": to_decimal(row.get("comprehensive_score")),
            "performance_leveling": to_decimal(row.get("performance_leveling"), Decimal("1")),
            "accelerated_score": to_decimal(row.get("accelerated_score")),
            "emt_adjust": to_decimal(row.get("emt_adjust")),
            "team_adjust": to_decimal(row.get("team_adjust")),
            "ai_adjust": to_decimal(row.get("ai_adjust")),
            "coo_capped_score": to_decimal(row.get("coo_capped_score")),
            "ceo_adjust": to_decimal(row.get("ceo_adjust")),
            "final_score": to_decimal(row.get("final_score")),
            "pbc_grade": row.get("pbc_grade"),
            "rank": int(row["rank"]) if row.get("rank") is not None else None,
            "adjustment_records": normalize_json(row.get("adjustment_records")),
            "special_note": row.get("special_note"),
            "status": str(row.get("status") or "calculating"),
        }
        existing = (await session.execute(select(PerfSummaryModel).where(PerfSummaryModel.uuid == row["id"]))).scalars().first() if apply else None
        if existing is None:
            if apply:
                session.add(PerfSummaryModel(uuid=row["id"], created_time=as_datetime(row.get("_created_at")) or datetime.now(UTC), **values))
                await session.flush()
            stat.new += 1
        else:
            for field, value in values.items():
                setattr(existing, field, value)
            existing.updated_time = as_datetime(row.get("_updated_at")) or datetime.now(UTC)
            stat.updated += 1


async def verify(session: AsyncSession, expected: dict[str, int], include_demo: bool) -> bool:
    """核对目标库行数 = 迁移应达到的基线。"""
    models = {
        "biz_self_eval": SelfEvalModel,
        "biz_score_review": ScoreReviewModel,
        "biz_cross_review": CrossReviewModel,
        "biz_presentation_score": PresentationScoreModel,
        "biz_perf_summary": PerfSummaryModel,
    }
    print("\n行数核对（源表按 §7.8 排除规则后的期望值 vs 目标库实际值）")
    ok = True
    for table, model in models.items():
        actual = int(await session.scalar(select(func.count()).select_from(model).where(model.is_deleted.is_(False))) or 0)
        target = expected[table]
        # 目标库可能已有应用内新增行，只要求不少于迁移基线
        passed = actual >= target
        ok = ok and passed
        print(f"  {table:<24} 期望 >= {target:>3}   实际 {actual:>3}   {'OK' if passed else 'FAIL'}")
    print(f"  （{'含' if include_demo else '不含'}测试行；源表基准 2/1/2/0/30）")
    return ok


async def run(source_url: str, apply: bool, include_demo: bool, target_url: str | None = None) -> int:
    target_engine, target_session = create_async_engine_and_session(target_url) if target_url else (None, async_db_session)
    print(f"源库：{source_url}")
    print(f"目标库：{target_url or 'app.config.settings（env/.env.dev）'}")
    print(f"模式：{'--apply（写库）' if apply else '--dry-run（只统计，不写库）'}；{'包含' if include_demo else '排除'}测试行")
    source = await load_source(source_url)
    expected = count_source(source, include_demo)
    stats = {
        "biz_self_eval": Stat("biz_self_eval"),
        "biz_score_review": Stat("biz_score_review"),
        "biz_cross_review": Stat("biz_cross_review"),
        "biz_presentation_score": Stat("biz_presentation_score"),
        "biz_perf_summary": Stat("biz_perf_summary"),
    }

    async with target_session() as session:
        await ensure_period_ready(session, apply)
        maps = await load_target_maps(session)
        created_periods = await ensure_periods(session, source, maps, apply)
        await migrate_self_evaluations(session, source, maps, apply, stats["biz_self_eval"], include_demo)
        await migrate_score_reviews(session, source, maps, apply, stats["biz_score_review"], include_demo)
        await migrate_cross_reviews(session, source, maps, apply, stats["biz_cross_review"], include_demo)
        await migrate_presentation_scores(session, source, maps, apply, stats["biz_presentation_score"], include_demo)
        await migrate_perf_summary(session, source, maps, apply, stats["biz_perf_summary"], include_demo)

        if apply:
            await session.commit()
        else:
            await session.rollback()

        print(f"\n补齐周期 {created_periods} 个")
        print("表计数（读取 = 新增 + 更新 + 跳过 + 异常）")
        for stat in stats.values():
            print(stat.line())

        errors = [message for stat in stats.values() for message in stat.messages]
        if errors:
            ERROR_LOG.write_text("\n".join(errors) + "\n", encoding="utf-8")
            print(f"\n异常 {len(errors)} 条（明细见 {ERROR_LOG}）")
            for message in errors:
                print(f"  - {message}")
        else:
            ERROR_LOG.unlink(missing_ok=True)
            print("\n异常明细：无")

        if errors:
            exit_code = 1
        elif apply:
            ok = await verify(session, expected, include_demo)
            exit_code = 0 if ok else 1
        else:
            print("\n(dry-run 未写库，跳过目标库行数核对)")
            exit_code = 0

    if target_engine is not None:
        await target_engine.dispose()
    return exit_code


def main() -> None:
    parser = argparse.ArgumentParser(description="妙搭经营合约评价 → PerfFast P2 数据迁移")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="只统计不写库（默认）")
    mode.add_argument("--apply", action="store_true", help="写目标库；幂等，可重复执行")
    parser.add_argument("--include-demo", action="store_true", help="连同方案 §7.8 点名的测试行一起迁移（仅测试库）")
    parser.add_argument("--source-url", default=DEFAULT_SOURCE_URL, help="源库 SQLAlchemy 异步连接串（只读）")
    parser.add_argument(
        "--target-url",
        default=os.getenv("PERFFAST_TARGET_URL"),
        help="目标库 SQLAlchemy 异步连接串；缺省用 app.config.settings（env/.env.dev）",
    )
    args = parser.parse_args()
    sys.exit(
        asyncio.run(
            run(source_url=args.source_url, apply=args.apply, include_demo=args.include_demo, target_url=args.target_url)
        )
    )


if __name__ == "__main__":
    main()
