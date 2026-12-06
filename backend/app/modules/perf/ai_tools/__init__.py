"""绩效业务 AI 只读工具层：复用业务 Service，不绕过权限直接查库。"""

from .tools import TOOL_NAMES, register_perf_tools

__all__ = ["TOOL_NAMES", "register_perf_tools"]
