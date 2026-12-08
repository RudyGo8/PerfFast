"""指标文本词项：中文双字滑窗 + 英文整词 + 业务辅助召回词。

指标推荐（``service``）、智标检索工具（``ai_tools/metric``）与检索评估脚本共用同一套
切词/匹配规则，避免三处各写一套导致召回口径不一致。

``SYNONYMS`` 只用于**召回辅助**：把用户口语里的简称扩展成指标库里可能出现的写法。
它不写入指标主数据，不参与强制查重、审批或评分口径。
"""

from __future__ import annotations

import re

STOP_TERMS = frozenset(
    {
        "指标",
        "目标",
        "管理",
        "提升",
        "部门",
        "公司",
        "情况",
        "水平",
        "能力",
        "工作",
        "业务",
        "进行",
        "完成",
        "相关",
        "数据",
    }
)

# 业务辅助召回词表：简称/别名 → 指标库常见写法。新增词条只影响检索召回，不影响任何校验。
SYNONYMS: dict[str, tuple[str, ...]] = {
    "人效": ("人均产出", "人均效能"),
    "采购": ("采买", "寻源", "供应商"),
    "交付": ("履约", "交付周期", "准时交付"),
    "质量": ("合格率", "不良率", "返工"),
    "库存": ("周转", "存货"),
    "收入": ("营收", "销售额", "营业收入"),
    "利润": ("毛利", "净利", "利润率"),
    "成本": ("费用", "降本"),
    "研发": ("创新", "技术"),
    "客户": ("满意度", "客诉"),
    "安全": ("事故", "隐患"),
    "人才": ("人员", "编制", "招聘"),
    "流程": ("效率", "周期"),
    "数字化": ("信息化", "系统"),
    "esg": ("环保", "碳排放"),
}


def terms(text: str) -> set[str]:
    """中文按二元词、英文/数字按整词切分，并过滤无区分度的高频词。"""
    value = (text or "").lower()
    result = set(re.findall(r"[a-z0-9]{2,}", value))
    for chunk in re.findall(r"[一-鿿]{2,}", value):
        result.update(chunk[index : index + 2] for index in range(len(chunk) - 1))
    return {item for item in result if item not in STOP_TERMS}


def matched_terms(text: str, wanted: set[str]) -> list[str]:
    """返回 ``text`` 里真实出现的词项（最多 6 个），用于给出可核验的匹配理由。"""
    haystack = (text or "").lower()
    return sorted(term for term in wanted if term and term in haystack)[:6]


def overlap(query: str, text: str) -> float:
    """查询词项被目标文本覆盖的比例；无词项时为 0，不做伪造。"""
    wanted = terms(query)
    if not wanted:
        return 0.0
    return len(wanted & terms(text)) / len(wanted)


def expand(query: str) -> str:
    """把查询里的简称扩展为同义写法，保持原词在前，供关键词召回使用。"""
    value = (query or "").strip()
    if not value:
        return ""
    lowered = value.lower()
    extra = [word for key, words in SYNONYMS.items() if key in lowered for word in words]
    return " ".join(dict.fromkeys([value, *extra]))
