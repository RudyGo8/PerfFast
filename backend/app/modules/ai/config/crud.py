"""AI 通用配置 · 数据访问层。"""

from app.core.base_crud import CRUDBase

from .model import AiModelConfigModel, AiPromptTemplateModel
from .schema import (
    AiModelConfigCreateSchema,
    AiModelConfigUpdateSchema,
    AiPromptTemplateCreateSchema,
    AiPromptTemplateUpdateSchema,
)


class AiModelConfigCRUD(CRUDBase[AiModelConfigModel, AiModelConfigCreateSchema, AiModelConfigUpdateSchema]):
    """模型配置 CRUD；事务边界在 HTTP 层。"""

    def __init__(self, auth, db) -> None:
        super().__init__(AiModelConfigModel, auth, db)


class AiPromptTemplateCRUD(CRUDBase[AiPromptTemplateModel, AiPromptTemplateCreateSchema, AiPromptTemplateUpdateSchema]):
    """Prompt 模板 CRUD。"""

    def __init__(self, auth, db) -> None:
        super().__init__(AiPromptTemplateModel, auth, db)
