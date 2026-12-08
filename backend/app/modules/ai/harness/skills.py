"""业务方法（Skill）：随代码发布的只读说明，按工具授权加载。

Skill 只是一段业务口径文字，不授予任何工具权限：加载前要求其声明的工具全部在
当前任务获准集合内，正文按数量与长度截断，避免挤占模型上下文。
"""

import json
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
            self._skills[info["name"]] = (info, body.strip())

    def describe(self) -> list[dict]:
        return [{key: info[key] for key in ("name", "description", "version")} for info, _ in self._skills.values()]

    def for_tools(self, tools: set[str], allowed_tools: set[str] | None = None) -> list[str]:
        """本轮计划用到该 Skill 声明的任一工具即适用，最多 3 个。

        传入 ``allowed_tools`` 时只选「声明的工具全部获准」的 Skill：
        Skill 只解释业务口径，部分授权时不应因加载而中断整轮合法查询。
        """
        selected = []
        for name, (info, _) in self._skills.items():
            declared = set(info["tools"])
            if not declared & tools:
                continue
            if allowed_tools is not None and not declared.issubset(allowed_tools):
                continue
            selected.append(name)
        return selected[:3]

    def load(self, names: list[str], allowed_tools: set[str], *, max_chars: int = 8000) -> tuple[list[str], str]:
        """返回 (实际加载的名称, 拼好的正文)；超限或越权直接拒绝，不静默裁剪。"""
        loaded, parts = [], []
        for name in list(dict.fromkeys(names))[:3]:
            if name not in self._skills:
                raise ValueError("未知业务 Skill")
            metadata, content = self._skills[name]
            if not set(metadata["tools"]).issubset(allowed_tools):
                raise PermissionError("当前任务未获准使用 Skill 所需工具")
            loaded.append(name)
            parts.append(f"【{name} v{metadata['version']}】\n{content}")
        text = "\n\n".join(parts)
        if len(text) > max_chars:
            raise ValueError("Skill 内容超过上下文预算")
        return loaded, text
