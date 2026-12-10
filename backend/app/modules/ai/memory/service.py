"""组织记忆服务：候选提取、确认、纠错、撤销、失效与治理。

治理边界：
- 模型/规则提取的内容一律是 ``candidate``，必须经用户或管理员确认才参与检索；
- 部门级/组织级记忆的确认与撤销需要治理权限，个人记忆由本人管理；
- 正式业务数据仍从原业务服务实时读取，记忆只做辅助说明，不替代权威数据。
"""

from __future__ import annotations

import re
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from uuid import uuid4

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import RET
from app.config.setting import settings
from app.core.base_schema import AuthSchema, PageResultSchema
from app.core.database import async_db_session
from app.core.exceptions import CustomException
from app.core.logger import logger
from app.modules.ai.memory.model import (
    KIND_SEMANTIC,
    SCOPE_DEPT,
    SCOPE_ORG,
    SCOPE_PERSONAL,
    SOURCE_MANUAL,
    SOURCE_TASK,
    SOURCE_USER_STATEMENT,
    STATUS_ACTIVE,
    STATUS_CANDIDATE,
    STATUS_EXPIRED,
    STATUS_REJECTED,
    STATUS_REVOKED,
    STATUS_STALE,
    STATUS_SUPERSEDED,
    TRUST_ADMIN_CONFIRMED,
    TRUST_MODEL_CANDIDATE,
    TRUST_RULE_DERIVED,
    TRUST_USER_CONFIRMED,
    AiMemoryModel,
)
from app.modules.ai.memory.retrieval import tokenize
from app.modules.ai.memory.schema import (
    MemoryCreateSchema,
    MemoryOutSchema,
    MemoryQueryParam,
    MemoryStatsOut,
    MemoryUpdateSchema,
)

# ==================== 文本与敏感信息 ====================

_SENSITIVE_PATTERNS: tuple[tuple[str, re.Pattern], ...] = (
    ("手机号", re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")),
    ("身份证号", re.compile(r"(?<!\d)\d{17}[\dXx](?!\d)")),
    ("银行卡号", re.compile(r"(?<!\d)\d{16,19}(?!\d)")),
    ("邮箱", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")),
    ("凭据", re.compile(r"(密码|口令|token|secret|api[_-]?key|密钥)\s*[:：=]", re.IGNORECASE)),
)
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")

_EXPLICIT = re.compile(r"^\s*(?:请你?)?(?:记住|记一下|记下来)\s*[:：,，]?\s*(.+)$")
_PREFERENCE = re.compile(r"(?:我的偏好是|我习惯|我更喜欢|以后默认|默认使用|以后都)\s*[:：,，]?\s*(.+)$")
_DEPT_RULE = re.compile(r"(?:我们部门|本部门)(?:的)?(?:口径|规则|习惯|约定)(?:是|[:：])?\s*(.+)$")


def normalize_text(text: str) -> str:
    """去控制字符、压缩空白；用于入库与去重键。"""
    value = _CONTROL.sub("", text or "")
    return re.sub(r"\s+", " ", value).strip()


def sensitive_reason(text: str) -> str:
    """命中敏感信息时返回原因；记忆只沉淀业务口径，不收集个人敏感信息。"""
    for label, pattern in _SENSITIVE_PATTERNS:
        if pattern.search(text or ""):
            return label
    return ""


def dedupe_key(*, scope: str, owner_id: int, dept_id: int | None, kind: str, content: str) -> str:
    payload = f"{scope}|{owner_id}|{dept_id or 0}|{kind}|{normalize_text(content).lower()}"
    return sha256(payload.encode()).hexdigest()


def extract_candidates(text: str) -> list[dict]:
    """确定性候选提取：只识别用户明确表达的偏好/部门口径，不猜测。

    没有命中规则就不产生候选；复杂语义提取需显式开启模型，不在此处调用。
    """
    value = normalize_text(text)
    if not value or len(value) > 2000:
        return []
    # 部门口径优先于个人偏好：同一句话既说「记住」又说「我们部门口径」时按部门沉淀。
    for pattern, kind, scope in (
        (_DEPT_RULE, KIND_SEMANTIC, SCOPE_DEPT),
        (_EXPLICIT, KIND_SEMANTIC, SCOPE_PERSONAL),
        (_PREFERENCE, KIND_SEMANTIC, SCOPE_PERSONAL),
    ):
        match = pattern.search(value)
        if not match:
            continue
        content = normalize_text(match.group(1)).rstrip("。；;")
        if 4 <= len(content) <= settings.AI_MEMORY_CANDIDATE_MAX_CHARS:
            return [{"content": content, "kind": kind, "scope": scope, "source_type": SOURCE_USER_STATEMENT}]
    return []


def _mask(text: str, limit: int = 300) -> str:
    value = normalize_text(text)
    return value if len(value) <= limit else value[:limit] + "…"


CONFLICT_OVERLAP = 0.6
CONFLICT_MIN_SHARED = 2


def _conflicting_memory(peers: list[AiMemoryModel], *, content: str, title: str | None) -> AiMemoryModel | None:
    """同主题冲突判定：标题相同或正文双向词项重合度都达到阈值。

    只用「新内容覆盖率」会把一条很短的新记忆判成与任意长记忆冲突，进而误覆盖；
    这里要求双方重合度都不低于阈值，且至少共享两个词项。
    """
    wanted = tokenize(content)
    normalized_title = normalize_text(title or "").lower()
    best: tuple[float, AiMemoryModel] | None = None
    for peer in peers:
        if normalized_title and normalize_text(peer.title).lower() == normalized_title:
            return peer
        peer_tokens = tokenize(peer.content)
        shared = wanted & peer_tokens
        if not wanted or not peer_tokens or len(shared) < CONFLICT_MIN_SHARED:
            continue
        overlap = min(len(shared) / len(wanted), len(shared) / len(peer_tokens))
        if overlap >= CONFLICT_OVERLAP and (best is None or overlap > best[0]):
            best = (overlap, peer)
    return best[1] if best is not None else None


class MemoryService:
    """记忆的写入与治理；检索见 ``retrieval.MemoryRetriever``。"""

    def __init__(self, auth: AuthSchema, db: AsyncSession | None = None) -> None:
        self.auth = auth
        self.db = db

    # ==================== 身份与权限 ====================

    @property
    def user_id(self) -> int:
        if self.auth.user is None or not self.auth.user.id:
            raise PermissionError("记忆操作缺少有效用户")
        return int(self.auth.user.id)

    @property
    def identity(self) -> dict:
        return dict(self.auth.identity or {})

    @property
    def dept_id(self) -> int | None:
        value = self.identity.get("dept_id")
        if isinstance(value, bool):
            return None
        if isinstance(value, int):
            return value
        return int(value) if isinstance(value, str) and value.isdigit() else None

    def _has(self, permission: str) -> bool:
        return bool(self.auth.is_admin) or permission in set(self.auth.permissions or [])

    def _can_govern(self) -> bool:
        return self._has("module_ai:memory:govern")

    def _can_view(self, row: AiMemoryModel) -> bool:
        if row.scope == SCOPE_PERSONAL:
            return row.owner_id == self.user_id
        if row.scope == SCOPE_DEPT:
            return (
                self.auth.is_admin
                or self._can_govern()
                or (self.dept_id is not None and row.dept_id == self.dept_id)
            )
        return True

    def _can_manage(self, row: AiMemoryModel) -> bool:
        if row.scope == SCOPE_PERSONAL:
            return row.owner_id == self.user_id
        if row.scope == SCOPE_DEPT:
            if self.auth.is_admin:
                return True
            return self._can_govern() and self.dept_id is not None and row.dept_id == self.dept_id
        # 组织级记忆：需要治理权限，且只有平台管理员可以确认/撤销。
        return self._can_govern() and bool(self.auth.is_admin)

    @asynccontextmanager
    async def _session(self):
        """复用请求会话；独立调用时用短事务并在正常退出时提交。"""
        if self.db is not None:
            yield self.db
            return
        async with async_db_session() as db, db.begin():
            yield db

    # ==================== 写入 ====================

    async def create_candidate(
        self,
        data: MemoryCreateSchema,
        *,
        source_type: str | None = None,
        source_ref: dict | None = None,
        source_version: str = "",
        trust_level: str = TRUST_MODEL_CANDIDATE,
    ) -> AiMemoryModel:
        """登记候选记忆：校验、敏感过滤、去重、冲突检测；不自动确认。"""
        content = normalize_text(data.content)
        reason = sensitive_reason(content)
        if reason:
            raise CustomException(msg=f"内容包含{reason}等敏感信息，不能登记为组织记忆", code=RET.PARAMERR.code)
        scope = data.scope
        if scope != SCOPE_PERSONAL and not self._can_govern():
            raise CustomException(msg="只有具备记忆治理权限的角色可以登记部门级/组织级记忆", code=RET.FORBIDDEN.code)
        dept_id = self.dept_id if scope == SCOPE_DEPT else None
        if scope == SCOPE_DEPT and dept_id is None:
            raise CustomException(msg="部门级记忆需要当前业务身份包含部门", code=RET.PARAMERR.code)
        key = dedupe_key(scope=scope, owner_id=self.user_id, dept_id=dept_id, kind=data.kind, content=content)
        now = datetime.now(UTC)
        async with self._session() as db:
            existing = await db.scalar(
                select(AiMemoryModel).where(
                    AiMemoryModel.dedupe_key == key,
                    AiMemoryModel.is_deleted.is_(False),
                    AiMemoryModel.status.not_in((STATUS_REVOKED, STATUS_EXPIRED, STATUS_REJECTED, STATUS_SUPERSEDED)),
                )
            )
            if existing is not None:
                # 幂等：重复提交只记一次审计，不产生新记忆。
                existing.audit = [
                    *(existing.audit or []),
                    {"action": "duplicate", "actor_id": self.user_id, "at": now.isoformat()},
                ][-50:]
                await db.flush()
                return existing
            conditions = [
                AiMemoryModel.scope == scope,
                AiMemoryModel.dept_id == dept_id,
                AiMemoryModel.kind == data.kind,
                AiMemoryModel.status == STATUS_ACTIVE,
                AiMemoryModel.is_deleted.is_(False),
                AiMemoryModel.dedupe_key != key,
            ]
            if scope == SCOPE_PERSONAL:
                # 个人记忆只在本人范围内判冲突：不同用户的个人记忆互不替代。
                conditions.append(AiMemoryModel.owner_id == self.user_id)
            peers = list((await db.scalars(select(AiMemoryModel).where(*conditions).limit(50))).all())
            structured = dict(data.structured or {})
            conflict = _conflicting_memory(peers, content=content, title=data.title)
            if conflict is not None:
                # 只有主题相同/高度重合的旧结论才算冲突：确认新版本时替代旧版本。
                structured["conflict_with"] = conflict.memory_id
            # 未显式指定有效期时按默认保留期计算，避免 AI_MEMORY_RETENTION_DAYS 成为空配置。
            expires_at = data.expires_at
            if expires_at is None and settings.AI_MEMORY_RETENTION_DAYS > 0:
                expires_at = now + timedelta(days=settings.AI_MEMORY_RETENTION_DAYS)
            row = AiMemoryModel(
                memory_id=str(uuid4()),
                kind=data.kind,
                scope=scope,
                owner_id=self.user_id,
                dept_id=dept_id,
                title=normalize_text(data.title) or _mask(content, 40),
                content=content,
                structured=structured,
                identity=self.identity,
                source_type=source_type or data.source_type or SOURCE_MANUAL,
                source_ref=dict(source_ref or data.source_ref or {}),
                source_version=source_version or data.source_version,
                trust_level=trust_level,
                status=STATUS_CANDIDATE,
                required_permissions=list(data.required_permissions or []),
                expires_at=expires_at,
                dedupe_key=key,
                keywords=" ".join(sorted(tokenize(content))),
                audit=[
                    {
                        "action": "created",
                        "actor_id": self.user_id,
                        "at": now.isoformat(),
                        "trust_level": trust_level,
                        "conflict_with": structured.get("conflict_with", ""),
                    }
                ],
            )
            db.add(row)
            await db.flush()
            return row

    async def create_from_turn(self, *, session_id: str, message: str, assistant_message_id: int | None = None) -> int:
        """一轮对话后的确定性候选提取；命中规则才写库，不调用模型。"""
        if not settings.AI_MEMORY_ENABLE:
            return 0
        created = 0
        for item in extract_candidates(message):
            try:
                row = await self.create_candidate(
                    MemoryCreateSchema(**item),
                    source_type=SOURCE_TASK if session_id else SOURCE_USER_STATEMENT,
                    source_ref={
                        "session_id": session_id,
                        "message_id": assistant_message_id,
                        "excerpt": _mask(message, 120),
                    },
                    source_version=sha256(normalize_text(message).encode()).hexdigest()[:16],
                    trust_level=TRUST_RULE_DERIVED,
                )
                created += 1 if row.status == STATUS_CANDIDATE else 0
            except CustomException as exc:
                logger.warning(f"记忆候选被拒绝 session={session_id} reason={exc.msg}")
        return created

    # ==================== 治理 ====================

    async def confirm(self, ids: list[str]) -> list[MemoryOutSchema]:
        now = datetime.now(UTC)
        async with self._session() as db:
            rows = await self._load(db, ids)
            confirmed: list[AiMemoryModel] = []
            for row in rows:
                if row.status != STATUS_CANDIDATE or not self._can_manage(row):
                    raise CustomException(msg="记忆不存在或当前身份无权确认", code=RET.FORBIDDEN.code)
                # 确认时按当前 active 记忆重新判定冲突：登记时记录的冲突对象可能已撤销、
                # 已过期或已被替代，不能凭旧引用误覆盖无关记忆。
                previous = await self._best_conflict(db, row)
                structured = dict(row.structured or {})
                if previous is not None:
                    previous.status = STATUS_SUPERSEDED
                    previous.superseded_by = row.memory_id
                    previous.audit = [
                        *(previous.audit or []),
                        {"action": "superseded", "actor_id": self.user_id, "at": now.isoformat()},
                    ][-50:]
                    structured["conflict_with"] = previous.memory_id
                else:
                    structured.pop("conflict_with", None)
                row.structured = structured
                row.status = STATUS_ACTIVE
                row.trust_level = TRUST_USER_CONFIRMED if row.scope == SCOPE_PERSONAL else TRUST_ADMIN_CONFIRMED
                row.confirmed_by = self.user_id
                row.confirmed_at = now
                row.audit = [
                    *(row.audit or []),
                    {"action": "confirmed", "actor_id": self.user_id, "at": now.isoformat()},
                ][-50:]
                confirmed.append(row)
            await db.flush()
            return [MemoryOutSchema.model_validate(row) for row in confirmed]

    async def revoke(self, ids: list[str], reason: str = "") -> int:
        now = datetime.now(UTC)
        async with self._session() as db:
            rows = await self._load(db, ids)
            for row in rows:
                if not self._can_manage(row):
                    raise CustomException(msg="记忆不存在或当前身份无权撤销", code=RET.FORBIDDEN.code)
                row.status = STATUS_REVOKED
                row.audit = [
                    *(row.audit or []),
                    {"action": "revoked", "actor_id": self.user_id, "at": now.isoformat(), "reason": reason[:200]},
                ][-50:]
            await db.flush()
            return len(rows)

    async def update(self, memory_id: str, data: MemoryUpdateSchema) -> MemoryOutSchema:
        async with self._session() as db:
            row = await self._load(db, [memory_id])
            target = row[0]
            if not self._can_manage(target):
                raise CustomException(msg="记忆不存在或当前身份无权修改", code=RET.FORBIDDEN.code)
            if target.status in (STATUS_REVOKED, STATUS_EXPIRED, STATUS_SUPERSEDED):
                raise CustomException(msg="已失效的记忆不能修改，请重新登记", code=RET.CONFLICT.code)
            if data.content is not None:
                content = normalize_text(data.content)
                reason = sensitive_reason(content)
                if reason:
                    raise CustomException(msg=f"内容包含{reason}等敏感信息", code=RET.PARAMERR.code)
                # 标题是创建时按正文自动截断的，正文纠正后同步刷新，避免标题与内容不一致。
                auto_title = target.title == _mask(target.content, 40)
                target.content = content
                target.keywords = " ".join(sorted(tokenize(content)))
                target.version += 1
                target.embedding = None
                if data.title is None and auto_title:
                    target.title = _mask(content, 40)
            if data.title is not None:
                target.title = normalize_text(data.title) or _mask(target.content, 40)
            if data.clear_expiry:
                target.expires_at = None
            elif data.expires_at is not None:
                target.expires_at = data.expires_at
            target.audit = [
                *(target.audit or []),
                {
                    "action": "updated",
                    "actor_id": self.user_id,
                    "at": datetime.now(UTC).isoformat(),
                    "version": target.version,
                },
            ][-50:]
            await db.flush()
            return MemoryOutSchema.model_validate(target)

    async def delete(self, ids: list[str]) -> int:
        now = datetime.now(UTC)
        async with self._session() as db:
            rows = await self._load(db, ids)
            for row in rows:
                if not self._can_manage(row):
                    raise CustomException(msg="记忆不存在或当前身份无权删除", code=RET.FORBIDDEN.code)
                row.is_deleted = True
                row.deleted_time = now
            await db.flush()
            return len(rows)

    async def expire_due(self) -> int:
        """把到期记忆置为 expired；由治理入口或定时任务调用。"""
        now = datetime.now(UTC)
        async with self._session() as db:
            rows = list(
                (
                    await db.scalars(
                        select(AiMemoryModel).where(
                            AiMemoryModel.status == STATUS_ACTIVE,
                            AiMemoryModel.expires_at.is_not(None),
                            AiMemoryModel.expires_at <= now,
                            AiMemoryModel.is_deleted.is_(False),
                        )
                    )
                ).all()
            )
            for row in rows:
                row.status = STATUS_EXPIRED
                row.audit = [
                    *(row.audit or []),
                    {"action": "expired", "actor_id": self.user_id, "at": now.isoformat()},
                ][-50:]
            await db.flush()
            return len(rows)

    async def invalidate_source(self, *, object_type: str, object_id: str, reason: str = "") -> int:
        """业务对象变更/删除后把关联记忆置为 stale，要求重新确认。"""
        now = datetime.now(UTC)
        async with self._session() as db:
            rows = list(
                (
                    await db.scalars(
                        select(AiMemoryModel).where(
                            AiMemoryModel.status == STATUS_ACTIVE,
                            AiMemoryModel.is_deleted.is_(False),
                        )
                    )
                ).all()
            )
            affected = [
                row
                for row in rows
                if str((row.source_ref or {}).get("object_type") or "") == object_type
                and str((row.source_ref or {}).get("object_id") or "") == object_id
            ]
            for row in affected:
                row.status = STATUS_STALE
                row.audit = [
                    *(row.audit or []),
                    {
                        "action": "invalidated",
                        "actor_id": self.user_id,
                        "at": now.isoformat(),
                        "reason": reason[:200],
                    },
                ][-50:]
            await db.flush()
            return len(affected)

    # ==================== 查询 ====================

    async def get(self, memory_id: str) -> MemoryOutSchema:
        async with self._session() as db:
            rows = await self._load(db, [memory_id])
        if not self._can_view(rows[0]):
            raise CustomException(msg="记忆不存在", code=RET.NOT_FOUND.code)
        return MemoryOutSchema.model_validate(rows[0])

    async def page(self, page_no: int, page_size: int, search: MemoryQueryParam) -> PageResultSchema[MemoryOutSchema]:
        conditions = [AiMemoryModel.is_deleted.is_(False), self._visibility_condition()]
        if search.kind:
            conditions.append(AiMemoryModel.kind == search.kind)
        if search.scope:
            conditions.append(AiMemoryModel.scope == search.scope)
        if search.status:
            conditions.append(AiMemoryModel.status == search.status)
        if search.keyword.strip():
            pattern = f"%{search.keyword.strip()}%"
            conditions.append(or_(AiMemoryModel.title.ilike(pattern), AiMemoryModel.content.ilike(pattern)))
        async with self._session() as db:
            total = await db.scalar(select(func.count(AiMemoryModel.id)).where(*conditions)) or 0
            rows = (
                await db.scalars(
                    select(AiMemoryModel)
                    .where(*conditions)
                    .order_by(AiMemoryModel.updated_time.desc(), AiMemoryModel.id.desc())
                    .offset((page_no - 1) * page_size)
                    .limit(page_size)
                )
            ).all()
        return PageResultSchema(
            page_no=page_no,
            page_size=page_size,
            total=total,
            has_next=page_no * page_size < total,
            items=[MemoryOutSchema.model_validate(row) for row in rows],
        )

    async def stats(self) -> MemoryStatsOut:
        condition = and_(AiMemoryModel.is_deleted.is_(False), self._visibility_condition())
        async with self._session() as db:
            rows = (
                await db.execute(
                    select(AiMemoryModel.scope, AiMemoryModel.kind, AiMemoryModel.status, func.count(AiMemoryModel.id))
                    .where(condition)
                    .group_by(AiMemoryModel.scope, AiMemoryModel.kind, AiMemoryModel.status)
                )
            ).all()
        by_scope: dict[str, int] = {}
        by_kind: dict[str, int] = {}
        statuses: dict[str, int] = {}
        for scope, kind, status, count in rows:
            by_scope[scope] = by_scope.get(scope, 0) + count
            by_kind[kind] = by_kind.get(kind, 0) + count
            statuses[status] = statuses.get(status, 0) + count
        return MemoryStatsOut(
            total=sum(statuses.values()),
            candidate=statuses.get(STATUS_CANDIDATE, 0),
            active=statuses.get(STATUS_ACTIVE, 0),
            by_scope=by_scope,
            by_kind=by_kind,
        )

    def _visibility_condition(self):
        """列表可见范围：个人仅本人；部门本人部门或治理；组织全部。"""
        parts = [and_(AiMemoryModel.scope == SCOPE_PERSONAL, AiMemoryModel.owner_id == self.user_id)]
        if self.auth.is_admin or self._can_govern():
            parts.append(AiMemoryModel.scope == SCOPE_DEPT)
        elif self.dept_id is not None:
            parts.append(and_(AiMemoryModel.scope == SCOPE_DEPT, AiMemoryModel.dept_id == self.dept_id))
        parts.append(AiMemoryModel.scope == SCOPE_ORG)
        return or_(*parts)

    # ==================== 内部 ====================

    async def _best_conflict(self, db: AsyncSession, row: AiMemoryModel) -> AiMemoryModel | None:
        """在当前 active 记忆中找同主题旧版本；个人记忆只在本人范围内比较。"""
        conditions = [
            AiMemoryModel.scope == row.scope,
            AiMemoryModel.kind == row.kind,
            AiMemoryModel.status == STATUS_ACTIVE,
            AiMemoryModel.is_deleted.is_(False),
            AiMemoryModel.memory_id != row.memory_id,
        ]
        if row.scope == SCOPE_PERSONAL:
            conditions.append(AiMemoryModel.owner_id == row.owner_id)
        else:
            conditions.append(AiMemoryModel.dept_id == row.dept_id)
        peers = list((await db.scalars(select(AiMemoryModel).where(*conditions).limit(50))).all())
        return _conflicting_memory(peers, content=row.content, title=row.title)

    async def _load(self, db: AsyncSession, ids: list[str]) -> list[AiMemoryModel]:
        rows = list(
            (
                await db.scalars(
                    select(AiMemoryModel).where(
                        AiMemoryModel.memory_id.in_(ids),
                        AiMemoryModel.is_deleted.is_(False),
                    )
                )
            ).all()
        )
        if len(rows) != len(set(ids)):
            raise CustomException(msg="记忆不存在", code=RET.NOT_FOUND.code)
        return rows


async def extract_turn_memories(auth: AuthSchema, *, session_id: str, message: str, message_id: int | None) -> int:
    """对话后的候选提取入口；任何异常都不影响本轮回答。"""
    if not settings.AI_MEMORY_ENABLE:
        return 0
    try:
        return await MemoryService(auth).create_from_turn(
            session_id=session_id, message=message, assistant_message_id=message_id
        )
    except Exception as exc:  # noqa: BLE001 - 记忆提取失败不能影响对话
        logger.warning(f"记忆候选提取失败 session={session_id} 错误类型={type(exc).__name__}")
        return 0
