"""运行时与定义管理共享的业务适配器/服务注册表。

业务模块在接入时注册自己的适配器；待办中心等只读投影通过同一注册表取得
构建可信上下文所需的业务适配器。
"""

from .interfaces import BusinessAdapter, ServiceHandler

workflow_adapters: dict[str, BusinessAdapter] = {}
workflow_services: dict[str, ServiceHandler] = {}
