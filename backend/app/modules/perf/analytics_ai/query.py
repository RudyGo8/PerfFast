"""P9.2 自然语言 → 受控结构化查询计划。

只做关键词/句式识别，不生成 SQL、不调用模型：
- 命中白名单主题才执行，未命中返回 ``unsupported`` 与示例问法；
- 计划只包含主题、周期、部门、关键词与条数上限，服务层再校验权限与范围；
- 任何情况下都不执行 INSERT/UPDATE/DELETE/DDL 或自由 Text-to-SQL。
"""

from __future__ import annotations

import re

from app.modules.perf.analytics_ai.schema import DataQueryPlanOut

# 顺序即优先级：先匹配具体问题，再落到泛化的部门绩效。
TOPIC_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("overdue_demands", ("逾期", "超期", "已过期", "到期未填")),
    ("missing_evidence", ("缺少数据证据", "没有数据证据", "无证据", "缺证据", "数据支撑", "证据覆盖")),
    ("contribution", ("贡献", "拉低", "拉高", "差异最大", "影响最大")),
    ("dept_trend", ("趋势", "近几个", "变化如何", "环比", "同比", "历史周期")),
    ("metric_definition", ("定义", "怎么计算", "如何计算", "计算口径", "数据来自哪里", "哪个版本")),
    ("below_target", ("未达标", "未达到目标", "没达到目标", "未完成目标", "低于目标", "没完成目标")),
    ("pending_evaluations", ("未完成评价", "还没完成评价", "没有完成评价", "未评价", "待评价", "还没评价")),
    ("dept_performance", ("绩效表现", "各部门", "部门绩效", "排名", "得分情况", "综合得分")),
)

PENDING_PATTERN = re.compile(r"(未|还没|没有|尚未).{0,8}评价")
LIMIT_PATTERN = re.compile(r"(?:前|最多|返回)?\s*(\d{1,3})\s*(?:条|个|行|项)")
PERIOD_PATTERN = re.compile(r"\b(?:20)?\d{2}\s*(?:H[12]|Q[1-4])\b", re.IGNORECASE)

SUGGESTIONS = [
    "本季度各部门绩效表现如何？",
    "哪些指标尚未达到目标？",
    "哪些经营合约还没有完成评价？",
    "当前有哪些数据需求已经逾期？",
    "哪些指标缺少数据证据？",
    "某部门近几个考核周期的绩效变化如何？",
    "哪些指标对绩效差异的贡献较大？",
    "研发交付率这个指标是怎么计算的？",
]

TOPIC_PERMISSIONS: dict[str, str] = {
    "dept_performance": "module_perf:review:query",
    "below_target": "module_perf:review:query",
    "dept_trend": "module_perf:review:query",
    "contribution": "module_perf:review:query",
    "missing_evidence": "module_perf:review:query",
    "pending_evaluations": "module_perf:review:query",
    "overdue_demands": "module_perf:demand:query",
    "metric_definition": "module_perf:index:query",
}


def plan_question(question: str, *, period_code: str | None, dept_id: int | None, limit: int) -> DataQueryPlanOut:
    """把问题映射为白名单查询计划；识别不了就明确不支持。"""
    text = (question or "").strip()
    topic = "unsupported"
    matched_by = ""
    for code, keywords in TOPIC_RULES:
        if any(keyword in text for keyword in keywords):
            topic = code
            matched_by = next(keyword for keyword in keywords if keyword in text)
            break
    if topic == "unsupported" and PENDING_PATTERN.search(text):
        topic, matched_by = "pending_evaluations", "未完成评价（句式）"
    matched_limit = LIMIT_PATTERN.search(text)
    parsed_limit = min(max(int(matched_limit.group(1)), 1), 200) if matched_limit else limit
    return DataQueryPlanOut(
        topic=topic,  # type: ignore[arg-type]
        period_code=period_code or "",
        dept_id=dept_id,
        keyword=text[:200],
        limit=parsed_limit,
        matched_by=matched_by or "none",
        confidence="high" if matched_by else "low",
    )


def extract_period_code(question: str) -> str | None:
    """问题里出现的周期编码（如 26H1）优先；只做语法提取，存在性由服务层校验。"""
    match = PERIOD_PATTERN.search(question or "")
    return re.sub(r"\s+", "", match.group(0)).upper() if match else None


__all__ = [
    "SUGGESTIONS",
    "TOPIC_PERMISSIONS",
    "extract_period_code",
    "plan_question",
]
