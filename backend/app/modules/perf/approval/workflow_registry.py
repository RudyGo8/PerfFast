"""运行时与定义管理共享的业务适配器/服务注册表。

业务模块在接入时注册自己的适配器；待办中心等只读投影通过同一注册表取得
构建可信上下文所需的业务适配器。

`workflow_document_validators` 是发布前的业务确认钩子：P2 引擎不写死任何业务审批链，
业务模块按 `biz_type` 注册校验器，未通过校验的流程只能停留在草稿，禁止正式发布。
"""

from collections.abc import Callable

from .interfaces import BusinessAdapter, ServiceHandler
from .workflow_schema import WorkflowDefinitionDocument

workflow_adapters: dict[str, BusinessAdapter] = {}
workflow_services: dict[str, ServiceHandler] = {}
workflow_document_validators: dict[str, Callable[[WorkflowDefinitionDocument], list[str]]] = {}
