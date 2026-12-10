"""字段权限对象/字段元数据（只读常量）。

来源：旧系统 `server/common/utils/permission.service.ts:271-334` 的 `FIELD_PERMISSION_OBJECTS`，
经 `GET /api/field-permissions/objects` 原样返回。对象码、字段码、中文名与分组均不得改名，
否则迁移后的配置行与前端矩阵会对不上。
"""

from typing import Any, Final

from app.modules.perf.constants import (
    OBJECT_CONTRACT_TARGET,
    OBJECT_DATA_COLLECTION,
    OBJECT_PERF_SUMMARY,
    OBJECT_SCORE_REVIEW,
    OBJECT_SELF_EVALUATION,
)

# 5 个业务对象 / 39 个对象-字段（P7.2 自评新增 实际完成值 / 附件 / 进度评价）
FIELD_PERMISSION_OBJECTS: Final[list[dict[str, Any]]] = [
    {
        "object_code": OBJECT_CONTRACT_TARGET,
        "object_name": "经营合约目标制定",
        "fields": [
            {"field_code": "indexName", "field_name": "指标名称", "group": "指标基础"},
            {"field_code": "indexType", "field_name": "指标类型", "group": "指标基础"},
            {"field_code": "attribute", "field_name": "指标属性", "group": "指标基础"},
            {"field_code": "dataSourceDept", "field_name": "取数源", "group": "指标基础"},
            {"field_code": "measureDim", "field_name": "衡量维度", "group": "指标基础"},
            {"field_code": "yearTarget", "field_name": "年度目标值", "group": "目标值"},
            {"field_code": "weight", "field_name": "权重", "group": "目标值"},
            {"field_code": "scoreCeiling", "field_name": "赋分上限", "group": "目标值"},
            {"field_code": "itemScore", "field_name": "单项得分", "group": "得分"},
            {"field_code": "weightedScore", "field_name": "加权得分", "group": "得分"},
        ],
    },
    {
        "object_code": OBJECT_SELF_EVALUATION,
        "object_name": "指标自评",
        "fields": [
            {"field_code": "indexName", "field_name": "指标名称", "group": "指标基础"},
            {"field_code": "actualValue", "field_name": "实际完成值", "group": "自评内容"},
            {"field_code": "progressGrade", "field_name": "进度评价", "group": "自评内容"},
            {"field_code": "selfEvalDesc", "field_name": "自评说明", "group": "自评内容"},
            {"field_code": "attachments", "field_name": "附件", "group": "自评内容"},
            {"field_code": "itemScore", "field_name": "单项得分", "group": "得分"},
            {"field_code": "weightedScore", "field_name": "加权得分", "group": "得分"},
        ],
    },
    {
        "object_code": OBJECT_SCORE_REVIEW,
        "object_name": "得分评审",
        "fields": [
            {"field_code": "indexName", "field_name": "指标名称", "group": "指标基础"},
            {"field_code": "initialScore", "field_name": "初审得分", "group": "评审得分"},
            {"field_code": "finalScore", "field_name": "最终得分", "group": "评审得分"},
            {"field_code": "reviewComment", "field_name": "评审意见", "group": "评审内容"},
        ],
    },
    {
        "object_code": OBJECT_DATA_COLLECTION,
        "object_name": "数据合集",
        "fields": [
            {"field_code": "demandName", "field_name": "数据需求", "group": "需求信息"},
            {"field_code": "demandDesc", "field_name": "需求数据描述", "group": "需求信息"},
            {"field_code": "dataSource", "field_name": "数据来源", "group": "需求信息"},
            {"field_code": "supportIndices", "field_name": "支撑指标", "group": "需求信息"},
            {"field_code": "provideDept", "field_name": "提供部门", "group": "承接信息"},
            {"field_code": "owner", "field_name": "负责人", "group": "承接信息"},
            {"field_code": "status", "field_name": "状态", "group": "承接信息"},
            {"field_code": "updateNotes", "field_name": "更新说明", "group": "填报内容"},
            {"field_code": "dataAttachments", "field_name": "数据附件", "group": "填报内容"},
            {"field_code": "dataLinks", "field_name": "数据连接", "group": "填报内容"},
            {"field_code": "remark", "field_name": "备注", "group": "填报内容"},
            {"field_code": "feedback", "field_name": "运营反馈", "group": "运营反馈"},
        ],
    },
    {
        "object_code": OBJECT_PERF_SUMMARY,
        "object_name": "绩效汇总",
        "fields": [
            {"field_code": "deptName", "field_name": "部门", "group": "基础信息"},
            {"field_code": "deptHead", "field_name": "被考核人", "group": "基础信息"},
            {"field_code": "compositeScore", "field_name": "综合得分", "group": "得分"},
            {"field_code": "finalScore", "field_name": "最终得分", "group": "得分"},
            {"field_code": "ranking", "field_name": "排名", "group": "结果"},
            {"field_code": "specialNote", "field_name": "特殊说明", "group": "结果"},
        ],
    },
]

# object_code → 合法字段码集合，用于保存时校验字段归属
OBJECT_FIELD_CODES: Final[dict[str, frozenset[str]]] = {obj["object_code"]: frozenset(field["field_code"] for field in obj["fields"]) for obj in FIELD_PERMISSION_OBJECTS}
