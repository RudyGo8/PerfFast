import asyncio
import json

from sqlalchemy import inspect, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import EnvironmentEnum
from app.config.path_conf import ALEMBIC_VERSION_DIR, BASE_DIR, SCRIPT_DIR, STATIC_DIR
from app.config.setting import settings
from app.core.base_model import MappedBase
from app.core.database import async_db_session, async_engine, create_tables
from app.core.logger import logger
from app.modules.system.dept.model import DeptModel
from app.modules.system.dict.model import DictDataModel, DictTypeModel
from app.modules.system.menu.model import MenuModel
from app.modules.system.params.model import ParamsModel
from app.modules.system.role.model import RoleMenusModel, RoleModel
from app.modules.system.user.model import UserModel, UserRolesModel
from app.modules.system.versions.model import VersionModel
from app.modules.task.cronjob.node.model import NodeModel
from app.modules.task.storage.node.model import StorageNodeModel
from app.utils.import_util import ImportUtil
from scripts.import_index_v5 import seed_published_v5

# 导入全部模型：与 alembic env.py 保持一致，确保全局 MapperRegistry 的 FK 引用可完整解析
ImportUtil.find_models(MappedBase)


class InitializeData:
    """初始化数据库和基础数据"""

    # 按依赖关系排序：先基础表，再关联表
    prepare_init_models: list[type] = [
        MenuModel,
        DeptModel,
        ParamsModel,
        RoleModel,
        RoleMenusModel,
        DictTypeModel,
        DictDataModel,
        UserModel,
        UserRolesModel,
        VersionModel,
        NodeModel,
        StorageNodeModel,
    ]

    # 树形模型：JSON 含嵌套 children，需递归创建对象
    _RECURSIVE_TABLES: set[str] = {"sys_menu", "sys_dept"}

    # 种子表的稳定业务键：存量库按这些键逐条补齐缺失记录，已有记录一律不覆盖
    # （保留管理员改过的名称/排序/授权，也不会重置已存在账号的密码）
    _SEED_KEYS: dict[str, tuple[str, ...]] = {
        "sys_role": ("code",),
        "sys_dict_type": ("dict_type",),
        "sys_param": ("config_key",),
        "sys_user": ("username",),
        "sys_user_roles": ("user_id", "role_id"),
        "sys_version": ("version",),
        "task_cornjob_node": ("code",),
        "task_storage_node": ("name",),
    }

    # 历史库里的旧角色编码：与种子角色等价，原地改名以保留角色 ID、授权与用户绑定
    _LEGACY_ROLE_CODES: dict[str, str] = {"FZBJZ": "editor"}

    async def init_db(self) -> None:
        """应用数据库迁移并导入种子数据（迁移成功即证明连接正常，失败时异常上抛）"""
        await self.__apply_migrations()

        await self.sync_seed_data()

        # 内置本地存储源的根目录（种子节点 host 指向 static/upload），保证开箱可浏览
        (STATIC_DIR / "upload").mkdir(parents=True, exist_ok=True)

    async def sync_seed_data(self) -> None:
        """按业务键增量补齐种子数据（不应用迁移，可单独对存量库执行）。"""
        async with async_db_session() as session, session.begin():
            await self.__init_data(session)
            await session.run_sync(seed_published_v5)

    @staticmethod
    async def __ensure_pgvector() -> None:
        """显式启用 pgvector 扩展（仅 postgres + VECTOR_STORE_ENABLE）。

        未开启向量检索时完全不触碰数据库，保证普通项目不需要预装 pgvector。
        """
        if settings.DATABASE_TYPE != "postgres" or not settings.VECTOR_STORE_ENABLE:
            return
        async with async_engine.begin() as conn:
            await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
            ext_version = (
                await conn.execute(text("SELECT extversion FROM pg_extension WHERE extname = 'vector'"))
            ).scalar()
        logger.info(f"✅ pgvector 扩展就绪（版本 {ext_version}）")

    @staticmethod
    async def __apply_migrations() -> None:
        """将数据库 schema 带到模型定义的最新的版本（开源项目要求任意方言开箱即用）。"""
        await InitializeData.__ensure_pgvector()

        from alembic import command
        from alembic.config import Config

        alembic_cfg = Config(str(BASE_DIR / "alembic.ini"))

        # 以 sys_menu 作为空库哨兵（按依赖排序最先建表），它不存在即视为全新空库
        async with async_engine.connect() as conn:
            has_sentinel = await conn.run_sync(lambda sync_conn: inspect(sync_conn).has_table(MenuModel.__tablename__))
        empty_db = not has_sentinel

        if empty_db:
            await create_tables()
            if any(p.name != "__init__.py" for p in ALEMBIC_VERSION_DIR.glob("*.py")):
                # 仓库已有迁移历史：标记为 head，保证后续增量迁移能对自举库正确应用
                await asyncio.to_thread(command.stamp, alembic_cfg, "head")
                logger.info("✅ 空库：已按模型创建全表结构，并标记迁移历史为 head")
            else:
                logger.info("✅ 空库：已按模型创建全表结构（仓库暂无迁移历史，跳过 stamp）")
        else:
            # 先把数据库带到最新版本，否则 autogenerate 会因
            # "Target database is not up to date" 无法对比模型与库结构
            await InitializeData.__align_alembic_version(alembic_cfg)
            await asyncio.to_thread(command.upgrade, alembic_cfg, "head")
            logger.info("✅ 数据库迁移已应用（alembic upgrade head）")

        # dev 环境：模型有变更时自动生成迁移文件（无变更时 env.py 的 process_revision_directives 会拦截，不产出文件）
        # 测试进程禁止写迁移：用例会用克隆库/临时库，库结构漂移不应落成仓库文件
        if settings.ENVIRONMENT == EnvironmentEnum.DEV and not InitializeData.__is_test_process():
            autogen = await asyncio.to_thread(InitializeData.__autogen_migration, alembic_cfg)
            if autogen:
                # 生成了新的迁移文件，应用之
                await asyncio.to_thread(command.upgrade, alembic_cfg, "head")
                logger.info("✅ dev 自动生成的迁移已应用（检测到模型变更）")
            elif autogen is False:
                # 仅"无模型变更"才打此日志；失败/拦截（None）已由 warning/error 说明，不再输出易误导的 info
                logger.info("✅ dev 环境自动迁移检查完成（模型无变更）")

    @staticmethod
    def is_destructive_migration(content: str) -> bool:
        """upgrade 段是否包含破坏性 DROP。

        必须覆盖 batch_alter_table 里的 batch_op.drop_*：库结构漂移（并行分支的迁移）
        时会生成「反向删除」迁移，漏判会把共享库的结构差异直接落成文件并执行。
        downgrade 中的 DROP 是正常回滚逻辑，不参与判定。
        """
        import re

        dangerous = re.compile(r"""^\s*(?:batch_)?op\.drop_\w+\(|op\.execute\(["'].*\bDROP\b""", re.MULTILINE)
        upgrade_part = content.split("def upgrade", 1)[-1].split("def downgrade", 1)[0]
        return bool(dangerous.search(upgrade_part))

    @staticmethod
    def migration_version_state(current: set[str], known: set[str]) -> str:
        """库内 alembic 版本记录相对当前代码库的状态。

        - "ok"：全部可解析（含空记录但仓库无迁移历史的情况由调用方自行判断）
        - "unknown_revision"：存在当前 checkout 解析不了的版本（切分支/并行分支迁移）
        - "empty"：记录为空（dump 恢复或旧逻辑删除）
        """
        if not current:
            return "empty"
        return "unknown_revision" if current - known else "ok"

    @staticmethod
    def __is_test_process() -> bool:
        """当前进程是否为 pytest 用例（含 TestClient 启动的服务生命周期）。"""
        import os
        import sys

        return "pytest" in sys.modules or "PYTEST_CURRENT_TEST" in os.environ

    @staticmethod
    async def __align_alembic_version(alembic_cfg) -> None:
        """校正库内迁移版本记录，避免存量库被当作空库重放基线建表语句。

        `alembic_version` 会出现两类异常记录：
        - 版本号在仓库里找不到（切分支后脚本不在当前 checkout，或 dev 自动生成
          但未提交、随后被清理的迁移）；
        - 记录为空（从 dump 恢复的库，或旧逻辑直接删掉了唯一记录）。
        两类都不能直接 `upgrade`：Alembic 会从基线迁移开始重放全部 DDL，在存量库上
        报 DuplicateTableError。这里先按实际库结构判定，再决定是否校正版本记录：

        - 结构与模型一致（注释差异不算）：说明缺失脚本对应的 DDL 已全部落地，
          把版本记录校正到当前 head，并输出告警与判定依据；
        - 结构有差异：中止启动，提示恢复缺失脚本或人工核对，绝不静默改写版本记录。
        """
        from alembic import command
        from alembic.script import ScriptDirectory
        from sqlalchemy import text

        script = ScriptDirectory.from_config(alembic_cfg)
        known = {revision.revision for revision in script.walk_revisions()}
        async with async_engine.connect() as conn:
            has_version_table = await conn.run_sync(lambda sync_conn: inspect(sync_conn).has_table("alembic_version"))
            current = (
                {row[0] for row in await conn.execute(text("select version_num from alembic_version"))}
                if has_version_table
                else set()
            )
        stale = current - known
        if InitializeData.migration_version_state(current, known) == "ok":
            return

        diff = await InitializeData.__structural_diff()
        if diff:
            detail = "；".join(str(item) for item in diff[:3])
            raise RuntimeError(
                f"数据库迁移版本记录异常：alembic_version={sorted(current) or '空'}，"
                f"其中无法在当前代码库解析的版本为 {sorted(stale) or '无'}；"
                f"同时库结构与模型存在 {len(diff)} 处差异：{detail}。"
                "已中止启动且未修改数据库。请恢复缺失的迁移脚本，或人工核对后用 alembic stamp 校正版本记录。"
            )

        if has_version_table:
            async with async_engine.begin() as conn:
                await conn.execute(text("delete from alembic_version"))
        await asyncio.to_thread(command.stamp, alembic_cfg, "head")
        logger.warning(
            f"⚠️ 数据库迁移版本记录 {sorted(current) or '为空'} 与当前代码库不一致"
            f"（无法解析：{sorted(stale) or '无'}）；库结构与模型比对无差异，已按事实校正为 head {script.get_heads()}"
        )

    @staticmethod
    async def __structural_diff() -> list:
        """库结构与模型的结构性差异（忽略注释差异，注释不影响版本判定）。"""
        from alembic.autogenerate import compare_metadata
        from alembic.runtime.migration import MigrationContext

        from app.alembic.filters import include_name, include_object

        def is_comment_diff(item) -> bool:
            # compare_metadata 的元素可能是单个 op 元组，也可能是按表分组的 op 列表
            if isinstance(item, str):
                return item.endswith("comment")
            if isinstance(item, (list, tuple)) and item:
                if isinstance(item[0], str):
                    return item[0].endswith("comment")
                return all(is_comment_diff(child) for child in item)
            return False

        def _compare(sync_conn) -> list:
            context = MigrationContext.configure(
                sync_conn,
                opts={
                    "compare_server_default": True,
                    "include_name": include_name,
                    "include_object": include_object,
                },
            )
            return [op for op in compare_metadata(context, MappedBase.metadata) if not is_comment_diff(op)]

        async with async_engine.connect() as conn:
            return await conn.run_sync(_compare)

    @staticmethod
    def __autogen_migration(alembic_cfg) -> bool | None:
        """dev 环境自动生成迁移文件。

        返回:
        - True: 生成了新的迁移文件（需再次 upgrade 应用）
        - False: 模型无变更（env.py 拦截空迁移，未产出文件）
        - None: 生成失败，或含破坏性 DROP 被拦截删除（warning/error 已说明原因）
        """
        from datetime import datetime

        from alembic import command

        before = set(ALEMBIC_VERSION_DIR.glob("*.py"))
        try:
            command.revision(alembic_cfg, autogenerate=True, message=f"自动迁移-{datetime.now():%m%d%H%M}")
        except Exception as e:  # noqa: BLE001
            logger.warning(f"⚠️ 自动生成迁移失败（{e}），跳过自动生成，仅应用已有迁移")
            return None

        new_files = set(ALEMBIC_VERSION_DIR.glob("*.py")) - before
        if not new_files:
            return False

        for path in new_files:
            content = path.read_text(encoding="utf-8")
            if InitializeData.is_destructive_migration(content):
                path.unlink()
                logger.error(f"🚫 自动迁移 {path.name} 含破坏性 DROP 操作，已删除并中止自动应用")
                logger.error("请手动执行 python main.py revision --env=dev 生成迁移，审查确认后 python main.py upgrade --env=dev")
                return None
        return True

    async def __init_data(self, db: AsyncSession) -> None:
        """按依赖顺序、按业务键增量补齐各表种子数据（幂等：已有记录不覆盖）"""
        await self.__align_legacy_role_codes(db)

        for model in self.prepare_init_models:
            table_name = model.__tablename__

            # 角色授权按角色粒度补齐，存量库也要生效
            if table_name == "sys_role_menus":
                await self.sync_role_menus(db)
                continue

            # 内置账号绑定种子写的是数字 ID，只在空库成立；存量库的角色绑定由角色/映射流程维护
            if table_name == "sys_user_roles" and (await db.execute(select(UserRolesModel.user_id).limit(1))).first():
                continue

            data = self.__load_json(table_name)
            if not data:
                logger.info(f"⏭️  跳过 {table_name} 表，无初始化数据")
                continue

            try:
                inserted = await self.__sync_seed_rows(db, model, data)
            except Exception:
                logger.error(f"❌️ 初始化 {table_name} 表数据失败")
                raise

            if inserted:
                logger.info(f"✅️ 已向 {table_name} 表补齐 {inserted} 条初始化数据")

    @staticmethod
    async def __align_legacy_role_codes(db: AsyncSession) -> None:
        """旧角色编码原地改名为种子编码，保留角色 ID、菜单授权与用户绑定。"""
        for legacy, canonical in InitializeData._LEGACY_ROLE_CODES.items():
            legacy_id = (await db.execute(select(RoleModel.id).where(RoleModel.code == legacy))).scalar()
            canonical_id = (await db.execute(select(RoleModel.id).where(RoleModel.code == canonical))).scalar()
            if legacy_id is None or canonical_id is not None:
                continue
            await db.execute(
                update(RoleModel)
                .where(RoleModel.id == legacy_id)
                .values(code=canonical, duty_code=canonical, system_scope_enabled=False)
            )
            logger.info(f"✅ 角色编码已对齐：{legacy} → {canonical}")

    @staticmethod
    async def __sync_seed_rows(db: AsyncSession, model: type, data: list[dict]) -> int:
        """按稳定业务键补齐种子记录，返回新增行数。"""
        table_name = model.__tablename__
        if table_name == "sys_dict_data":
            return await InitializeData.__sync_dict_data(db, data)
        if table_name in InitializeData._RECURSIVE_TABLES:
            return await InitializeData.__sync_tree_rows(db, model, data)

        key_fields = InitializeData._SEED_KEYS[table_name]
        key_columns = [getattr(model, field) for field in key_fields]
        existing = {tuple(row) for row in (await db.execute(select(*key_columns))).all()}

        objs = []
        for item in data:
            key = tuple(item.get(field) for field in key_fields)
            if key in existing:
                continue
            existing.add(key)
            objs.append(model(**{k: v for k, v in item.items() if k != "id"}))

        db.add_all(objs)
        await db.flush()
        return len(objs)

    @staticmethod
    async def __sync_tree_rows(db: AsyncSession, model: type, nodes: list[dict]) -> int:
        """树形种子：父级已存在则复用其 ID，缺失节点连同子节点一起补齐。"""
        # 路由菜单以 route_name 作为稳定业务键：父级调整/改名只由菜单对账脚本处理，
        # 种子导入不能因此再插入一条同名同路由的重复菜单。按钮仍按「父级 + 权限 + 名称」定位。
        is_menu = model.__tablename__ == "sys_menu"

        def item_key(item: dict, parent_id: int | None) -> tuple:
            if is_menu:
                route_name = item.get("route_name")
                if route_name:
                    return ("route", route_name)
                return ("button", parent_id, item.get("permission"), item.get("name"))
            return (parent_id, item.get("code"))

        def row_key(row: object) -> tuple:
            if is_menu:
                if row.route_name:  # type: ignore[attr-defined]
                    return ("route", row.route_name)  # type: ignore[attr-defined]
                return ("button", row.parent_id, row.permission, row.name)  # type: ignore[attr-defined]
            return (row.parent_id, row.code)  # type: ignore[attr-defined]

        existing = {row_key(row): row.id for row in (await db.scalars(select(model))).all()}

        async def walk(items: list[dict], parent_id: int | None) -> int:
            inserted = 0
            for item in items:
                key = item_key(item, parent_id)
                row_id = existing.get(key)
                if row_id is None:
                    payload = {k: v for k, v in item.items() if k not in ("id", "parent_id", "children")}
                    obj = model(**payload, parent_id=parent_id)
                    db.add(obj)
                    await db.flush()  # 新节点需要 ID 作为子节点父级
                    row_id = obj.id
                    existing[key] = row_id
                    inserted += 1
                inserted += await walk(item.get("children") or [], row_id)
            return inserted

        return await walk(nodes, None)

    @staticmethod
    async def __sync_dict_data(db: AsyncSession, data: list[dict]) -> int:
        """字典数据种子：dict_type_id 通过查询库内字典类型解析，按（字典类型，字典值）补齐。"""
        type_names = {item.get("dict_type") for item in data if item.get("dict_type")}
        id_map = dict(
            (await db.execute(select(DictTypeModel.dict_type, DictTypeModel.id).where(DictTypeModel.dict_type.in_(type_names)))).all()
        )
        existing = {
            (row[0], row[1])
            for row in (await db.execute(select(DictDataModel.dict_type_id, DictDataModel.dict_value))).all()
        }

        objs = []
        for item in data:
            dict_type = item.get("dict_type")
            dict_type_id = id_map.get(dict_type) if isinstance(dict_type, str) else None
            if dict_type_id is None:
                logger.warning(f"⚠️  未找到字典类型 {dict_type}，跳过")
                continue
            key = (dict_type_id, item.get("dict_value"))
            if key in existing:
                continue
            existing.add(key)
            payload = {k: v for k, v in item.items() if k not in ("id", "dict_type_id")}
            objs.append(DictDataModel(**payload, dict_type_id=dict_type_id))

        db.add_all(objs)
        await db.flush()
        return len(objs)

    @staticmethod
    async def resolve_role_menu_grants(db: AsyncSession, grants: list[dict]) -> tuple[dict[int, set[int]], set[str]]:
        """把 `role_code` + `permission` 授予解析为 `{role_id: {menu_id}}`，并补齐父级目录。

        早期种子用数字 `role_id`/`menu_id` 绑定，一旦库内角色集合与预期不同（例如先由 ETL
        建了 8 个业务角色，编号 1..8 与内置 SUPER_ADMIN/ADMIN/USER 完全错位），数字就会指向
        错误角色，把系统管理权限（用户删除、角色分配权限）误授给业务角色。改用业务键解析，
        找不到即跳过，杜绝编号漂移带来的越权。

        `permission` 支持 `前缀:*` 通配；父级目录必须一并授予，否则前端菜单树挂不上页面。
        返回 `(授予集合, 未解析的角色码或权限码)`，由调用方决定告警还是报错。
        """
        role_map = dict(
            (await db.execute(select(RoleModel.code, RoleModel.id).where(RoleModel.is_deleted.is_(False)))).all()
        )
        menu_rows = (await db.execute(select(MenuModel.id, MenuModel.permission, MenuModel.parent_id))).all()
        menu_parent = {row[0]: row[2] for row in menu_rows}
        menus_by_permission: dict[str, set[int]] = {}
        for menu_id, permission, _parent_id in menu_rows:
            if permission:
                menus_by_permission.setdefault(permission, set()).add(menu_id)

        def resolve_permission(permission: str) -> set[int]:
            if permission.endswith(":*"):
                prefix = permission[:-1]
                return {menu_id for perm, ids in menus_by_permission.items() if perm.startswith(prefix) for menu_id in ids}
            return menus_by_permission.get(permission, set())

        granted: dict[int, set[int]] = {}
        unknown: set[str] = set()
        for item in grants:
            role_code = str(item.get("role_code") or "")
            permission = str(item.get("permission") or "")
            role_id = role_map.get(role_code)
            if role_id is None:
                unknown.add(role_code)
                continue
            menu_ids = resolve_permission(permission)
            if not menu_ids:
                unknown.add(permission or role_code)
                continue
            granted.setdefault(role_id, set()).update(menu_ids)

        for menu_ids in granted.values():
            for menu_id in list(menu_ids):
                parent_id = menu_parent.get(menu_id)
                while parent_id is not None:
                    menu_ids.add(parent_id)
                    parent_id = menu_parent.get(parent_id)
        return granted, unknown

    @staticmethod
    async def sync_role_menus(db: AsyncSession) -> None:
        """按业务键补齐角色菜单授权，对存量库同样生效。

        与整表「有数据就跳过」不同，这里按**角色**判定：只给一条授权都没有的角色播种。
        已有授权的角色一律不动——否则管理员手工收回的权限会在每次启动被重新授予。
        """
        grants = list(InitializeData.__load_json("sys_role_menus"))
        perf_seed = SCRIPT_DIR / "sys_role_menus_perf.json"
        if perf_seed.exists():
            payload = json.loads(perf_seed.read_text(encoding="utf-8"))
            grants.extend(payload.get("grants", []) if isinstance(payload, dict) else payload)
        if not grants:
            return

        granted, unknown = await InitializeData.resolve_role_menu_grants(db, grants)
        for key in sorted(unknown):
            logger.warning(f"⚠️  角色菜单种子跳过：{key}（库内不存在对应角色或权限）")

        existing = (await db.execute(select(RoleMenusModel.role_id, RoleMenusModel.menu_id))).all()
        configured_roles = {row[0] for row in existing}
        known_pairs = {(row[0], row[1]) for row in existing}
        pending = [
            RoleMenusModel(role_id=role_id, menu_id=menu_id)
            for role_id, menu_ids in sorted(granted.items())
            if role_id not in configured_roles
            for menu_id in sorted(menu_ids)
            if (role_id, menu_id) not in known_pairs
        ]
        if pending:
            db.add_all(pending)
            await db.flush()
            logger.info(f"✅ 已向 sys_role_menus 补齐 {len(pending)} 行授权（仅覆盖此前零授权的角色）")

    @staticmethod
    def __load_json(filename: str) -> list[dict]:
        """读取并解析种子数据 JSON 文件（不存在则返回空列表）"""
        json_path = SCRIPT_DIR / f"{filename}.json"
        if not json_path.exists():
            return []

        try:
            with open(json_path, encoding="utf-8") as f:
                return json.load(f)
        except json.JSONDecodeError as e:
            logger.error(f"❌️ 解析 {json_path} 失败: {e!s}")
            raise
        except Exception as e:
            logger.error(f"❌️ 读取 {json_path} 失败: {e!s}")
            raise
