"""一次性导入：经营合约指标库 v5（Excel）→ 指标库。

导入口径（业务确认）：
- **整库替换**：v5 的 39 条成为唯一有效指标，其余旧指标逻辑删除（`is_deleted=True`）；
  名称命中的旧行**原地更新**，保留主键与 uuid，保证引用稳定。
- 指标编号直接落 Excel 编号（R01：B/F/T + 3 位流水），审批新增沿用同一规则
  （见 `perf/index/constants.py` 的 `INDEX_CODE_PREFIX`）。
- Excel 没有「指标分类」，按指标类型映射：业务→通用业务、财务→财务经营、团队→团队建设。
- 推荐应用组织为「通用」时只存文本、不写 `biz_index_library_dept`；具体部门写 M:N。
- 取数源与推荐应用组织里缺失的一级部门先补 `sys_dept` + `biz_dept_profile`（dept_type=一级部门）。
- 历史使用频次不落库：系统按已签约经营合约实时统计（`IndexLibraryService._usage_counts`）。
- 不生成 `biz_index_change` / `biz_index_library_version`：这是数据迁移，不是审批结果。
- 幂等：按 `code` 命中即更新，未命中按名称复用旧行；重复执行结果不变。

用法：
    cd backend && uv run python -m scripts.import_index_v5 --dry-run
    cd backend && uv run python -m scripts.import_index_v5 --apply
    # 目标库默认取 env/.env.dev；隔离库用 --target-url 或 PERFFAST_TARGET_URL 覆盖
"""

import argparse
import asyncio
import os
import re
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import openpyxl
from sqlalchemy import delete, func, select

from app.config.setting import settings
from app.core.database import async_db_session, create_async_engine_and_session
from app.modules.perf.index.constants import INDEX_CODE_PREFIX, INDEX_DEPTS_GENERAL
from app.modules.perf.index.model import IndexLibraryDeptModel, IndexLibraryModel
from app.modules.perf.org.model import DeptProfileModel
from app.modules.system.dept.model import DeptModel
from app.modules.system.menu.model import MenuModel  # noqa: F401  RoleModel 关系映射依赖
from app.modules.system.position.model import PositionModel  # noqa: F401  UserModel 关系映射依赖
from app.modules.system.role.model import RoleModel  # noqa: F401  DeptModel 关系映射依赖
from app.modules.system.user.model import UserModel  # noqa: F401  UserMixin 关系映射依赖

DEFAULT_FILE = Path(__file__).resolve().parents[2] / "docs" / "business" / "经营合约指标库 v5.xlsx"
SHEET = "指标库"
CODE_RE = re.compile(r"^[A-Z]\d{3}$")

# Excel 指标类型 → 库内指标分类（V5 无分类列，按类型归入既有 19 类中的 3 类）
TYPE_CATEGORY = {"业务指标": "通用业务", "财务指标": "财务经营", "团队管理指标": "团队建设"}
# Excel 指标属性 → 库内 3 类标准属性；空值（选填未填）与「待定」不落值
ATTRIBUTE_MAP = {"": None, "底限型": "底限型", "权重型": "权重指标", "红黑榜型": "红黑榜", "待定": None}
STATUS_MAP = {"生效": 0, "失效": 1}


@dataclass
class V5Row:
    """指标库 sheet 的一行（已校验、已归一）。"""

    code: str
    name: str
    definition: str
    index_type: str
    attribute: str | None
    depts: str
    source_dept: str
    status: int


def load_rows(path: Path) -> list[V5Row]:
    """读取并校验「指标库」sheet；任何一行不合法都整体失败，不做部分导入。"""
    if not path.is_file():
        raise SystemExit(f"文件不存在：{path}")
    sheet = openpyxl.load_workbook(path, data_only=True)[SHEET]
    rows: list[V5Row] = []
    errors: list[str] = []
    for line_no, raw in enumerate(sheet.iter_rows(min_row=2, values_only=True), start=2):
        if not any(value not in (None, "") for value in raw):
            continue
        code = str(raw[0] or "").strip()
        name = str(raw[1] or "").strip()
        definition = str(raw[2] or "").strip()
        index_type = str(raw[3] or "").strip()
        raw_attribute = str(raw[4] or "").strip()
        depts = str(raw[5] or "").strip() or INDEX_DEPTS_GENERAL
        source_dept = str(raw[6] or "").strip()
        status = str(raw[7] or "").strip()

        if index_type not in TYPE_CATEGORY:
            errors.append(f"第 {line_no} 行：指标类型无效 {index_type!r}，仅支持 {'/'.join(TYPE_CATEGORY)}")
            continue
        if not CODE_RE.match(code) or not code.startswith(INDEX_CODE_PREFIX[index_type]):
            errors.append(f"第 {line_no} 行：指标编号 {code!r} 不符合 R01（{INDEX_CODE_PREFIX[index_type]} + 3 位流水）")
            continue
        if not name or not definition:
            errors.append(f"第 {line_no} 行：指标名称/定义不能为空")
            continue
        if raw_attribute not in ATTRIBUTE_MAP:
            errors.append(f"第 {line_no} 行：指标属性无效 {raw_attribute!r}")
            continue
        if status not in STATUS_MAP:
            errors.append(f"第 {line_no} 行：指标状态无效 {status!r}")
            continue
        if not source_dept:
            errors.append(f"第 {line_no} 行：取数源不能为空")
            continue
        rows.append(
            V5Row(
                code=code,
                name=name,
                definition=definition,
                index_type=index_type,
                attribute=ATTRIBUTE_MAP[raw_attribute],
                depts=depts,
                source_dept=source_dept,
                status=STATUS_MAP[status],
            )
        )

    duplicate_codes = sorted(code for code, count in Counter(row.code for row in rows).items() if count > 1)
    duplicate_names = sorted(name for name, count in Counter(row.name for row in rows).items() if count > 1)
    if duplicate_codes:
        errors.append(f"指标编号重复：{duplicate_codes}")
    if duplicate_names:
        errors.append(f"指标名称重复：{duplicate_names}")
    if errors:
        raise SystemExit("Excel 校验失败：\n" + "\n".join(f"  - {error}" for error in errors))
    return rows


async def ensure_depts(session, names: list[str]) -> tuple[dict[str, int], list[str]]:
    """按名称解析考核部门，缺失的补 sys_dept + biz_dept_profile（一级部门）。"""
    existing = (await session.execute(select(DeptModel.id, DeptModel.name).where(DeptModel.name.in_(names), DeptModel.is_deleted.is_(False)))).all()
    mapping = {name: dept_id for dept_id, name in existing}
    created: list[str] = []
    for name in names:
        if name in mapping:
            continue
        dept = DeptModel(name=name, code=f"D-{uuid4()}", status=0, order=0, description="V5 指标库导入补充")
        session.add(dept)
        await session.flush()
        session.add(DeptProfileModel(dept_id=dept.id, dept_type="一级部门", system_name=None, head_name="", party_a_name=""))
        mapping[name] = dept.id
        created.append(name)
    return mapping, created


async def run(apply: bool, path: Path, target_url: str | None = None) -> int:
    rows = load_rows(path)
    engine, session_factory = create_async_engine_and_session(target_url) if target_url else (None, async_db_session)
    print(f"源文件：{path}")
    print(f"目标库：{target_url or f'{settings.DATABASE_TYPE} {settings.DATABASE_HOST}:{settings.DATABASE_PORT}/{settings.DATABASE_NAME}'}")
    print(f"模式：{'--apply（写库）' if apply else '--dry-run（只统计，不写库）'}")

    dept_names = sorted({row.depts for row in rows if row.depts != INDEX_DEPTS_GENERAL} | {row.source_dept for row in rows})
    async with session_factory() as session:
        dept_map, created_depts = await ensure_depts(session, dept_names)
        active = (await session.scalars(select(IndexLibraryModel).where(IndexLibraryModel.is_deleted.is_(False)))).all()
        by_code = {row.code: row for row in active if row.code}
        by_name = {row.name: row for row in active}
        kept: set[int] = set()
        created = updated = linked = 0
        now = datetime.now(UTC)

        for sort_order, row in enumerate(rows, start=1):
            values = {
                "code": row.code,
                "name": row.name,
                "index_type": row.index_type,
                "attribute": row.attribute,
                "category": TYPE_CATEGORY[row.index_type],
                "depts": row.depts,
                "depts_truncated": False,
                "source_dept_id": dept_map[row.source_dept],
                "definition": row.definition,
                "target_ref": None,
                "history": None,
                "status": row.status,
                "sort_order": sort_order,
            }
            target = by_code.get(row.code) or by_name.get(row.name)
            if target is None:
                target = IndexLibraryModel(**values)
                session.add(target)
                await session.flush()
                created += 1
            else:
                for field, value in values.items():
                    setattr(target, field, value)
                updated += 1
            kept.add(target.id)

            await session.execute(delete(IndexLibraryDeptModel).where(IndexLibraryDeptModel.index_id == target.id))
            if row.depts != INDEX_DEPTS_GENERAL:
                session.add(IndexLibraryDeptModel(index_id=target.id, dept_id=dept_map[row.depts]))
                linked += 1

        removed = 0
        for obj in active:
            if obj.id in kept:
                continue
            obj.is_deleted = True
            obj.deleted_time = now
            removed += 1

        if apply:
            await session.commit()
        else:
            await session.rollback()

    if engine is not None:
        await engine.dispose()

    type_counts = Counter(row.index_type for row in rows)
    general_count = sum(1 for row in rows if row.depts == INDEX_DEPTS_GENERAL)
    print(f"\n解析：{len(rows)} 条（{' / '.join(f'{name} {type_counts[name]}' for name in TYPE_CATEGORY)}）")
    print(f"部门：共 {len(dept_names)} 个，新建 {len(created_depts)} 个{('：' + '、'.join(created_depts)) if created_depts else ''}")
    print(f"指标库：新增 {created}，原地更新 {updated}，逻辑删除 {removed}")
    print(f"部门链接：写入 {linked} 条（推荐应用组织为「{INDEX_DEPTS_GENERAL}」的 {general_count} 条不写 M:N）")
    print("未落库列：历史使用频次（页面按已签约经营合约实时统计）")

    if not apply:
        print("\n校验：dry-run 未写库；去掉 --dry-run 并加 --apply 生效")
        return 0

    async with session_factory() as session:
        active_total = int((await session.scalar(select(func.count()).select_from(IndexLibraryModel).where(IndexLibraryModel.is_deleted.is_(False)))) or 0)
        no_code = int(
            (
                await session.scalar(
                    select(func.count()).select_from(IndexLibraryModel).where(IndexLibraryModel.is_deleted.is_(False), IndexLibraryModel.code.is_(None))
                )
            )
            or 0
        )
    ok = active_total == len(rows) and no_code == 0
    print(f"\n校验：库内有效指标 {active_total} 条（期望 {len(rows)}），编号为空 {no_code} 条 {'OK' if ok else 'FAIL'}")
    return 0 if ok else 1


def main() -> None:
    parser = argparse.ArgumentParser(description="V5 经营合约指标库导入（Excel → biz_index_library），默认 --dry-run")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="只统计不写库（默认）")
    mode.add_argument("--apply", action="store_true", help="写入目标库")
    parser.add_argument("--file", default=str(DEFAULT_FILE), help="Excel 路径")
    parser.add_argument(
        "--target-url",
        default=os.getenv("PERFFAST_TARGET_URL"),
        help="目标库 SQLAlchemy 异步连接串；缺省用 app.config.settings（env/.env.dev）",
    )
    args = parser.parse_args()
    raise SystemExit(asyncio.run(run(apply=args.apply, path=Path(args.file), target_url=args.target_url)))


if __name__ == "__main__":
    main()
