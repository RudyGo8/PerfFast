"""业务方法（Skill）：随代码发布的只读说明，按智能体归属与工具授权加载。

Skill 只是一段业务口径文字，不授予任何工具权限：加载前要求其声明的工具全部在
当前任务获准集合内，正文按数量与长度截断，避免挤占模型上下文。
"""

import json
from collections.abc import Sequence
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parent.parent / "skills"


class SkillCatalog:
    """加载 ``skills/<name>/SKILL.md``；名称必须与目录一致，重复或格式错误立即失败。"""

    def __init__(self, root: Path | None = None) -> None:
        self._skills: dict[str, tuple[dict, str]] = {}
        for path in sorted((root or SKILL_ROOT).glob("*/SKILL.md")):
            _, metadata, body = path.read_text(encoding="utf-8").split("---", 2)
            info = json.loads(metadata)
            if info["name"] != path.parent.name or info["name"] in self._skills:
                raise ValueError("Skill 标识不一致")
            for key in ("agents", "scenarios"):
                if key in info and not isinstance(info[key], list):
                    raise ValueError("Skill 归属与场景必须是列表")
            self._skills[info["name"]] = (info, body.strip())

    def describe(self) -> list[dict]:
        return [
            {
                "name": info["name"],
                "description": info["description"],
                "version": info["version"],
                "agents": info.get("agents") or [],
                "scenarios": info.get("scenarios") or [],
            }
            for info, _ in self._skills.values()
        ]

    def _match(self, agent: str | None, tools: set[str], allowed_tools: set[str] | None) -> list[str]:
        """命中条件：归属该智能体（或未声明归属）、用到其声明的工具、声明工具全部获准。"""
        selected = []
        for name, (info, _) in self._skills.items():
            owners = info.get("agents") or []
            if agent is not None and owners and agent not in owners:
                continue
            declared = set(info["tools"])
            if not declared & tools:
                continue
            if allowed_tools is not None and not declared.issubset(allowed_tools):
                continue
            selected.append(name)
        return selected[:3]

    def for_tools(self, tools: set[str], allowed_tools: set[str] | None = None) -> list[str]:
        """不看归属时的匹配；传入 ``allowed_tools`` 时只选声明工具全部获准的 Skill。"""
        return self._match(None, tools, allowed_tools)

    def for_agent(self, agent: str, tools: set[str], allowed_tools: set[str] | None = None) -> list[str]:
        """只选归属该智能体的 Skill，避免把别的业务域口径塞进子智能体上下文。"""
        return self._match(agent, tools, allowed_tools)

    def _block(self, name: str, allowed_tools: set[str]) -> str:
        if name not in self._skills:
            raise ValueError("未知业务 Skill")
        metadata, content = self._skills[name]
        if not set(metadata["tools"]).issubset(allowed_tools):
            raise PermissionError("当前任务未获准使用 Skill 所需工具")
        return f"【{name} v{metadata['version']}】\n{content}"

    def load(self, names: list[str], allowed_tools: set[str], *, max_chars: int = 8000) -> tuple[list[str], str]:
        """返回 (实际加载的名称, 拼好的正文)；超限或越权直接拒绝，不静默裁剪。"""
        loaded, parts = [], []
        for name in list(dict.fromkeys(names))[:3]:
            parts.append(self._block(name, allowed_tools))
            loaded.append(name)
        text = "\n\n".join(parts)
        if len(text) > max_chars:
            raise ValueError("Skill 内容超过上下文预算")
        return loaded, text

    def select(
        self,
        owners: Sequence[tuple[str | None, set[str]]],
        allowed_tools: set[str],
        *,
        max_chars: int = 4000,
    ) -> tuple[list[dict], str]:
        """按智能体归属依次加载；超出上下文预算即停止，不因技能挤占回答预算。

        ``owners`` 的智能体为 ``None`` 表示该组工具没有登记归属（由 Manager 直接执行），
        此时按工具匹配而不按归属过滤，避免未登记归属的业务域丢失口径说明。
        返回 (加载记录, 正文)；记录含名称、版本与归属智能体，直接进 Trace。
        """
        loaded: list[dict] = []
        parts: list[str] = []
        used = 0
        seen: set[str] = set()
        for agent, tools in owners:
            for name in self._match(agent, tools, allowed_tools):
                if name in seen:
                    continue
                block = self._block(name, allowed_tools)
                if used + len(block) > max_chars:
                    return loaded, "\n\n".join(parts)
                loaded.append({"name": name, "version": self._skills[name][0]["version"], "agent": agent or ""})
                parts.append(block)
                seen.add(name)
                used += len(block)
        return loaded, "\n\n".join(parts)
